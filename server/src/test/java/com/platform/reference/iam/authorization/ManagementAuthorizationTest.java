package com.platform.reference.iam.authorization;

import java.util.HashMap;
import java.util.List;
import java.util.Set;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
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
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;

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
    private final GrantConfirmation confirmation = new GrantConfirmation(new JdbcTemplate(),
            mock(PlatformTransactionManager.class));
    private final PermissionPolicies policies = new PermissionPolicies(null) {
        @Override public Snapshot load() {
            return new Snapshot(java.util.Map.copyOf(rules));
        }
    };
    private final HashMap<String, PermissionPolicies.Rule> rules = new HashMap<>();

    @BeforeEach
    void configure() {
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        beans.registerSingleton("management", management);
        policy = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                new ConfiguredPermissions(operator, beans.getBeanProvider(PermissionManagementService.class)), policies,
                confirmation, null);
        for (var group : List.of(BUSINESS_WRITES, QUERIES, CORE)) {
            group.forEach(code -> rules.put(code, new PermissionPolicies.Rule(code, true, false)));
        }
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        when(operator.requireUserId()).thenReturn(ACTOR);
    }

    /** 普通动作无需系统角色，核心动作仍要求角色和动作同时有效。 */
    @Test
    void distinguishesEffectiveActionFromAdministrativeQualification() {
        when(eligibility.hasPermission(GLOBAL, USER_READ)).thenReturn(true);
        when(eligibility.hasPermission(GLOBAL, USER_CREATE)).thenReturn(true);
        assertThat(policy.userAllowed(ACTOR, UserAction.LIST, null)).isTrue();
        assertThat(policy.userAllowed(ACTOR, UserAction.CREATE, null)).isTrue();
        when(eligibility.hasPermission(GLOBAL, ROLE_CREATE)).thenReturn(true);
        assertThat(policy.authorize(request(CREATE_ROLE, GLOBAL, null, "reader", Set.of(), List.of())).allowed()).isFalse();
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
            assertThat(allowed.delegablePermissions()).isEqualTo(
                    Set.of(BIND_PERMISSION, ENABLE_ROLE, ASSIGN_ROLE).contains(action) ? Set.of(USER_READ) : Set.of());
            assertThat(allowed.selfGrantAllowed()).isFalse();
            assertThat(allowed.crossScopeAllowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, "reader", Set.of(ROLE_CREATE), List.of(TARGET))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, "reader", Set.of(USER_RESET), List.of(TARGET))).allowed())
                    .isEqualTo(action != ASSIGN_ROLE && action != BIND_PERMISSION && action != ENABLE_ROLE);
            assertThat(policy.authorize(request(action, GLOBAL, target, "reader", Set.of(), List.of(TARGET, ACTOR))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, SYSTEM_ADMIN, Set.of(), List.of(TARGET))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, PermissionScope.tenant(2), target, "reader", Set.of(), List.of(TARGET))).allowed()).isFalse();
        }
        when(management.subjectRoles(GLOBAL, TARGET)).thenReturn(List.of(system(false)));
        assertThat(policy.authorize(request(ASSIGN_ROLE, GLOBAL, TARGET, "reader", Set.of(), List.of(TARGET))).allowed()).isFalse();
        assertThat(policy.authorize(request(CREATE_ROLE, GLOBAL, null, SYSTEM_ADMIN, Set.of(), List.of())).allowed()).isFalse();
        assertThat(policy.authorize(request(UPDATE_ROLE, GLOBAL, null, SYSTEM_ADMIN, Set.of(), List.of())).allowed()).isFalse();
    }

    /** 不接受缺少目标的目录操作或查看他人实时权限；后续回调重新读取实际资格。 */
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

    /** 停用关系仍受保护，内部精确角色读不能变成其他角色或对外读取授权。 */
    @Test
    void protectsConfiguredPermissionsAndClearsInternalReads() {
        when(eligibility.hasPermission(GLOBAL, USER_RESET)).thenReturn(true);
        when(management.subjectRoles(GLOBAL, TARGET)).thenReturn(List.of(new PermissionRole(12, GLOBAL, "ops", "运维", null, false)));
        var read = request(READ_ROLE_PERMISSIONS, GLOBAL, null, null, Set.of(), List.of());
        when(management.rolePermissions(GLOBAL, 12)).thenAnswer(call -> {
            assertThat(policy.authorize(read).allowed()).isTrue();
            assertThat(policy.authorize(new PermissionAuthorizationRequest(ACTOR, null, READ_ROLE_PERMISSIONS,
                    GLOBAL, null, 14L, null, null, Set.of(), List.of())).allowed()).isFalse();
            return List.of(new PermissionDefinition(1, USER_READ, "查询", null, false));
        });
        assertThat(policy.userAllowed(ACTOR, UserAction.RESET_PASSWORD, TARGET)).isTrue();
        rules.put(USER_READ, new PermissionPolicies.Rule(USER_READ, true, true));
        assertThat(policy.userAllowed(ACTOR, UserAction.RESET_PASSWORD, TARGET)).isFalse();
        rules.remove(USER_READ);
        assertThatThrownBy(() -> policy.userAllowed(ACTOR, UserAction.RESET_PASSWORD, TARGET))
                .isInstanceOf(com.platform.core.exception.CoreException.class);
        assertThat(policy.authorize(read).allowed()).isFalse();
    }

    /** 自授例外只覆盖系统角色恢复可启停的单一写动作，其他全局权限和普通角色都不适用。 */
    @Test
    void limitsRestorationToExistingAdminImpact() {
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        when(eligibility.hasPermission(GLOBAL, STATUS_MANAGE)).thenReturn(true);
        for (var code : rules.keySet()) {
            var request = new PermissionAuthorizationRequest(ACTOR, null, ENABLE_PERMISSION_IN_ROLE,
                    GLOBAL, null, 34L, 6L, SYSTEM_ADMIN, Set.of(code), List.of(ACTOR));
            assertThat(policy.authorize(request).allowed()).isFalse();
            var digest = new GrantService.Digest();
            digest.add(ACTOR);
            var scope = new GrantService.Scope(ACTOR, new GrantService.Target(ENABLE_PERMISSION, null, null, 6L),
                    Set.of(code), java.util.Map.of(34L, digest.finish()),
                    new GrantService.Preview("恢复", List.of(code), List.of(code), 1, 1, GrantService.Kind.CHECK, "scope", null));
            confirmation.execute(scope, "scope", "CHECK", () -> {
                var result = policy.authorize(request);
                assertThat(result.allowed()).isEqualTo(STATUS_MUTABLE.contains(code));
                assertThat(result.selfGrantAllowed()).isEqualTo(STATUS_MUTABLE.contains(code));
                assertThat(result.delegablePermissions()).isEqualTo(result.allowed() ? Set.of(code) : Set.of());
                return false;
            });
            assertThat(policy.authorize(request).allowed()).isFalse();
        }
        assertThat(policy.authorize(new PermissionAuthorizationRequest(ACTOR, null, ENABLE_PERMISSION_IN_ROLE,
                GLOBAL, null, 35L, 6L, "reader", Set.of(USER_UPDATE), List.of(ACTOR))).allowed()).isFalse();
    }

    private static PermissionAuthorizationRequest request(PermissionAction action, PermissionScope scope,
                                                          Long subject, String role, Set<String> codes, List<Long> subjects) {
        return new PermissionAuthorizationRequest(ACTOR, null, action, scope, subject, action == READ_SUBJECT_ROLES ? null : 12L, null, role, codes, subjects);
    }

    private static PermissionRole system(boolean enabled) {
        return new PermissionRole(34, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, enabled);
    }
}
