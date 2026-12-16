package com.platform.reference.administration;

import java.util.List;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.iam.authorization.GrantService;
import com.platform.reference.iam.authorization.GrantService.Target;
import com.platform.reference.iam.authorization.PermissionPolicies;
import com.platform.reference.iam.authorization.PermissionPolicyService;
import org.springframework.http.HttpStatus;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.administration.AdministrationDtos.*;

/** GLOBAL 角色、目录与关系的 HTTP 适配；正式 Permission 服务在读写操作内回调本应用管理策略。 */
@RestController
@RequestMapping("/api/admin")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class RoleAdministrationController {
    private final PermissionManagementService permissions;

    private final GrantService grants;
    private final PermissionPolicies policies;
    private final PermissionPolicyService policyService;

    /** 复用管理服务的事务、授权及成功审计。 */
    RoleAdministrationController(PermissionManagementService permissions, PermissionPolicies policies,
                                 PermissionPolicyService policyService, GrantService grants) {
        this.grants = grants;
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
        if (input.enabled()) {
            grant(new Target(ENABLE_PERMISSION, null, null, id), input.confirmation());
        } else {
            requireDisable(input);
            permissions.setPermissionEnabled(id, false);
        }
    }

    /** 单项策略调整，冲突时保留原有绑定。 */
    @PutMapping("/permissions/{id}/policy")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void policy(@PathVariable long id, @RequestBody PolicyInput input) {
        policyService.update(id, input.delegable(), input.additionalSensitive(), input.expected());
    }

    /** 仅向具备相应管理资格的操作者返回本次授予影响。 */
    @GetMapping("/users/{id}/roles/{roleId}/impact")
    GrantService.Preview assignment(@PathVariable long id, @PathVariable long roleId) {
        return grants.preview(new Target(ASSIGN_ROLE, id, roleId, null));
    }

    /** 预览单个角色的权限增量，统计全部配置成员。 */
    @GetMapping("/roles/{id}/permissions/{permissionId}/impact")
    GrantService.Preview binding(@PathVariable long id, @PathVariable long permissionId) {
        return grants.preview(new Target(BIND_PERMISSION, null, id, permissionId));
    }

    /** 预览角色恢复。 */
    @GetMapping("/roles/{id}/status/impact")
    GrantService.Preview roleImpact(@PathVariable long id) {
        return grants.preview(new Target(ENABLE_ROLE, null, id, null));
    }

    /** 预览全局权限恢复。 */
    @GetMapping("/permissions/{id}/status/impact")
    GrantService.Preview permissionImpact(@PathVariable long id) {
        return grants.preview(new Target(ENABLE_PERMISSION, null, null, id));
    }

    /** 预览移除个人角色后其他启用角色提供的建档资格。 */
    @GetMapping("/users/{id}/roles/{roleId}/removal-impact")
    GrantService.Review revokeImpact(@PathVariable long id, @PathVariable long roleId) {
        return grants.removal(new Target(REVOKE_ROLE, id, roleId, null));
    }

    /** 预览共享角色解除单个动作的影响。 */
    @GetMapping("/roles/{id}/permissions/{permissionId}/removal-impact")
    GrantService.Review unbindImpact(@PathVariable long id, @PathVariable long permissionId) {
        return grants.removal(new Target(UNBIND_PERMISSION, null, id, permissionId));
    }

    /** 预览停用角色的建档影响。 */
    @GetMapping("/roles/{id}/disable-impact")
    GrantService.Review disableRoleImpact(@PathVariable long id) {
        return grants.removal(new Target(DISABLE_ROLE, null, id, null));
    }

    /** 预览目录动作停用的建档影响。 */
    @GetMapping("/permissions/{id}/disable-impact")
    GrantService.Review disablePermissionImpact(@PathVariable long id) {
        return grants.removal(new Target(DISABLE_PERMISSION, null, null, id));
    }

    /** 恢复账户前核对原授权。 */
    @GetMapping("/users/{id}/restore-impact")
    GrantService.Review restoreImpact(@PathVariable long id) {
        return grants.restore(id);
    }

    /** 仅在全局范围内检索名称或编码，包含停用角色。空条件和角色分配抽屉沿用原列表契约。 */
    @GetMapping("/roles")
    PageResult<RoleView> roles(PageRequest page, @RequestParam(required = false) String keyword) {
        String term = CatalogInput.keyword(keyword);
        var result = term == null ? permissions.roles(GLOBAL, page) : permissions.searchRoles(GLOBAL, term, page);
        return mapPage(result, RoleView::from);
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
        if (input.enabled()) {
            var confirmation = input.confirmation();
            return RoleView.from(grants.enableRole(id, confirmation == null ? null : confirmation.fingerprint(),
                    confirmation == null ? null : confirmation.answer()));
        }
        requireDisable(input);
        return RoleView.from(permissions.setRoleEnabled(GLOBAL, id, false));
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
    boolean bind(@PathVariable long id, @PathVariable long permissionId,
                 @RequestBody(required = false) ConfirmationInput input) {
        return grant(new Target(BIND_PERMISSION, null, id, permissionId), input);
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
                   @RequestBody(required = false) ConfirmationInput input) {
        return grant(new Target(ASSIGN_ROLE, id, roleId, null), input);
    }

    /** 只有动作和目标来自路径，缺少确认是否允许由服务基于当前范围判断。 */
    private boolean grant(Target target, ConfirmationInput input) {
        return grants.grant(target, input == null ? null : input.fingerprint(), input == null ? null : input.answer());
    }

    /** 停用不接受其他动作的确认数据。 */
    private void requireDisable(RoleStatusInput input) {
        if (input.confirmation() != null) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
    }

    /** 回收单个普通角色，包括已失效的普通绑定。 */
    @DeleteMapping("/users/{id}/roles/{roleId}")
    boolean revoke(@PathVariable long id, @PathVariable long roleId) {
        return permissions.revokeRole(GLOBAL, id, roleId);
    }
}
