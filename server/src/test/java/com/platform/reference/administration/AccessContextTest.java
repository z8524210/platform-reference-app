package com.platform.reference.administration;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

import org.junit.jupiter.api.Test;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.assertThat;

/** 防止初始化目录遗漏动作以及菜单越过用户的当前有效权限。 */
class AccessContextTest {
    private static final Path SQL = Path.of("../sql/initialization");
    private static final Path INITIALIZE = SQL.resolve("V002__init_system_permissions.sql");

    /** 目录和角色绑定分别对照所有已实现动作，保留重复项以识别错配。 */
    @Test
    void deploymentCatalogContainsExactlyImplementedActions() throws Exception {
        String sql = Files.readString(INITIALIZE);
        for (String table : List.of("permission_definition", "permission_role_permission")) {
            assertThat(permissionCodes(sql, table)).containsExactlyInAnyOrder(
                    USER_DIRECTORY_READ, USER_READ, USER_CREATE, USER_UPDATE, USER_DISABLE, USER_RESTORE, USER_RESET,
                    ROLE_READ, ROLE_CREATE, ROLE_UPDATE, ROLE_ENABLE, ROLE_DISABLE, PERMISSION_READ,
                    ROLE_PERMISSIONS, USER_ROLES, STATUS_MANAGE, POLICY_MANAGE,
                    PRODUCT_READ, PRODUCT_CREATE, PRODUCT_UPDATE, PRODUCT_STATUS, WAREHOUSE_READ, WAREHOUSE_CREATE,
                    WAREHOUSE_UPDATE, WAREHOUSE_STATUS, ORGANIZATION_READ, ORGANIZATION_MANAGE, WAREHOUSE_SCOPE_MANAGE);
        }
    }

    /** 策略仅来自系统角色本次绑定，允许分配的精确集合不包含核心动作。 */
    @Test
    void defaultPolicyAllowsOnlyQueriesAndBusinessWrites() throws Exception {
        String sql = Files.readString(INITIALIZE);
        // 可委派 IN 清单与附加敏感表达式分别验证，完整读取必须在两处均出现。
        String policy = insert(sql, "reference_permission_policy");
        assertThat(policy).containsSubsequence("SELECT d.code, d.code IN (", "), d.code = 'user:read', @changed_at,");
        assertThat(codes(policy.substring(policy.indexOf(" IN ("), policy.indexOf("), d.code = "))))
                .hasSize(18).doesNotHaveDuplicates().containsAll(QUERIES).containsAll(BUSINESS_WRITES)
                .doesNotContainAnyElementsOf(CORE);
        assertThat(codes(policy)).hasSize(19).containsOnlyOnce(USER_DIRECTORY_READ);
        assertThat(CORE).hasSize(10).contains(WAREHOUSE_SCOPE_MANAGE, ORGANIZATION_MANAGE);
        assertThat(QUERIES).hasSize(7).contains(USER_READ, USER_DIRECTORY_READ);
        assertThat(BUSINESS_WRITES).hasSize(11).containsAll(USER_WRITES);
        assertThat(STATUS_MUTABLE).containsExactlyInAnyOrderElementsOf(BUSINESS_WRITES);
        assertThat(sql).contains("FROM permission_role_permission rp", "rp.scope_id = 0 AND rp.role_id = @role_id");
    }

    /** 逐条提取编码，避免另一条语句里出现同一编码掩盖本句遗漏。 */
    private List<String> permissionCodes(String sql, String table) {
        return codes(insert(sql, table));
    }

    private String insert(String sql, String table) {
        int start = sql.indexOf("INSERT INTO " + table);
        return sql.substring(start, sql.indexOf(';', start));
    }

    private List<String> codes(String statement) {
        return Pattern.compile("'([a-z][a-z0-9-]*(?::[a-z][a-z0-9-]*)+)'").matcher(statement)
                .results().map(match -> match.group(1)).toList();
    }

