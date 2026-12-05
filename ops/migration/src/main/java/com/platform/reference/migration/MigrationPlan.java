package com.platform.reference.migration;

import java.io.IOException;
import java.io.InputStreamReader;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.TreeMap;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import java.util.regex.Pattern;

import org.flywaydb.core.api.MigrationVersion;

/** 所有操作共用的、经过审核的制品视图。资源只取自当前可执行 JAR。 */
record MigrationPlan(String appVersion, String platformVersion, List<Module> modules) {
    private static final String PLAN = "migration-plan.properties";
    private static final String TOKEN = "[A-Za-z0-9][A-Za-z0-9._-]*";
    private static final Pattern SQL = Pattern.compile("V([0-9]+(?:[._][0-9]+)*)__([A-Za-z0-9][A-Za-z0-9_-]*)\\.sql");

    /** 清单顺序及所有者、历史、依赖和经原始摘要验证的脚本。 */
    record Module(String name, String location, String history, String source, List<String> requires,
                  List<String> tables, List<String> upgradeFrom, List<Script> scripts) {}

    /** 文件名保留原始编号；版本用于 Flyway 语义排序，原始字节用于交付。 */
    record Script(String filename, MigrationVersion version, String sha256, byte[] bytes) {}

    /** 打开当前类所在 JAR；缺失、歧义或不在审核范围的资源均在读取数据库配置前失败。 */
    static MigrationPlan load() throws IOException {
        Path artifact;
        try {
            artifact = Path.of(MigrationPlan.class.getProtectionDomain().getCodeSource().getLocation().toURI());
        } catch (URISyntaxException e) {
            throw new IOException("迁移制品位置无法识别", e);
        }
        try (var jar = new JarFile(artifact.toFile())) {
            require(jar.getManifest() != null && jar.getManifest().getMainAttributes().getValue("Class-Path") == null,
                    "迁移制品必须自包含");
            var entries = new HashMap<String, JarEntry>();
            var enumeration = jar.entries();
            while (enumeration.hasMoreElements()) {
                var entry = enumeration.nextElement();
                String path = entry.getName();
                String name = entry.isDirectory() ? path.substring(0, path.length() - 1) : path;
                require(!name.isEmpty() && !name.contains("\\") && !name.contains(":") && !name.contains("%")
                                && !name.chars().anyMatch(Character::isISOControl), "异常 JAR 资源路径");
                for (String part : name.split("/", -1)) {
                    require(!part.isEmpty() && !part.equals(".") && !part.equals(".."), "异常 JAR 资源路径");
                }
                require(!path.startsWith("META-INF/versions/")
                                || !path.matches("META-INF/versions/[0-9]+/(db/.*|migration-plan\\.properties)"),
                        "迁移资源不可随 Java 版本切换");
                require(entries.putIfAbsent(name, entry) == null, "JAR 中出现重复资源路径");
            }
            var planEntry = entries.get(PLAN);
            require(planEntry != null && !planEntry.isDirectory(), "缺少制品内应用迁移清单");
            var props = new Properties() {
                @Override
                public synchronized Object put(Object key, Object value) {
                    require(!containsKey(key), "清单出现重复属性");
                    return super.put(key, value);
                }
            };
            try (var in = new InputStreamReader(jar.getInputStream(planEntry), StandardCharsets.UTF_8)) {
                props.load(in);
            }
            String app = value(props, "app.version", TOKEN);
            String platform = value(props, "platform.version", TOKEN);
            List<Module> modules = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            Set<String> reserved = new HashSet<>();
            Set<String> locations = new HashSet<>();
            for (String module : list(props, "modules")) {
                require(module.matches("[a-z][a-z0-9_-]*"), "模块名称无效");
                String location = value(props, module + ".location", "db(?:/[a-z][a-z0-9_-]*)+");
                String history = value(props, module + ".history", "[a-z][a-z0-9_]{0,63}");
                String source = value(props, module + ".source", TOKEN + ":" + TOKEN + ":" + TOKEN);
                if (module.equals("user")) {
                    require(location.equals("db/platform/user") && history.equals("flyway_user_history"),
                            "User 资源目录和独立历史表必须与平台契约一致");
                }
                var requires = list(props, module + ".requires");
                require(seen.containsAll(requires), "模块依赖缺失或执行顺序错误");
                require(reserved.add(history), "历史表与其他保留名称冲突");
                var tables = optionalList(props, module + ".tables");
                for (String table : tables) {
                    require(table.matches("[a-z][a-z0-9_]{0,63}") && reserved.add(table),
                            "模块保留表名称无效或冲突");
                }
                for (String other : locations) {
                    require(!location.startsWith(other + "/") && !other.startsWith(location + "/"),
                            "模块资源目录不得重叠");
                }
                require(locations.add(location), "模块重复使用资源目录");
                var scripts = discover(jar, entries, location, list(props, module + ".approved"));
                var upgradeFrom = optionalList(props, module + ".upgradeFrom");
                for (String version : upgradeFrom) {
                    require(scripts.stream().anyMatch(script -> version.equals(script.version().getVersion())),
                            "升级起点必须是制品中已审核的版本");
                }
                modules.add(new Module(module, location, history, source, requires, tables, upgradeFrom, scripts));
                seen.add(module);
            }
            require(props.isEmpty(), "迁移清单包含未知或未启用模块的属性");
            return new MigrationPlan(app, platform, List.copyOf(modules));
        }
    }

