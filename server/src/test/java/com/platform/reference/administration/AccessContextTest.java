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
    /** 独立核对实际部署 SQL 中的权限编码，避免 HTTP 和初始化资源各自演进。 */
    @Test
    void deploymentCatalogContainsExactlyImplementedActions() throws Exception {
        String sql = Files.readString(Path.of("../sql/initialization/V001__init_system_permissions.sql"));
        var codes = Pattern.compile("'([a-z][a-z0-9-]*(?::[a-z][a-z0-9-]*)+)'").matcher(sql)
                .results().map(match -> match.group(1)).distinct().toList();
        assertThat(codes).containsExactlyInAnyOrder(USER_READ, USER_CREATE, USER_UPDATE, USER_DISABLE, USER_RESTORE,
                USER_RESET, ROLE_READ, ROLE_CREATE, ROLE_UPDATE, ROLE_ENABLE, ROLE_DISABLE, PERMISSION_READ,
                ROLE_PERMISSIONS, USER_ROLES);
    }

    /** 校验 R02 两项增量和历史目录精确构成十六项，不会因只改常量而漏交付。 */
    @Test
    void upgradeCoversAllStrategiesAndKeepsHistoricalSql() throws Exception {
        var old = Files.readAllBytes(Path.of("../sql/initialization/V001__init_system_permissions.sql"));
        assertThat(java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(old)))
                .isEqualTo("0f389ebe87f9dfeea2a64c912e0bf14efdd474008780fe4990f1824969c0672e");
        var sql = Files.readString(Path.of("../sql/upgrade/V003__init_permission_policy.sql"));
        var codes = Pattern.compile("'([a-z][a-z0-9-]*(?::[a-z][a-z0-9-]*)+)'").matcher(sql)
                .results().map(match -> match.group(1)).distinct().toList();
        assertThat(codes).hasSize(16).containsAll(CORE).containsAll(QUERIES).containsAll(USER_WRITES)
                .contains("permission:status:manage", "permission:policy:manage");
    }

    /** 新装沿用冻结版本的授权、锁、事务和拒绝条件。只允许改变时间来源及对应回执列名。 */
    @Test
    void freshInstallationPreservesApprovedAuthorization() throws Exception {
        for (String source : List.of("initialization/V001__init_system_permissions.sql",
                "upgrade/V003__init_permission_policy.sql")) {
            var original = Path.of("../sql", source);
            var current = Files.readString(Path.of("../sql/time-01").resolve(original.getFileName()));
            var expected = Files.readString(original).replace("UTC_TIMESTAMP(6)", "CURRENT_TIMESTAMP(6)")
                    .replace("changed_at_utc", "changed_at_local");
            assertThat(current).startsWith("-- TIME-01 ").contains("CURRENT_TIMESTAMP(6)", "changed_at_local")
                    .doesNotContain("UTC_TIMESTAMP", "changed_at_utc");
            assertThat(current.substring(current.indexOf('\n') + 1)).isEqualTo(expected);
        }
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
    }
}
