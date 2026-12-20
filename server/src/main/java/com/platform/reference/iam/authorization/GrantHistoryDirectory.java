package com.platform.reference.iam.authorization;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;

import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperations.CurrentUser;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

/** 本人办理页的当前人员投影。只消费 User 目录摘要，不读取详情或推断账户的办理资格。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class GrantHistoryDirectory {
    private static final Pattern USERNAME = Pattern.compile("[a-z0-9][a-z0-9_.-]{2,31}");
    private final UserManagementService users;
    private final ManagementAuthorization authorization;

    /** 目录授权由 User 回调独立决定，返回时再按原请求身份核实披露资格。 */
    GrantHistoryDirectory(UserManagementService users, ManagementAuthorization authorization) {
        this.users = users;
        this.authorization = authorization;
    }

    /** 按最终入页的全部动作复核。人员键经目录预筛并按正 ID 升序去重，空批不增加读取。 */
    List<CurrentUser> read(long actor, List<Long> subjects, Set<PermissionAction> pageActions) {
        if (subjects.isEmpty()) {
            return List.of();
        }
        Map<Long, Optional<UserSummary>> summaries;
        try {
            summaries = users.userSummaries(subjects);
        } catch (CoreException failure) {
            if (failure.errorCode() != UserErrorCode.ACCESS_DENIED) {
                throw failure;
            }
            // User 将拒绝与策略异常收敛为同一码。仅在同一身份已无目录权时省略摘要，
            // 本地仍允许则无法确认两端授权一致，按管理接口的固定故障返回。
            if (authorization.historyDirectoryAllowed(actor, pageActions)) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE, failure);
            }
            return List.of();
        } catch (UnsupportedOperationException unsupported) {
            // 替换服务未实现批读，不能回落到逐人读取或把整页误报为缺失。
            throw new CoreException(CoreErrorCode.INTERNAL_ERROR, unsupported);
        }
        if (summaries == null || !subjects.equals(new ArrayList<>(summaries.keySet()))) {
            throw new CoreException(UserErrorCode.STORAGE_FAILURE);
        }
        var result = new ArrayList<CurrentUser>(subjects.size());
        for (long id : subjects) {
            var item = summaries.get(id);
            if (item == null) {
                throw new CoreException(UserErrorCode.STORAGE_FAILURE);
            }
            item.ifPresent(user -> result.add(project(id, user)));
        }
        return authorization.historyDirectoryAllowed(actor, pageActions) ? List.copyOf(result) : List.of();
    }

    /** 替换实现同样必须返回匹配的规范摘要。保留停用账户，状态不对外发送。 */
    private static CurrentUser project(long id, UserSummary user) {
        String name = user.nickname();
        if (user.userId() != id || user.status() == null
                || user.username() == null || !USERNAME.matcher(user.username()).matches()
                || name == null || name.isEmpty() || !name.equals(name.strip())
                || name.codePointCount(0, name.length()) > 64 || name.codePoints().anyMatch(Character::isISOControl)
                || !StandardCharsets.UTF_8.newEncoder().canEncode(name)) {
            throw new CoreException(UserErrorCode.STORAGE_FAILURE);
        }
        return new CurrentUser(Long.toString(id), user.username(), name);
    }
}
