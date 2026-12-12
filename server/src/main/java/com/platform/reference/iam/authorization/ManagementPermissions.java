package com.platform.reference.iam.authorization;

import java.util.Set;

/** 本版本管理动作编码。系统约束独立于数据库策略，未登记编码不可参与委派。 */
public final class ManagementPermissions {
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

    /** 仅此五项允许全局启停，均强制保护。 */
    public static final Set<String> USER_WRITES = Set.of(USER_CREATE, USER_UPDATE, USER_DISABLE, USER_RESTORE, USER_RESET);
    /** 只允许额外保护这三项查询，不能关闭必要的查询入口。 */
    public static final Set<String> QUERIES = Set.of(USER_READ, ROLE_READ, PERMISSION_READ);
    /** 始终禁止分给普通角色或在线启停，且强制保护。 */
    public static final Set<String> CORE = Set.of(ROLE_CREATE, ROLE_UPDATE, ROLE_ENABLE, ROLE_DISABLE,
            ROLE_PERMISSIONS, USER_ROLES, STATUS_MANAGE, POLICY_MANAGE);

    private ManagementPermissions() {}
}
