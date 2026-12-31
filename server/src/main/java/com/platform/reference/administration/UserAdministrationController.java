package com.platform.reference.administration;

import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.query.UserSearchQuery;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.iam.auth.CatalogRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

import static com.platform.reference.administration.AdministrationDtos.*;

/** 用户管理及本人改密的 HTTP 输入输出。 */
@RestController
@RequestMapping(name = CatalogRequest.MANAGEMENT)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class UserAdministrationController {
    private final UserAdministrationService users;

    /** 所有管理入口统一交给应用服务核对动作。 */
    UserAdministrationController(UserAdministrationService users) {
        this.users = users;
    }

    /** 按单值条件检索摘要。关键词不在 Web 层预处理，保留 User 对空白、码点和字面匹配的统一语义。 */
    @GetMapping("/api/admin/user-directory")
    PageResult<DirectoryEntry> directory(PageRequest page, @RequestParam(required = false) String keyword,
                                         @RequestParam(required = false) String userId,
                                         @RequestParam(required = false) String status) {
        Long id = userId == null ? null : CatalogInput.id(userId);
        return users.directory(new UserSearchQuery(keyword, id, directoryStatus(status)), page);
    }

    /** 不接收空值、大小写变体或带空白的枚举值。 */
    private static AccountStatus directoryStatus(String text) {
        if (text == null) {
            return null;
        }
        return switch (text) {
            case "NORMAL" -> AccountStatus.NORMAL;
            case "DISABLED" -> AccountStatus.DISABLED;
            default -> throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT, "账户状态只能是 NORMAL 或 DISABLED");
        };
    }

    /** 分页读取全局账户。 */
    @GetMapping("/api/admin/users")
    PageResult<AccountView> list(PageRequest page) {
        return users.list(page);
    }

    /** 查询管理详情。 */
    @GetMapping("/api/admin/users/{id}")
    AccountView detail(@PathVariable long id) {
        return users.account(id);
    }

    /** 通过普通开户契约创建账户。 */
    @PostMapping("/api/admin/users")
    AccountView create(@RequestBody CreateAccountInput input) {
        return users.create(input);
    }

    /** 更新普通资料，头像从服务端保留。 */
    @PutMapping(name = CatalogRequest.SHARED, path = "/api/admin/users/{id}/profile")
    AccountView profile(@PathVariable long id, @RequestBody EditProfileInput input) {
        return users.updateProfile(id, input);
    }

    /** 停用或恢复指定账户。 */
    @PutMapping("/api/admin/users/{id}/status")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void status(@PathVariable long id, @RequestBody AccountStatusInput input) {
        users.setStatus(id, input.status());
    }

    /** 管理重置不会交付任何凭据。 */
    @PostMapping("/api/admin/users/{id}/reset-password")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void resetPassword(@PathVariable long id, @RequestBody ResetInput input) {
        users.resetPassword(id, input);
    }

    /** 使用当前可信身份改密，客户端无权指定账户。 */
    @PutMapping("/api/account/password")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void changePassword(@RequestBody ChangeInput input) {
        users.changePassword(input);
    }
}
