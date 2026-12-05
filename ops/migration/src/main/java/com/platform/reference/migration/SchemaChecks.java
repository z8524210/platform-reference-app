package com.platform.reference.migration;

import java.sql.Connection;
import java.sql.SQLException;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import static com.platform.reference.migration.MigrationJob.require;
import com.platform.reference.migration.MigrationJob.Rejected;

/** 读取真实 MySQL 元数据，在任何 Flyway 历史写入之前核实可见性和对象所有权。 */
final class SchemaChecks {
    private SchemaChecks() {}

    /** User V1 的物理表名用于元数据冲突检查，不访问账户业务数据。 */
    static final Set<String> USER_TABLES = Set.of("user_account", "user_credential", "user_bootstrap");

    /** MySQL 库内同类外键和 CHECK 约束名称唯一，其他表占用时应在写历史之前停止。 */
    private static final Set<String> USER_CONSTRAINTS = Set.of(
            "fk_user_credential_account", "fk_user_bootstrap_first_user", "ck_user_account_username",
            "ck_user_account_status", "ck_user_account_version", "ck_user_account_audit",
            "ck_user_credential_hash", "ck_user_credential_audit", "ck_user_bootstrap_singleton",
            "ck_user_bootstrap_closure");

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

    /** 无历史的同名对象拒绝接管。已迁移 V1 须仍拥有三张表；失败、残留和异主约束均在新 DDL 前拒绝。 */
    static void checkUserObjects(Connection connection, Map<String, String> objects, boolean history)
            throws SQLException {
        boolean applied = false;
        boolean documented = false;
        if (history) {
            try (var sql = connection.createStatement();
                 var rows = sql.executeQuery("SELECT version, type, success FROM flyway_user_history")) {
                boolean recorded = false;
                while (rows.next()) {
                    recorded = true;
                    require(rows.getBoolean("success"), "存在失败的 User 历史，须审核恢复");
                    String version = rows.getString("version");
                    if ("BASELINE".equals(rows.getString("type"))) {
                        require("0".equals(version), "只支持已审核的零版本共库基线");
                    } else if ("SQL".equals(rows.getString("type")) && "1".equals(version)) {
                        applied = true;
                    } else if ("SQL".equals(rows.getString("type")) && "2".equals(version)) {
                        documented = true;
                    }
                }
                require(recorded, "已有空历史，须审核其来源及恢复方案");
                require(applied == documented, "User 版本链不完整，V1 存量升级须经专项结构及数据核验");
            }
        }
        for (String table : USER_TABLES) {
            require(applied ? "BASE TABLE".equals(objects.get(table)) : !objects.containsKey(table),
                    "User 表存在命名冲突、缺失或与成功 V1 历史不符");
        }
        try (var sql = connection.createStatement();
             var rows = sql.executeQuery("""
                     SELECT table_name, constraint_name FROM information_schema.table_constraints
                      WHERE constraint_schema=DATABASE() AND constraint_type IN ('CHECK','FOREIGN KEY')
                     """)) {
            while (rows.next()) {
                if (!USER_TABLES.contains(rows.getString(1)) &&
                        USER_CONSTRAINTS.contains(rows.getString(2).toLowerCase(Locale.ROOT))) {
                    throw new Rejected("User 约束名称已由其他表使用，须核实所有权");
                }
            }
        }
    }

}
