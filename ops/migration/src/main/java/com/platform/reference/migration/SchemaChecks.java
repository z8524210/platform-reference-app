package com.platform.reference.migration;

import java.nio.charset.StandardCharsets;
import java.sql.Connection;
import java.sql.SQLException;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import static com.platform.reference.migration.MigrationJob.require;
import com.platform.reference.migration.MigrationPlan.Kind;
import com.platform.reference.migration.MigrationPlan.Module;
import com.platform.reference.migration.MigrationPlan.Owned;
import org.flywaydb.core.api.MigrationVersion;

/** 读取真实 MySQL 元数据，在任何 Flyway 历史写入之前核实可见性和对象所有权。 */
final class SchemaChecks {
    private SchemaChecks() {}

    /** 握有经核实的库级读取权限后，枚举目标库表与视图并保护所有者保留名称。 */
    static Map<String, String> objects(Connection connection, Set<String> reserved) throws SQLException {
        // 权限不足会静默隐藏对象。partial_revokes 打开时库名按字面解释，关闭时须检查明确转义的授权名。
        String schema = connection.getCatalog();
        String escaped = schema.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%");
        try (var sql = connection.prepareStatement("""
                SELECT 1 FROM information_schema.schema_privileges
                 WHERE privilege_type='SELECT'
                   AND CAST(table_schema AS BINARY) = CAST(IF(@@GLOBAL.partial_revokes, ?, ?) AS BINARY)
                   AND grantee=CONCAT(QUOTE(LEFT(CURRENT_USER(), CHAR_LENGTH(CURRENT_USER())
                         - CHAR_LENGTH(SUBSTRING_INDEX(CURRENT_USER(), '@', -1)) - 1)),
                       '@', QUOTE(SUBSTRING_INDEX(CURRENT_USER(), '@', -1)))
                """)) {
            sql.setString(1, schema);
            sql.setString(2, escaped);
            try (var rows = sql.executeQuery()) {
                require(rows.next(), "迁移账号需要目标库的直接 SELECT 授权以核实对象所有权");
            }
        }
        Map<String, String> objects = new HashMap<>();
        try (var sql = connection.createStatement();
             var rows = sql.executeQuery("SELECT table_name, table_type FROM information_schema.tables WHERE table_schema=DATABASE()")) {
            while (rows.next()) {
                String name = rows.getString(1);
                String lower = name.toLowerCase(Locale.ROOT);
                require(objects.putIfAbsent(lower, rows.getString(2)) == null, "名称仅大小写不同的既有对象须人工核查");
                if (reserved.contains(lower)) {
                    require(name.equals(lower), "保留对象名称大小写冲突");
                }
            }
        }
        return objects;
    }

    /** 按真实安装顺序检查历史所有权及连续前缀，版本和文件必须与本次批准的制品完全对应。 */
    static MigrationVersion installed(Connection connection, Module module, boolean hasHistory) throws SQLException {
        MigrationVersion latest = MigrationVersion.fromVersion("0");
        if (!hasHistory) {
            return latest;
        }
        int rowsSeen = 0;
        int applied = 0;
        // history 为清单解析时验证过的单个 SQL 标识符，不能来自部署配置。
        try (var sql = connection.createStatement(); var rows = sql.executeQuery(
                "SELECT type, version, script, success FROM `" + module.history() + "` ORDER BY installed_rank")) {
            while (rows.next()) {
                require(rows.getBoolean("success"), "存在失败的迁移历史，须审核恢复");
                String version = rows.getString("version");
                String type = rows.getString("type");
                if (type.equals("BASELINE")) {
                    require(rowsSeen == 0 && "0".equals(version), "仅支持起始位置的显式零基线");
                } else {
                    require(type.equals("SQL") && applied < module.scripts().size(), "迁移历史来源或版本链异常");
                    var script = module.scripts().get(applied++);
                    require(script.version().getVersion().equals(version) && script.filename().equals(rows.getString("script")),
                            "历史版本或脚本与本模块审核顺序不符");
                    latest = script.version();
                }
                rowsSeen++;
            }
        }
        require(rowsSeen > 0, "已有空历史，须审核其来源及恢复方案");
        return latest;
    }

