package com.platform.reference.administration;

import java.util.List;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.iam.authorization.PermissionPolicies;
import com.platform.reference.iam.authorization.PermissionPolicyService;
import org.springframework.http.HttpStatus;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.administration.AdministrationDtos.*;

/** GLOBAL 角色、目录与关系的 HTTP 适配；正式 Permission 服务在读写操作内回调本应用管理策略。 */
@RestController
@RequestMapping("/api/admin")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class RoleAdministrationController {
    private final PermissionManagementService permissions;

    private final PermissionPolicies policies;
    private final PermissionPolicyService policyService;

    /** 复用管理服务的事务、授权及成功审计。 */
    RoleAdministrationController(PermissionManagementService permissions, PermissionPolicies policies,
                                 PermissionPolicyService policyService) {
        this.policies = policies;
        this.policyService = policyService;
        this.permissions = permissions;
    }

    /** 查询权限目录及当前实际策略。 */
    @GetMapping("/permissions")
    PageResult<PermissionView> permissions(PageRequest page) {
        var definitions = permissions.permissions(page);
        var snapshot = policies.load();
        return mapPage(definitions, item -> PermissionView.from(item, snapshot));
    }

    /** 由 Permission 校验状态变化对每个角色的影响并完成审计。 */
    @PutMapping("/permissions/{id}/status")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void permissionStatus(@PathVariable long id, @RequestBody RoleStatusInput input) {
        if (input.enabled() == null) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        permissions.setPermissionEnabled(id, input.enabled());
    }

    /** 单项策略调整，冲突时保留原有绑定。 */
    @PutMapping("/permissions/{id}/policy")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void policy(@PathVariable long id, @RequestBody PolicyInput input) {
        policyService.update(id, input.delegable(), input.additionalSensitive(), input.expected());
    }

    /** 授予前提示是否必须进行凭据交接，最终以提交时判定为准。 */
    @GetMapping("/roles/{id}/handover-required")
    boolean handoverRequired(@PathVariable long id) {
        return policyService.needsHandover(id);
    }

    /** 分页查询全局角色，含停用角色。 */
    @GetMapping("/roles")
    PageResult<RoleView> roles(PageRequest page) {
        return mapPage(permissions.roles(GLOBAL, page), RoleView::from);
    }

    /** 根据权威角色标识查询详情。 */
    @GetMapping("/roles/{id}")
    RoleView role(@PathVariable long id) {
        return permissions.role(GLOBAL, id).map(RoleView::from)
                .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
    }

    /** 新建没有授权的普通启用角色。 */
    @PostMapping("/roles")
    RoleView create(@RequestBody CreateRoleInput input) {
        return RoleView.from(permissions.createRole(GLOBAL, input.code(), input.name(), input.description()));
    }

    /** 仅更改角色名称和说明。 */
    @PutMapping("/roles/{id}")
    RoleView update(@PathVariable long id, @RequestBody RoleDetailsInput input) {
        return RoleView.from(permissions.updateRole(GLOBAL, id, input.name(), input.description()));
    }

    /** 变更状态前，Permission 在写锁内读取配置权限与角色持有者。 */
    @PutMapping("/roles/{id}/status")
    RoleView status(@PathVariable long id, @RequestBody RoleStatusInput input) {
        if (input.enabled() == null) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        return RoleView.from(permissions.setRoleEnabled(GLOBAL, id, input.enabled()));
    }

    /** 读取角色实际配置，含已停用的目录条目。 */
    @GetMapping("/roles/{id}/permissions")
    List<PermissionView> permissionsOfRole(@PathVariable long id) {
        var definitions = permissions.rolePermissions(GLOBAL, id);
        var snapshot = policies.load();
        return definitions.stream().map(item -> PermissionView.from(item, snapshot)).toList();
    }

    /** 单项绑定普通角色权限，返回实际是否发生变更。 */
    @PutMapping("/roles/{id}/permissions/{permissionId}")
    boolean bind(@PathVariable long id, @PathVariable long permissionId) {
        return permissions.bindPermission(GLOBAL, id, permissionId);
    }

    /** 单项解除权限，保留已无关系时的幂等结果。 */
    @DeleteMapping("/roles/{id}/permissions/{permissionId}")
    boolean unbind(@PathVariable long id, @PathVariable long permissionId) {
        return permissions.unbindPermission(GLOBAL, id, permissionId);
    }

    /** 读取持久化角色关系，包括目前不起效的关系。 */
    @GetMapping("/users/{id}/roles")
    List<RoleView> rolesOfUser(@PathVariable long id) {
        return permissions.subjectRoles(GLOBAL, id).stream().map(RoleView::from).toList();
    }

    /** 为合格主体授予单个普通角色。 */
    @PutMapping("/users/{id}/roles/{roleId}")
    boolean assign(@PathVariable long id, @PathVariable long roleId,
                   @RequestBody(required = false) HandoverInput input) {
        return policyService.assign(id, roleId, input == null ? null : input.username(),
                input == null ? null : input.newPassword());
    }

    /** 回收单个普通角色，包括已失效的普通绑定。 */
    @DeleteMapping("/users/{id}/roles/{roleId}")
    boolean revoke(@PathVariable long id, @PathVariable long roleId) {
        return permissions.revokeRole(GLOBAL, id, roleId);
    }
}