    /** 单一新装入口应分离 DDL 与授权事务，保留实际门闩归属、写锁和会话时间。 */
    @Test
    void freshInstallationPreservesApprovedAuthorization() throws Exception {
        Path schema = SQL.resolve("V001__create_reference_tables.sql");
        Path deletion = SQL.resolveSibling("upgrade/SD01__add_audited_deleted.sql");
        Path visibility = SQL.resolveSibling("upgrade/SD01R__allow_logical_delete.sql");
        try (var paths = Files.walk(SQL.getParent())) {
            assertThat(paths.filter(path -> path.toString().endsWith(".sql")).toList())
                    .containsExactlyInAnyOrder(schema, INITIALIZE,
                            SQL.resolveSibling("upgrade/WP01__review_warehouse_access.sql"),
                            SQL.resolveSibling("upgrade/WP01__upgrade_warehouse_scope.sql"),
                            SQL.resolveSibling("upgrade/WP05__review_user_directory.sql"),
                            SQL.resolveSibling("upgrade/WP05__upgrade_user_directory.sql"),
                            SQL.resolveSibling("upgrade/WP05R__review_grant_operation.sql"),
                            SQL.resolveSibling("upgrade/WP05R__upgrade_grant_operation.sql"),
                            SQL.resolveSibling("upgrade/UXR3__review_grant_labels.sql"),
                            SQL.resolveSibling("upgrade/UXR3__upgrade_grant_labels.sql"), deletion, visibility);
        }
        assertThat(Files.readString(deletion))
                .containsOnlyOnce("ALTER TABLE reference_product")
                .containsOnlyOnce("ALTER TABLE reference_warehouse")
                .contains("ck_reference_product_deleted CHECK (deleted = 0)",
                        "ck_reference_warehouse_deleted CHECK (deleted = 0)")
                .doesNotContain("DROP ", "UPDATE ", "INSERT ", "DELETE ", "permission_", "reference_grant_");
        assertThat(Files.readString(schema)).contains("CREATE TABLE reference_permission_policy (",
                        "CREATE TABLE reference_permission_policy_audit (", "CREATE TABLE reference_grant_confirmation (",
                        "CREATE TABLE reference_product (", "CREATE TABLE reference_warehouse (",
                        "CREATE TABLE reference_warehouse_scope (", "CREATE TABLE reference_warehouse_scope_item (",
                        "read_mode VARCHAR", "write_mode VARCHAR", "can_write TINYINT",
                        "CREATE TABLE reference_grant_operation (")
                .doesNotContain("INSERT INTO", "DROP TABLE", "ALTER TABLE", "IF NOT EXISTS", "UTC");
        // 已冻结的首次字段增量按原版核对。新装不设标记取值约束，第二步升级只移除原约束并更新说明。
        String next = Files.readString(visibility);
        String current = Files.readString(schema);
        for (String table : List.of("reference_product", "reference_warehouse")) {
            String constraint = "ck_" + table + "_deleted";
            assertThat(current).doesNotContain(constraint);
            assertThat(next).containsOnlyOnce("ALTER TABLE " + table).containsOnlyOnce("DROP CHECK " + constraint);
        }
        assertThat(next).doesNotContain("ADD CONSTRAINT", "UPDATE ", "DELETE ", "INSERT ", "permission_", "reference_grant_");
        String operation = current.substring(current.indexOf("CREATE TABLE reference_grant_operation (")).strip();
        // WP05R 原建表和增量列、约束须逐字对应本次新装，不能通过改写旧脚本隐藏升级差异。
        String labels = operation.substring(operation.indexOf("    role_name VARCHAR"), operation.indexOf("    PRIMARY KEY"));
        String extra = operation.substring(operation.indexOf(",\n    -- 旧记录和终态"), operation.indexOf("\n) ENGINE"));
        String previous = operation.replace(labels, "").replace(extra, "");
        assertThat(Files.readString(SQL.resolveSibling("upgrade/WP05R__upgrade_grant_operation.sql")))
                .containsOnlyOnce(previous).doesNotContain("DROP TABLE", "ALTER TABLE", "IF NOT EXISTS");
        String constraint = extra.substring(extra.indexOf("CONSTRAINT ck_grant_labels"));
        assertThat(Files.readString(SQL.resolveSibling("upgrade/UXR3__upgrade_grant_labels.sql")))
                .containsOnlyOnce("ALTER TABLE reference_grant_operation\n" + labels.replace("    ", "    ADD COLUMN ")
                        + "    ADD " + constraint + ";")
                .doesNotContain("DROP TABLE", "DROP COLUMN", "UPDATE reference_grant_operation");
        assertThat(Files.readString(INITIALIZE)).containsOnlyOnce("START TRANSACTION;").containsOnlyOnce("COMMIT;")
                .containsSubsequence("START TRANSACTION;", "FROM permission_write_lock", "FOR UPDATE;",
                        "b.first_user_id, b.closed_by", "FROM user_bootstrap", "FOR SHARE;", "CURRENT_TIMESTAMP(6)",
                        "INSERT INTO permission_definition", "INSERT INTO permission_role (", "LAST_INSERT_ID()",
                        "INSERT INTO permission_role_permission", "INSERT INTO permission_subject_role",
                        "@actual_first_id, @role_id", "INSERT INTO reference_permission_policy",
                        "INSERT INTO reference_warehouse_scope", "@actual_first_id, 'ALL', 'ALL', 1", "COMMIT;", "changed_at_local")
                .doesNotContain("UTC_TIMESTAMP", "time_zone", "TEMPORARY", "CREATE TABLE", "DROP TABLE",
                        "INSERT IGNORE", "REPLACE INTO", "ON DUPLICATE KEY", "upgrade_actor");
    }

    /** 空角色保留概览和个人中心，管理分组仅包含授权的业务页。 */
    @Test
    void menusUseOnlyTheirOwnEffectiveReadPermission() {
        var basic = AccessContextController.menus(Set.of());
        assertThat(basic).extracting(AccessContextController.Menu::route).containsExactly("Overview", "PersonalCenter");
        var reader = AccessContextController.menus(Set.of(USER_READ, ROLE_READ));
        assertThat(reader).extracting(AccessContextController.Menu::route)
                .containsExactly("Overview", "SystemManagement", "PersonalCenter");
        assertThat(reader.get(1).children()).extracting(AccessContextController.Menu::route)
                .isEqualTo(List.of("UserManagement", "RoleManagement"));
        var catalog = AccessContextController.menus(Set.of(PRODUCT_READ, WAREHOUSE_READ, ORGANIZATION_READ));
        assertThat(catalog.get(1).children()).extracting(AccessContextController.Menu::route)
                .containsExactly("OrganizationManagement", "ProductManagement", "WarehouseManagement");
        assertThat(AccessContextController.menus(BUSINESS_WRITES)).isEqualTo(basic);
        for (var access : List.of(Set.of(USER_DIRECTORY_READ), Set.of(USER_READ),
                Set.of(USER_READ, USER_DIRECTORY_READ))) {
            var menus = AccessContextController.menus(access);
            assertThat(menus.get(1).children()).extracting(AccessContextController.Menu::route)
                    .containsExactly("UserManagement");
        }
    }
}
