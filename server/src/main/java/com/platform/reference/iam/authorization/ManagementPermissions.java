package com.platform.reference.iam.authorization;

import java.util.Set;

/** 本版本管理动作编码。普通角色只能接受三项查询权限，部署目录由配套 SQL 维护。 */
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
    public static final Set<String> DELEGABLE = Set.of(USER_READ, ROLE_READ, PERMISSION_READ);

    private ManagementPermissions() {}
}