    /** 依据已安装版本核对所有权，未来版本保留的名称应仍未被占用。 */
    static void verify(Connection connection, Module module, MigrationVersion installed,
                       Map<String, String> tables) throws SQLException {
        Set<Owned> found = new HashSet<>();
        Map<String, Owned> constraintNames = new HashMap<>();
        Map<String, Owned> columnNames = new HashMap<>();
        Map<String, Owned> indexNames = new HashMap<>();
        for (Owned object : module.objects()) {
            switch (object.kind()) {
                case TABLE -> {
                    if (tables.containsKey(object.name())) {
                        require("BASE TABLE".equals(tables.get(object.name())), "模块保留表存在命名冲突");
                        found.add(object);
                    }
                }
                case CHECK, FK -> constraintNames.put(object.name(), object);
                case COLUMN -> columnNames.put(object.table() + "." + object.name(), object);
                case INDEX -> indexNames.put(object.table() + "." + object.name(), object);
            }
        }
        if (!constraintNames.isEmpty()) {
            try (var sql = connection.createStatement(); var rows = sql.executeQuery("""
                    SELECT table_name, constraint_name, constraint_type, enforced FROM information_schema.table_constraints
                     WHERE constraint_schema=DATABASE()
                    """)) {
                while (rows.next()) {
                    String name = rows.getString(2);
                    Owned expected = constraintNames.get(name.toLowerCase(Locale.ROOT));
                    if (expected != null) {
                        String type = expected.kind() == Kind.FK ? "FOREIGN KEY" : "CHECK";
                        require(expected.table().equals(rows.getString(1)) && expected.name().equals(name)
                                        && type.equals(rows.getString(3)) && "YES".equals(rows.getString(4)),
                                "约束名称、类型、启用状态或所属表冲突");
                        found.add(expected);
                    }
                }
            }
        }
        if (!columnNames.isEmpty()) {
            members(connection, columnNames, found, "SELECT table_name, column_name FROM information_schema.columns "
                    + "WHERE table_schema=DATABASE()");
        }
        if (!indexNames.isEmpty()) {
            members(connection, indexNames, found, "SELECT DISTINCT table_name, index_name FROM information_schema.statistics "
                    + "WHERE table_schema=DATABASE()");
        }
        for (Owned object : module.objects()) {
            boolean due = installed.compareTo(object.since()) >= 0;
            require(due == found.contains(object), due ? "已安装版本的声明对象缺失" : "模块保留对象存在命名冲突");
        }
        for (var fingerprint : module.fingerprints()) {
            if (fingerprint.version().equals(installed)) {
                verifyDefinition(connection, fingerprint);
            }
        }
    }

    /** 列及索引按表划分名称空间。PRIMARY 为 MySQL 的固定大写物理名。 */
    private static void members(Connection connection, Map<String, Owned> expected, Set<Owned> found, String query)
            throws SQLException {
        try (var sql = connection.createStatement(); var rows = sql.executeQuery(query)) {
            while (rows.next()) {
                String table = rows.getString(1);
                String name = rows.getString(2);
                var object = expected.get((table + "." + name).toLowerCase(Locale.ROOT));
                if (object != null) {
                    boolean primary = object.kind() == Kind.INDEX && object.name().equals("primary");
                    require(object.table().equals(table) && (primary ? name.equals("PRIMARY") : object.name().equals(name)),
                            "列或索引名称大小写冲突");
                    found.add(object);
                }
            }
        }
    }

    /** 核对合法升级起点的完整 CREATE 定义。只移除表选项中的动态自增计数，保留索引、注释与全部列定义。 */
    private static void verifyDefinition(Connection connection, MigrationPlan.Fingerprint fingerprint) throws SQLException {
        try (var sql = connection.createStatement()) {
            sql.execute("SET SESSION sql_quote_show_create=1");
            try (var rows = sql.executeQuery("SHOW CREATE TABLE `" + fingerprint.table() + "`")) {
                require(rows.next(), "无可核验的表定义");
                String definition = rows.getString(2);
                int options = definition.lastIndexOf("\n) ENGINE=");
                require(options >= 0, "无法核验此版本的物理表定义");
                String canonical = definition.substring(0, options)
                        + definition.substring(options).replaceFirst("^(\\n\\) ENGINE=[A-Za-z0-9_]+) AUTO_INCREMENT=[0-9]+(?= |$)", "$1");
                require(MigrationPlan.digest(canonical.getBytes(StandardCharsets.UTF_8)).equals(fingerprint.sha256()),
                        "已安装版本的完整表定义与审核指纹不一致");
            }
        }
    }
}
