package com.platform.reference.administration;

import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

import static com.platform.reference.administration.AdministrationDtos.*;

/** 用户管理及本人改密的 HTTP 输入输出。 */
@RestController
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class UserAdministrationController {
    private final UserAdministrationService users;

    /** 所有管理入口统一交给应用服务核对动作。 */
    UserAdministrationController(UserAdministrationService users) {
        this.users = users;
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
    @PutMapping("/api/admin/users/{id}/profile")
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
