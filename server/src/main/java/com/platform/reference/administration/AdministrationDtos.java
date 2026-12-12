package com.platform.reference.administration;

import java.util.function.Function;

import com.fasterxml.jackson.annotation.JsonAnySetter;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageResult;

import static com.platform.reference.iam.authorization.ManagementPermissions.DELEGABLE;
import static com.platform.reference.iam.authorization.ManagementPermissions.SYSTEM_ADMIN;

/** 浏览器管理协议。业务 ID 均为字符串，密码只出现在显式输入对象中。 */
final class AdministrationDtos {
    private AdministrationDtos() {}

    /** 客户端不能额外声明操作者、租户、授权或审计字段。 */
    interface StrictInput {
        /** 对未知字段统一拒绝，不回显字段值。 */
        @JsonAnySetter
        default void rejectUnknown(String field, Object value) {
            throw new CoreException(CoreErrorCode.INVALID_ARGUMENT);
        }
    }

    /** 完整替换的普通资料，仅昵称必填，由 User 校验长度和内容。 */
    record ProfileInput(String nickname, String avatar, String phone, String email) implements StrictInput {
        /** 转换受控字段，未知字段不得进入 User。 */
        UserProfile profile() {
            return new UserProfile(nickname, avatar, phone, email);
        }
    }

    /** 新建账户输入。 */
    record CreateAccountInput(String username, ProfileInput profile, String password) implements StrictInput {
        /** 避免凭据和个人资料进入诊断。 */
        @Override public String toString() { return "CreateAccountInput[redacted]"; }
    }

    /** 新的目标账户状态。 */
    record AccountStatusInput(AccountStatus status) implements StrictInput {}

    /** 管理员的新密码输入。 */
    record ResetInput(String newPassword) implements StrictInput {
        /** 隐去完整凭据。 */
        @Override public String toString() { return "ResetInput[redacted]"; }
    }

    /** 本人原密码和新密码。 */
    record ChangeInput(String currentPassword, String newPassword) implements StrictInput {
        /** 隐去两份凭据。 */
        @Override public String toString() { return "ChangeInput[redacted]"; }
    }

    /** 管理列表和详情中可见的账户资料；保护状态只对可读取角色关系者显示。 */
    record AccountView(String id, String username, UserProfile profile, AccountStatus status, Boolean protectedAccount) {
        /** 转换同次读取的账户快照与保护标志。 */
        static AccountView from(UserAccount user, Boolean protectedAccount) {
            return new AccountView(Long.toString(user.userId()), user.username(), user.profile(), user.status(), protectedAccount);
        }
    }

    /** 新普通角色的不可变编码及可编辑资料。 */
    record CreateRoleInput(String code, String name, String description) implements StrictInput {}

    /** 角色资料更新不接受编码或状态。 */
    record RoleDetailsInput(String name, String description) implements StrictInput {}

    /** 使用可空包装类型，以便拒绝缺失的目标状态。 */
    record RoleStatusInput(Boolean enabled) implements StrictInput {}

    /** 全局角色视图与保护标志。 */
    record RoleView(String id, String code, String name, String description, boolean enabled, boolean protectedRole) {
        /** 转换角色快照，公开角色标识按十进制表示。 */
        static RoleView from(PermissionRole role) {
            return new RoleView(Long.toString(role.id()), role.code(), role.name(), role.description(), role.enabled(),
                    SYSTEM_ADMIN.equals(role.code()));
        }
    }

    /** 权限目录快照，标明首版普通角色的精确可委派集合。 */
    record PermissionView(String id, String code, String name, String description, boolean enabled, boolean delegable) {
        /** 转换实际目录快照，不根据启用状态变更委派分类。 */
        static PermissionView from(PermissionDefinition permission) {
            return new PermissionView(Long.toString(permission.id()), permission.code(), permission.name(),
                    permission.description(), permission.enabled(), DELEGABLE.contains(permission.code()));
        }
    }

    /** 保留 L0 的实际页码、总数和顺序，仅转换本页的业务记录。 */
    static <T, R> PageResult<R> mapPage(PageResult<T> page, Function<T, R> transform) {
        return new PageResult<>(page.request(), page.totalItems(), page.items().stream().map(transform).toList());
    }
}
