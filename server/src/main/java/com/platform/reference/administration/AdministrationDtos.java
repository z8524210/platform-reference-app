package com.platform.reference.administration;

import java.util.Set;
import java.util.function.Function;

import com.fasterxml.jackson.annotation.JsonAnySetter;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageResult;
import com.platform.reference.iam.authorization.ManagementAuthorization.Options;
import com.platform.reference.iam.authorization.PermissionPolicies;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 浏览器管理协议。业务 ID 均为字符串，密码只出现在显式输入对象中。 */
public final class AdministrationDtos {
    private AdministrationDtos() {}

    /** 客户端不能额外声明操作者、租户、授权或审计字段。 */
    public interface StrictInput {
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

    /** 原页面快照可供检查并发编辑。旧客户端未提供时仍从权威资料保留当前头像。 */
    record EditProfileInput(String nickname, String avatar, String phone, String email, ProfileInput original)
            implements StrictInput {}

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

    /** 目录只从 User 摘要与当前操作者的可见选项组装，禁止复用完整资料视图。 */
    record DirectoryEntry(String id, String username, String nickname, AccountStatus status,
                          Boolean protectedAccount, Set<String> actions) {
        /** 业务 ID 在进入 JSON 前即转换为十进制字符串。 */
        static DirectoryEntry from(UserSummary user, Options options) {
            return new DirectoryEntry(Long.toString(user.userId()), user.username(), user.nickname(), user.status(),
                    options.protectedAccount(), options.actions());
        }
    }

    /** 管理列表和详情中可见的账户资料；保护状态只对可读取角色关系者显示。 */
    record AccountView(String id, String username, UserProfile profile, AccountStatus status, Boolean protectedAccount, Set<String> actions) {
        /** 转换同次读取的账户快照与保护标志。 */
        static AccountView from(UserAccount user, Options options) {
            return new AccountView(Long.toString(user.userId()), user.username(), user.profile(), user.status(),
                    options.protectedAccount(), options.actions());
        }
    }

    /** 新普通角色的不可变编码及可编辑资料。 */
    record CreateRoleInput(String code, String name, String description) implements StrictInput {}

    /** 角色资料更新不接受编码或状态。 */
    record RoleDetailsInput(String name, String description) implements StrictInput {}

    /** 使用可空包装类型，以便拒绝缺失的目标状态。 */
    record RoleStatusInput(Boolean enabled, ConfirmationInput confirmation) implements StrictInput {}

    /** 全局角色视图与保护标志。 */
    record RoleView(String id, String code, String name, String description, boolean enabled, boolean protectedRole) {
        /** 转换角色快照，公开角色标识按十进制表示。 */
        static RoleView from(PermissionRole role) {
            return new RoleView(Long.toString(role.id()), role.code(), role.name(), role.description(), role.enabled(),
                    SYSTEM_ADMIN.equals(role.code()));
        }
    }

    /** 仅提交预览摘要和本次明确确认的结果，不接受任何凭据、主体或影响清单。 */
    record ConfirmationInput(String fingerprint, String answer) implements StrictInput {}

    /** 仅提供一个目标属性和该属性的页面原值。 */
    record PolicyInput(Boolean delegable, Boolean additionalSensitive, Boolean expected) implements StrictInput {}

    /** 目录状态归 Permission；另两项为实际策略，三个可变标志只表示规则允许范围。 */
    record PermissionView(String id, String code, String name, String description, boolean enabled, boolean delegable,
                          boolean sensitive, boolean statusMutable, boolean delegationMutable, boolean protectionMutable) {
        /** 只合并同一稳定编码的策略，缺失时中断响应。 */
        static PermissionView from(PermissionDefinition permission, PermissionPolicies.Snapshot snapshot) {
            String code = permission.code();
            var rule = snapshot.require(code);
            return new PermissionView(Long.toString(permission.id()), code, permission.name(), permission.description(),
                    permission.enabled(), rule.delegable(), rule.sensitive(), STATUS_MUTABLE.contains(code),
                    !CORE.contains(code), QUERIES.contains(code));
        }
    }

    /** 保留 L0 的实际页码、总数和顺序，仅转换本页的业务记录。 */
    static <T, R> PageResult<R> mapPage(PageResult<T> page, Function<T, R> transform) {
        return new PageResult<>(page.request(), page.totalItems(), page.items().stream().map(transform).toList());
    }
}
