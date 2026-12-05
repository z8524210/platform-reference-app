package com.platform.reference.migration;

import java.io.IOException;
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

    private static final String ID = "[a-z][a-z0-9_]{0,63}";
    private static final String HASH = "[0-9a-f]{64}";
    private static final String DESCRIPTORS = "META-INF/migration/descriptors/";

    /** 模块保留对象的种类及其物理名称空间。 */
    enum Kind { TABLE, COLUMN, INDEX, CHECK, FK }

    /** 对象从 since 对应的成功迁移开始存在；表名同时限定列、索引和约束的所有者。 */
    record Owned(String table, String name, Kind kind, MigrationVersion since) {}

    /** 一个已审核版本中某张表的完整物理定义摘要。 */
    record Fingerprint(MigrationVersion version, String table, String sha256) {}

    /** 清单顺序及所有者、历史、依赖和经原始摘要验证的脚本。 */
    record Module(String name, String location, String history, String source, List<String> requires,
                  String lockPrefix, int lockWait, List<Owned> objects, List<Fingerprint> fingerprints,
                  List<MigrationVersion> upgradeFrom, List<Script> scripts) {}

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
            Properties props;
            try (var in = jar.getInputStream(planEntry)) {
                props = properties(in.readAllBytes());
            }
            String app = value(props, "app.version", TOKEN);
            String platform = value(props, "platform.version", TOKEN);
            List<Module> modules = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            Set<String> reserved = new HashSet<>();
            Set<String> locations = new HashSet<>();
            Set<String> prefixes = new HashSet<>();
            Set<String> constraints = new HashSet<>();
            for (String module : list(props, "modules")) {
                require(module.matches("[a-z][a-z0-9_-]*"), "模块名称无效");
                String prefix = module + ".";
                Properties descriptor = descriptor(jar, entries, props, module);
                String location = value(props, prefix + "location", "db(?:/[a-z][a-z0-9_-]*)+");
                String history = value(props, prefix + "history", ID);
                String source = value(props, prefix + "source", TOKEN + ":" + TOKEN + ":" + TOKEN);
                String lockPrefix = value(props, prefix + "lockPrefix", "[a-z][a-z0-9._-]{0,23}");
                int lockWait = Integer.parseInt(value(props, prefix + "lockWait", "[1-9][0-9]?"));
                require(lockWait <= 60 && prefixes.add(lockPrefix), "锁超时无效或模块部署锁重复");
                var requires = list(props, prefix + "requires");
                require(seen.containsAll(requires), "模块依赖缺失或执行顺序错误");
                require(reserved.add(history), "历史表与其他保留名称冲突");
                for (String other : locations) {
                    require(!location.startsWith(other + "/") && !other.startsWith(location + "/"),
                            "模块资源目录不得重叠");
                }
                require(locations.add(location), "模块重复使用资源目录");
                var scripts = discover(jar, entries, location, list(props, prefix + "approved"));
                var versions = scripts.stream().map(Script::version).toList();
                List<Owned> objects = ownership(props, prefix, versions, reserved, constraints);
                List<MigrationVersion> upgradeFrom = new ArrayList<>();
                List<Fingerprint> fingerprints = new ArrayList<>();
                for (String raw : list(props, prefix + "upgradeFrom")) {
                    var version = declaredVersion(raw, versions);
                    require(!upgradeFrom.contains(version) && version.compareTo(versions.get(versions.size() - 1)) < 0,
                            "升级起点必须是有后续审核脚本的唯一既有版本");
                    upgradeFrom.add(version);
                    require(objects.stream().anyMatch(o -> o.kind == Kind.TABLE && o.since.compareTo(version) <= 0),
                            "获准升级起点须至少声明一张已安装物理表及其结构指纹");
                    for (var object : objects) {
                        if (object.kind == Kind.TABLE && object.since.compareTo(version) <= 0) {
                            String key = "schema." + raw + "." + object.table;
                            require(descriptor.remove(key) != null, "获准升级起点缺少表结构指纹");
                            fingerprints.add(new Fingerprint(version, object.table, value(props, prefix + key, HASH)));
                        }
                    }
                }
                require(descriptor.isEmpty(), "结构指纹不属于已审核的升级起点或物理表");
                modules.add(new Module(module, location, history, source, requires, lockPrefix, lockWait,
                        List.copyOf(objects), List.copyOf(fingerprints), List.copyOf(upgradeFrom), scripts));
                seen.add(module);
            }
            require(entries.keySet().stream().noneMatch(k -> k.startsWith(DESCRIPTORS)), "存在未选装模块描述");
            require(props.isEmpty(), "迁移清单包含未知或未启用模块的属性");
            return new MigrationPlan(app, platform, List.copyOf(modules));
        }
    }

    /** 保存原始描述摘要，并逐项核对生效值；除允许的缺省项外不接受描述以外的策略。 */
    private static Properties descriptor(JarFile jar, Map<String, JarEntry> entries, Properties plan, String module)
            throws IOException {
        var entry = entries.remove(DESCRIPTORS + module + ".properties");
        require(entry != null && !entry.isDirectory(), "缺少已审核的模块描述");
        byte[] bytes;
        try (var in = jar.getInputStream(entry)) {
            bytes = in.readAllBytes();
        }
        require(digest(bytes).equals(value(plan, module + ".descriptorSha256", HASH)), "模块描述原始摘要不符");
        var data = properties(bytes);
        require(module.equals(data.remove("module")), "归档描述模块与锁定清单不符");
        var defaults = Map.ofEntries(
                Map.entry("location", "db/platform/" + module), Map.entry("lockPrefix", "platform." + module + "."),
                Map.entry("history", "flyway_" + module.replace('-', '_') + "_history"), Map.entry("lockWait", "15"),
                Map.entry("requires", ""), Map.entry("tables", ""), Map.entry("constraints", ""), Map.entry("columns", ""),
                Map.entry("indexes", ""), Map.entry("upgradeFrom", ""));
        for (var field : defaults.entrySet()) {
            String expected = data.getProperty(field.getKey(), field.getValue());
            require(expected.equals(plan.getProperty(module + "." + field.getKey())), "锁定策略与模块描述不一致");
            data.remove(field.getKey());
        }
        for (String key : data.stringPropertyNames()) {
            require(key.matches("schema\\.[0-9]+(?:\\.[0-9]+)*\\." + ID)
                            && data.getProperty(key).equals(plan.getProperty(module + "." + key)), "不支持的描述属性或结构摘要不符");
        }
        return data;
    }

    /** 只接受经构建器写入的单行属性。拒绝扩展语法、隐式覆盖及同名字段。 */
    private static Properties properties(byte[] bytes) {
        var result = new Properties();
        for (String line : new String(bytes, StandardCharsets.UTF_8).lines().map(String::strip).toList()) {
            if (line.isEmpty() || line.startsWith("#") || line.startsWith("!")) {
                continue;
            }
            int split = line.indexOf('=');
            require(split > 0 && !line.contains("\\"), "清单属性格式错误");
            String key = line.substring(0, split);
            String value = line.substring(split + 1);
            require(value.chars().noneMatch(Character::isWhitespace), "清单属性值内含空白");
            require(key.matches("[A-Za-z0-9_.-]+") && result.putIfAbsent(key, value) == null,
                    "清单出现重复属性或非法字段");
        }
        return result;
    }

    /** 仅声明受支持的物理对象类型；列、索引、约束不得先于其所属表出现。 */
    private static List<Owned> ownership(Properties props, String prefix, List<MigrationVersion> versions,
                                         Set<String> reserved, Set<String> constraints) {
        List<Owned> result = new ArrayList<>();
        Map<String, MigrationVersion> tables = new HashMap<>();
        Set<String> members = new HashSet<>();
        for (String field : List.of("tables", "columns", "indexes", "constraints")) {
            for (String item : list(props, prefix + field)) {
                String[] parts = item.split("@", -1);
                String since = parts.length == 2 ? parts[1] : "1";
                require(parts.length <= 2, "对象的起始迁移版本无效");
                MigrationVersion version = declaredVersion(since, versions);
                if (field.equals("tables")) {
                    String table = parts[0];
                    require(table.matches(ID) && reserved.add(table), "模块保留表名称无效或冲突");
                    tables.put(table, version);
                    result.add(new Owned(table, table, Kind.TABLE, version));
                    continue;
                }
                String[] qualified = parts[0].split("\\.", -1);
                require(qualified.length == 2 && tables.containsKey(qualified[0])
                                && tables.get(qualified[0]).compareTo(version) <= 0, "对象必须属于已声明的有效物理表");
                String[] name = qualified[1].split(":", -1);
                require(name[0].matches(ID) && members.add(field + "." + qualified[0] + "." + name[0]),
                        "对象名称无效或重复");
                Kind kind;
                if (field.equals("constraints")) {
                    require(name.length == 2 && Set.of("CHECK", "FK").contains(name[1]) && constraints.add(name[0]),
                            "约束名称冲突或类型无效");
                    kind = Kind.valueOf(name[1]);
                } else {
                    require(name.length == 1, "列或索引名称无效");
                    kind = field.equals("columns") ? Kind.COLUMN : Kind.INDEX;
                }
                result.add(new Owned(qualified[0], name[0], kind, version));
            }
        }
        return result;
    }

    /** 描述中的版本须为已审核 SQL 的数值版本；Flyway 负责 1 与 1.0 等数值等价关系。 */
    private static MigrationVersion declaredVersion(String raw, List<MigrationVersion> versions) {
        require(raw.matches("(?:[1-9][0-9]*(?:\\.[0-9]+)*|0(?:\\.[0-9]+)+)"), "声明版本格式无效");
        var version = MigrationVersion.fromVersion(raw);
        require(versions.contains(version), "声明版本不在审核 SQL 中");
        return version;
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
    static String digest(byte[] bytes) {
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
