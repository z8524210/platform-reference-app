package com.platform.reference.iam.authorization;

import java.util.Set;

/** 本版本管理动作编码。系统约束独立于数据库策略，未登记编码不可参与委派。 */
public final class ManagementPermissions {
    /** 允许全局账户摘要和匹配总数，不能替代完整读取或写入资格。 */
    public static final String USER_DIRECTORY_READ = "user:directory:read";
    public static final String USER_READ = "user:read";
    public static final String USER_CREATE = "user:create";
    public static final String USER_UPDATE = "user:update";
    public static final String USER_DISABLE = "user:disable";
    public static final String USER_RESTORE = "user:restore";
    public static final String USER_RESET = "user:reset-password";
    public static final String ROLE_READ = "role:read";
    public static final String ROLE_CREATE = "role:create";
    public static final String ROLE_UPDATE = "role:update";
    public static final String ROLE_ENABLE = "role:enable";
    public static final String ROLE_DISABLE = "role:disable";
    public static final String PERMISSION_READ = "permission:read";
    public static final String ROLE_PERMISSIONS = "role:permission:manage";
    public static final String USER_ROLES = "user:role:manage";
    public static final String SYSTEM_ADMIN = "system-admin";
    public static final String STATUS_MANAGE = "permission:status:manage";
    public static final String POLICY_MANAGE = "permission:policy:manage";

    public static final String PRODUCT_READ = "product:read";
    public static final String PRODUCT_CREATE = "product:create";
    public static final String PRODUCT_UPDATE = "product:update";
    public static final String PRODUCT_STATUS = "product:status";
    public static final String WAREHOUSE_READ = "warehouse:read";
    public static final String WAREHOUSE_CREATE = "warehouse:create";
    public static final String WAREHOUSE_UPDATE = "warehouse:update";
    public static final String WAREHOUSE_STATUS = "warehouse:status";
    public static final String WAREHOUSE_SCOPE_MANAGE = "warehouse:scope:manage";
    public static final String ORGANIZATION_READ = "organization:read";
    public static final String ORGANIZATION_MANAGE = "organization:manage";

    /** 只有用户维护需要在账户页检查目标保护，其他业务写权限不能触发此读取。 */
    public static final Set<String> USER_WRITES = Set.of(USER_CREATE, USER_UPDATE, USER_DISABLE, USER_RESTORE, USER_RESET);
    /** 普通业务写入可配置委派，始终强制敏感保护。 */
    public static final Set<String> BUSINESS_WRITES = Set.of(USER_CREATE, USER_UPDATE, USER_DISABLE, USER_RESTORE,
            USER_RESET, PRODUCT_CREATE, PRODUCT_UPDATE, PRODUCT_STATUS, WAREHOUSE_CREATE, WAREHOUSE_UPDATE, WAREHOUSE_STATUS);
    /** 首版仅普通业务写入可以在线启停。 */
    public static final Set<String> STATUS_MUTABLE = BUSINESS_WRITES;
    /** 可加额外保护的查询入口，禁止在线停用。 */
    public static final Set<String> QUERIES = Set.of(USER_DIRECTORY_READ, USER_READ, ROLE_READ, PERMISSION_READ,
            PRODUCT_READ, WAREHOUSE_READ, ORGANIZATION_READ);
    /** 始终禁止分给普通角色或在线启停，且强制保护。 */
    public static final Set<String> CORE = Set.of(ROLE_CREATE, ROLE_UPDATE, ROLE_ENABLE, ROLE_DISABLE,
            ROLE_PERMISSIONS, USER_ROLES, STATUS_MANAGE, POLICY_MANAGE, ORGANIZATION_MANAGE, WAREHOUSE_SCOPE_MANAGE);

    /** 菜单和目录回调共用同一规则，不能为只读摘要的人员伪造完整读取权。 */
    public static boolean canReadDirectory(Set<String> permissions) {
        return permissions.contains(USER_DIRECTORY_READ) || permissions.contains(USER_READ);
    }

    private ManagementPermissions() {}
}
