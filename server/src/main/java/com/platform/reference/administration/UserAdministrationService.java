package com.platform.reference.administration;

import java.util.Set;

import com.platform.capability.user.api.command.ChangePassword;
import com.platform.capability.user.api.command.CreateUser;
import com.platform.capability.user.api.command.ResetPassword;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.iam.authorization.ManagementAuthorization.Options;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.PolicyConflict;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;

import static com.platform.reference.administration.AdministrationDtos.*;

/** 管理端先核对动作与目标，再交 User 执行其授权、校验、行锁及写事务。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class UserAdministrationService {
    private final UserManagementService users;
    private final ManagementAuthorization authorization;

    /** 仅依赖平台公开服务与本应用的管理策略。 */
    UserAdministrationService(UserManagementService users, ManagementAuthorization authorization) {
        this.users = users;
        this.authorization = authorization;
    }

    /** 列表动作覆盖全部账户；仅对有管理可见性的请求读取本页保护标志。 */
    PageResult<AccountView> list(PageRequest page) {
        authorization.requireUserAction(UserAction.LIST, null);
        var accounts = users.list(page);
        var access = authorization.pageAccess();
        return mapPage(accounts, user -> AccountView.from(user, authorization.options(access, user.userId(), user.status())));
    }

    /** 管理详情即使指向自己也要求全局用户读取资格。 */
    AccountView account(long id) {
        authorization.requireUserAction(UserAction.READ, id);
        var user = users.findById(id).orElseThrow(() -> new CoreException(UserErrorCode.ACCOUNT_UNAVAILABLE));
        return AccountView.from(user, authorization.options(authorization.pageAccess(), id, user.status()));
    }

    /** 由 User 负责规范化、密码策略和原子开户。新建的普通账户无初始角色。 */
    AccountView create(CreateAccountInput input) {
        authorization.requireUserAction(UserAction.CREATE, null);
        var profile = input.profile() == null ? null : input.profile().profile();
        var created = users.create(new CreateUser(input.username(), profile, input.password()));
        // 应用创建路径不附赠角色。User 独立报告账户及凭据持久化事实。
        BusinessEvents.record("account", "create-without-grants", "returned");
        return AccountView.from(created, new Options(false, Set.of()));
    }

    /** 管理端修改目标普通资料，保留 User 本人契约及资料替换语义。 */
    AccountView updateProfile(long id, EditProfileInput input) {
        var current = authorization.profileForUpdate(users, id);
        if (input.original() != null && !current.equals(input.original().profile())) {
            BusinessEvents.record("account", "update-profile", "original-changed");
            throw new PolicyConflict("资料已由其他人更新，请关闭窗口并重新打开后编辑。");
        }
        var profile = new UserProfile(input.nickname(), current.avatar(), input.phone(), input.email());
        return AccountView.from(users.updateProfile(id, profile), new Options(null, Set.of()));
    }

    /** 保护判断在 User 写入前完成，已提交的关系通过权威读获得。 */
    void setStatus(long id, AccountStatus status) {
        if (status == null) {
            throw new CoreException(UserErrorCode.INVALID_REQUEST);
        }
        if (status == AccountStatus.NORMAL) {
            authorization.requireUserAction(UserAction.RESTORE, id);
            users.restore(id);
        } else {
            authorization.requireUserAction(UserAction.DISABLE, id);
            users.disable(id);
        }
    }

    /** 按权限和目标保护重置其他账户，密码策略和资格版本由 User 维护。 */
    void resetPassword(long id, ResetInput input) {
        authorization.requireUserAction(UserAction.RESET_PASSWORD, id);
        users.resetPassword(new ResetPassword(id, input.newPassword()));
    }

    /** 本人改密只依赖可信身份和原密码验证，资格版本更新使旧会话失效。 */
    void changePassword(ChangeInput input) {
        users.changePassword(new ChangePassword(input.currentPassword(), input.newPassword()));
    }
}