    /** 仅枚举登记目录，先确认原始字节、审核条目及版本一一对应，再按 Flyway 版本顺序返回。 */
    private static List<Script> discover(JarFile jar, Map<String, JarEntry> entries, String location,
                                         List<String> approved) throws IOException {
        Map<String, String> digests = new HashMap<>();
        for (String item : approved) {
            String[] pair = item.split("@", -1);
            require(pair.length == 2 && SQL.matcher(pair[0]).matches() && pair[1].matches("[0-9a-f]{64}"),
                    "脚本审核条目无效");
            require(digests.putIfAbsent(pair[0], pair[1]) == null, "脚本有多个审核摘要");
        }
        require(!digests.isEmpty(), "登记模块缺少已审核的 SQL");
        var scripts = new TreeMap<MigrationVersion, Script>();
        String prefix = location + "/";
        for (var entry : entries.values()) {
            if (!entry.getName().startsWith(prefix) || entry.getName().equals(prefix)) {
                continue;
            }
            String filename = entry.getName().substring(prefix.length());
            var match = SQL.matcher(filename);
            require(!entry.isDirectory() && match.matches(), "审核目录包含异常路径、回调或非版本化资源");
            String expected = digests.remove(filename);
            require(expected != null, "发现未经审核的版本化 SQL");
            byte[] bytes;
            try (var in = jar.getInputStream(entry)) {
                bytes = in.readAllBytes();
            }
            String hash = digest(bytes);
            require(hash.equals(expected), "SQL 原始内容与审核摘要不一致");
            var version = MigrationVersion.fromVersion(match.group(1).replace('_', '.'));
            require(version.compareTo(MigrationVersion.fromVersion("0")) > 0, "版本 0 保留给共库显式基线");
            require(scripts.putIfAbsent(version, new Script(filename, version, hash, bytes)) == null,
                    "同一模块包含相同 Flyway 版本的多个脚本");
        }
        require(digests.isEmpty(), "制品缺少审核清单中的 SQL 资源");
        return List.copyOf(scripts.values());
    }

    /** 读取并消费字段，剩余字段可检测拼写错误或多余模块配置。 */
    private static String value(Properties props, String key, String pattern) {
        String value = (String) props.remove(key);
        require(value != null && value.matches(pattern), "迁移清单属性缺失或无效：" + key);
        return value;
    }

    /** 缺省时没有额外表或已审核的存量升级起点。 */
    private static List<String> optionalList(Properties props, String key) {
        return props.containsKey(key) ? list(props, key) : List.of();
    }

    /** 逗号分隔的有序列表；显式空值允许无模块或无前置依赖。 */
    private static List<String> list(Properties props, String key) {
        String raw = value(props, key, ".*");
        if (raw.isEmpty()) {
            return List.of();
        }
        var unique = new LinkedHashSet<String>();
        for (String item : raw.split(",", -1)) {
            require(!item.isBlank() && unique.add(item.trim()), "清单列表含空项或重复项：" + key);
        }
        return List.copyOf(unique);
    }

    /** SHA-256 是 Java 运行时必须提供的算法，摘要针对未经转码的原始文件。 */
    private static String digest(byte[] bytes) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    /** 仅返回预定义的资源错误。 */
    private static void require(boolean ok, String reason) {
        if (!ok) {
            throw new IllegalArgumentException(reason);
        }
    }
}
