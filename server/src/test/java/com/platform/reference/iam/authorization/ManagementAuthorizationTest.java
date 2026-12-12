package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.Set;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.core.context.OperatorContext;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 检查管理 SPI 的范围、身份、动作、闭环委派边界与已停用关系的保护。 */
class ManagementAuthorizationTest {
    private static final long ACTOR = 71L;
    private static final long TARGET = 83L;
    private final OperatorContext operator = mock(OperatorContext.class);
    private final PermissionEligibilityService eligibility = mock(PermissionEligibilityService.class);
    private final PermissionManagementService management = mock(PermissionManagementService.class);
    private ManagementAuthorization policy;

    @BeforeEach
    void configure() {
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        beans.registerSingleton("management", management);
        policy = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                beans.getBeanProvider(PermissionManagementService.class));
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        when(operator.requireUserId()).thenReturn(ACTOR);
    }

    /** 实际角色和动作缺一不可，只读角色仍可按已授权的读取动作访问。 */
    @Test
    void distinguishesEffectiveActionFromAdministrativeQualification() {
        when(eligibility.hasPermission(GLOBAL, USER_READ)).thenReturn(true);
        when(eligibility.hasPermission(GLOBAL, USER_CREATE)).thenReturn(true);
        assertThat(policy.userAllowed(ACTOR, UserAction.LIST, null)).isTrue();
        assertThat(policy.userAllowed(ACTOR, UserAction.CREATE, null)).isFalse();
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        assertThat(policy.userAllowed(ACTOR, UserAction.CREATE, null)).isTrue();
        assertThat(policy.userAllowed(ACTOR, UserAction.BOOTSTRAP, null)).isFalse();
        assertThat(policy.userAllowed(TARGET, UserAction.CREATE, null)).isFalse();
        when(eligibility.hasPermission(GLOBAL, USER_CREATE)).thenReturn(false);
        assertThat(policy.userAllowed(ACTOR, UserAction.CREATE, null)).isFalse();
    }

    /** 真实存在的停用角色关系继续阻止改密和停用；内部保护读退出以后不能沿用。 */
    @Test
    void protectsDisabledSystemRoleBindingWithoutGrantingRoleInspection() {
        when(eligibility.hasPermission(GLOBAL, USER_RESET)).thenReturn(true);
        when(eligibility.hasPermission(GLOBAL, USER_DISABLE)).thenReturn(true);
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        var read = request(READ_SUBJECT_ROLES, GLOBAL, TARGET, null, Set.of(), List.of());
        when(management.subjectRoles(GLOBAL, TARGET)).thenAnswer(invocation -> {
            assertThat(policy.authorize(read).allowed()).isTrue();
            return List.of(system(false));
        });
        assertThat(policy.userAllowed(ACTOR, UserAction.DISABLE, TARGET)).isFalse();
        assertThat(policy.userAllowed(ACTOR, UserAction.RESET_PASSWORD, TARGET)).isFalse();
        assertThat(policy.authorize(read).allowed()).isFalse();
        doThrow(new IllegalStateException("目录不可用")).when(management).subjectRoles(GLOBAL, TARGET);
        assertThatIllegalStateException().isThrownBy(() -> policy.userAllowed(ACTOR, UserAction.DISABLE, TARGET));
        assertThat(policy.authorize(read).allowed()).isFalse();
    }

    /** 扩权、撤权和角色状态变更核对实际持有者与精确的配置权限。 */
    @Test
    void checksEveryDelegatedCodeAndAffectedSubjectForRoleMutations() {
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        when(eligibility.hasPermission(eq(GLOBAL), anyString())).thenReturn(true);
        for (var action : List.of(BIND_PERMISSION, UNBIND_PERMISSION, ASSIGN_ROLE, REVOKE_ROLE, ENABLE_ROLE, DISABLE_ROLE)) {
            Long target = action == ASSIGN_ROLE || action == REVOKE_ROLE ? TARGET : null;
            var allowed = policy.authorize(request(action, GLOBAL, target, "reader", Set.of(USER_READ), List.of(TARGET)));
            assertThat(allowed.allowed()).isTrue();
            assertThat(allowed.delegablePermissions()).containsExactlyInAnyOrder(USER_READ, ROLE_READ, PERMISSION_READ);
            assertThat(allowed.selfGrantAllowed()).isFalse();
            assertThat(allowed.crossScopeAllowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, "reader", Set.of(USER_RESET), List.of(TARGET))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, "reader", Set.of(), List.of(TARGET, ACTOR))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, SYSTEM_ADMIN, Set.of(), List.of(TARGET))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, PermissionScope.tenant(2), target, "reader", Set.of(), List.of(TARGET))).allowed()).isFalse();
        }
        when(management.subjectRoles(GLOBAL, TARGET)).thenReturn(List.of(system(false)));
        assertThat(policy.authorize(request(ASSIGN_ROLE, GLOBAL, TARGET, "reader", Set.of(), List.of(TARGET))).allowed()).isFalse();
        assertThat(policy.authorize(request(CREATE_ROLE, GLOBAL, null, SYSTEM_ADMIN, Set.of(), List.of())).allowed()).isFalse();
        assertThat(policy.authorize(request(UPDATE_ROLE, GLOBAL, null, SYSTEM_ADMIN, Set.of(), List.of())).allowed()).isFalse();
    }

    /** 权限目录写入和查看他人实时权限不属于本版开放面；后续回调重新读取实际资格。 */
    @Test
    void rejectsUnsupportedActionsAndRechecksOnEveryCallback() {
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        when(eligibility.hasPermission(GLOBAL, ROLE_CREATE)).thenReturn(true, false);
        var request = request(CREATE_ROLE, GLOBAL, null, "reader", Set.of(), List.of());
        assertThat(policy.authorize(request).allowed()).isTrue();
        assertThat(policy.authorize(request).allowed()).isFalse();
        for (var action : List.of(CREATE_PERMISSION, UPDATE_PERMISSION, ENABLE_PERMISSION, DISABLE_PERMISSION,
                ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE, READ_EFFECTIVE)) {
            assertThat(policy.authorize(request(action, GLOBAL, TARGET, "reader", Set.of(), List.of())).allowed()).isFalse();
        }
        when(operator.getTenantId()).thenReturn(9L);
        assertThat(policy.userAllowed(ACTOR, UserAction.LIST, null)).isFalse();
        assertThat(policy.authorize(request).allowed()).isFalse();
    }

    private static PermissionAuthorizationRequest request(PermissionAction action, PermissionScope scope,
                                                          Long subject, String role, Set<String> codes, List<Long> subjects) {
        return new PermissionAuthorizationRequest(ACTOR, null, action, scope, subject, 12L, null, role, codes, subjects);
    }

    private static PermissionRole system(boolean enabled) {
        return new PermissionRole(34, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, enabled);
    }
}
