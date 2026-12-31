package com.platform.reference.iam.authorization;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.enums.PermissionBatchAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantService.Direction;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.transaction.PlatformTransactionManager;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

/** 账户影响独立于仓库核对和敏感确认。结构化字段不披露其他成员及无权读取的配置。 */
class AccountImpactTest {
    private static final Set<String> IMPACT = Set.of(USER_READ, ROLE_READ, PERMISSION_READ, USER_ROLES, ROLE_PERMISSIONS);
    private static final long ACTOR = 130;
    private static final long SUBJECT = 9007199254740993L;
    private static final PermissionRole ROLE = new PermissionRole(17, GLOBAL, "sample", "角色 → 核对", null, true);
    private static final PermissionDefinition READ = new PermissionDefinition(11, USER_READ, "客户自定义", null, true);
    private static final PermissionDefinition EDIT = new PermissionDefinition(12, USER_UPDATE, "编辑", null, true);
    private final PermissionEligibilityService eligibility = mock(PermissionEligibilityService.class);
    private final PermissionManagementService permissions = mock(PermissionManagementService.class);
    private final UserManagementService users = mock(UserManagementService.class);
    private GrantService grants;
    private ManagementAuthorization authorization;

    @BeforeEach
    void configure() {
        var operator = mock(OperatorContext.class);
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.requireUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("permissions", permissions);
        beans.registerSingleton("eligibility", eligibility);
        var configured = new ConfiguredPermissions(operator, beans.getBeanProvider(PermissionManagementService.class));
        var policies = new PermissionPolicies(null, mock(PlatformTransactionManager.class)) {
            @Override
            public Snapshot load() {
                return new Snapshot(Map.of(USER_READ, new Rule(USER_READ, true, false),
                        PRODUCT_READ, new Rule(PRODUCT_READ, true, false),
                        USER_UPDATE, new Rule(USER_UPDATE, true, false)));
            }
        };
        authorization = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                configured, policies, null, null);
        grants = new GrantService(authorization, permissions, users, configured, policies, null, null);
        var granted = Set.of(USER_READ, ROLE_READ, PERMISSION_READ, USER_ROLES, ROLE_PERMISSIONS, ROLE_DISABLE, USER_RESTORE);
        when(eligibility.effectiveRoles(GLOBAL, ACTOR))
                .thenReturn(List.of(new PermissionRole(8, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, true)));
        when(eligibility.matchedPermissions(GLOBAL, IMPACT)).thenReturn(IMPACT);
        when(eligibility.hasPermission(eq(GLOBAL), anyString())).thenAnswer(call -> granted.contains(call.getArgument(1)));
        when(permissions.role(GLOBAL, ROLE.id())).thenReturn(Optional.of(ROLE));
        when(permissions.rolePermissions(GLOBAL, ROLE.id())).thenReturn(List.of(READ));
        when(permissions.configuredPermissionsByRole(GLOBAL, List.of(ROLE.id()))).thenAnswer(call -> {
            var batch = new PermissionBatchRequest(ACTOR, null, GLOBAL, PermissionBatchAction.ROLE_PERMISSIONS,
                    List.of(ROLE.id()), null, 0);
            assertThat(authorization.authorizeBatch(batch).allowed()).isTrue();
            return Map.of(ROLE.id(), List.of(READ));
        });
    }

    /** 存量普通完整读取也提示组合风险。只核验当前对象，不扫描成员、不增加确认或伪造生效人数。 */
    @Test
    void ordinaryAssignmentIdentifiesBothObjectsWithoutFingerprint() throws Exception {
        when(users.findById(SUBJECT)).thenReturn(Optional.of(account(AccountStatus.NORMAL)));
        var preview = grants.preview(new Target(ASSIGN_ROLE, SUBJECT, ROLE.id(), null));
        assertThat(preview.kind()).isEqualTo(GrantService.Kind.NONE);
        assertThat(preview.fingerprint()).isNull();
        assertThat(preview.warehouseImpact()).isNull();
        assertThat(preview.accounts()).isZero();
        assertThat(preview.effective()).isZero();
        assertThat(preview.accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.GRANT, true, List.of(USER_READ), false, SUBJECT, ROLE.id(), null));
        var json = new ObjectMapper().valueToTree(preview).path("accountImpact");
        assertThat(json.path("subjectId").textValue()).isEqualTo(Long.toString(SUBJECT));
        assertThat(json.path("roleId").textValue()).isEqualTo(Long.toString(ROLE.id()));
        assertThat(json.path("permissionId").isNull()).isTrue();
        verify(eligibility).hasPermission(GLOBAL, USER_READ);
        verify(users, never()).list(any());
    }

    /** 解除敏感配置可能降低保护，单纯停用不会。缺仓库资格不应掩盖可查证的账户组合。 */
    @Test
    void removingAndSuspendingAreDifferentEvenWithoutWarehouseInspection() {
        when(permissions.subjectRoles(GLOBAL, SUBJECT)).thenReturn(List.of(ROLE));
        when(permissions.rolePermissions(GLOBAL, ROLE.id())).thenReturn(List.of(EDIT, READ));
        var suspend = grants.removal(new Target(DISABLE_ROLE, null, ROLE.id(), null));
        assertThat(suspend.warehouseImpact()).isEqualTo(WarehouseGrantImpact.UNKNOWN);
        assertThat(suspend.accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.SUSPEND, true, List.of(USER_READ, USER_UPDATE), false, null, ROLE.id(), null));
        var revoke = grants.removal(new Target(REVOKE_ROLE, SUBJECT, ROLE.id(), null));
        assertThat(revoke.accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.REMOVE, true, List.of(USER_READ, USER_UPDATE), true, SUBJECT, ROLE.id(), null));
        var unbind = grants.removal(new Target(UNBIND_PERMISSION, null, ROLE.id(), READ.id()));
        assertThat(unbind.accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.REMOVE, true, List.of(USER_READ), false, null, ROLE.id(), READ.id()));
        verifyNoInteractions(users);
    }

    /** 停用绑定仍可能保护账户，实际收回后不能把其他角色或其他权限当成原关系。 */
    @Test
    void removalRechecksConfiguredBindingsAndDoesNotDiscloseStaleProtection() {
        var inactive = new PermissionRole(ROLE.id(), GLOBAL, ROLE.code(), ROLE.name(), null, false);
        var other = new PermissionRole(18, GLOBAL, "other", ROLE.name(), null, true);
        var disabled = new PermissionDefinition(EDIT.id(), USER_UPDATE, EDIT.name(), null, false);
        when(permissions.role(GLOBAL, ROLE.id())).thenReturn(Optional.of(inactive));
        when(permissions.subjectRoles(GLOBAL, SUBJECT)).thenReturn(List.of(inactive, other));
        when(permissions.rolePermissions(GLOBAL, ROLE.id())).thenReturn(List.of(disabled, READ));
        var unbind = new Target(UNBIND_PERMISSION, null, ROLE.id(), EDIT.id());
        var revoke = new Target(REVOKE_ROLE, SUBJECT, ROLE.id(), null);
        assertThat(grants.removal(revoke).accountImpact().protectionMayDecrease()).isTrue();
        assertThat(grants.removal(unbind).accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.REMOVE, true, List.of(USER_UPDATE), true, null, ROLE.id(), EDIT.id()));
        when(permissions.subjectRoles(GLOBAL, SUBJECT)).thenReturn(List.of(other));
        assertThat(grants.removal(revoke)).isEqualTo(new GrantService.Review(WarehouseGrantImpact.UNKNOWN,
                new GrantService.AccountImpact(Direction.REMOVE, false, List.of(), false, SUBJECT, ROLE.id(), null)));
        when(permissions.rolePermissions(GLOBAL, ROLE.id())).thenReturn(List.of(READ));
        assertThat(grants.removal(unbind)).isEqualTo(new GrantService.Review(WarehouseGrantImpact.UNKNOWN,
                new GrantService.AccountImpact(Direction.REMOVE, false, List.of(), false, null, ROLE.id(), EDIT.id())));
        verify(permissions, times(2)).subjectRoles(GLOBAL, SUBJECT);
        verify(permissions, times(3)).rolePermissions(GLOBAL, ROLE.id());
        verify(permissions, never()).rolePermissions(GLOBAL, other.id());
        verifyNoInteractions(users);
    }

    /** 只有原办理动作时返回未核实，不为预览预读账户、角色和权限。 */
    @Test
    void insufficientInspectionRightsPreventRelationshipReads() {
        when(eligibility.matchedPermissions(GLOBAL, IMPACT)).thenReturn(Set.of(USER_ROLES, ROLE_PERMISSIONS));
        for (var target : List.of(new Target(REVOKE_ROLE, SUBJECT, ROLE.id(), null),
                new Target(UNBIND_PERMISSION, null, ROLE.id(), READ.id()))) {
            assertThat(grants.removal(target)).isEqualTo(new GrantService.Review(WarehouseGrantImpact.UNKNOWN,
                    new GrantService.AccountImpact(Direction.REMOVE, false, List.of(), false,
                            target.subject(), ROLE.id(), target.permission())));
        }
        verifyNoInteractions(permissions, users);
    }

    /** 即使所选普通角色不含仓库资格，个人撤销预览也不能绕过本人和系统账户保护。 */
    @Test
    void personalRemovalRejectsSelfAndSystemAccountsBeforeReadingRoleContents() {
        when(permissions.subjectRoles(GLOBAL, ACTOR)).thenReturn(List.of(ROLE));
        when(permissions.subjectRoles(GLOBAL, SUBJECT)).thenReturn(List.of(ROLE,
                new PermissionRole(8, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, true)));
        for (long id : List.of(ACTOR, SUBJECT)) {
            assertThatThrownBy(() -> grants.removal(new Target(REVOKE_ROLE, id, ROLE.id(), null)))
                    .isInstanceOfSatisfying(CoreException.class,
                            failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
        }
        verify(permissions, never()).rolePermissions(GLOBAL, ROLE.id());
        verifyNoInteractions(users);
    }

    /** 恢复账户只报告当前仍启用的配置，区分无相关权限与缺少依据。 */
    @Test
    void restoringReportsOnlyEnabledSourcesAndNeverGuessesMissingFacts() {
        when(users.findById(SUBJECT)).thenReturn(Optional.of(account(AccountStatus.DISABLED)));
        when(permissions.subjectRoles(GLOBAL, SUBJECT)).thenReturn(List.of(ROLE,
                new PermissionRole(18, GLOBAL, "former", "停用角色", null, false)));
        var ids = List.of(ROLE.id(), 18L);
        var definitions = new java.util.LinkedHashMap<Long, List<PermissionDefinition>>();
        definitions.put(ROLE.id(), List.of(READ, new PermissionDefinition(12, USER_UPDATE, "停用修改", null, false)));
        definitions.put(18L, List.of(EDIT));
        when(permissions.configuredPermissionsByRole(GLOBAL, ids)).thenAnswer(call -> {
            var batch = new PermissionBatchRequest(ACTOR, null, GLOBAL, PermissionBatchAction.ROLE_PERMISSIONS, ids, null, 0);
            assertThat(authorization.authorizeBatch(batch).allowed()).isTrue();
            return definitions;
        });
        var restored = grants.restore(SUBJECT);
        assertThat(restored.accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.RESTORE, true, List.of(USER_READ), false, SUBJECT, null, null));
        // 目标保护仍核对停用角色，但其配置不会因为恢复账户立即生效。
        definitions.put(ROLE.id(), List.of(new PermissionDefinition(13, PRODUCT_READ, "完整读取", null, true)));
        var unrelated = grants.restore(SUBJECT);
        assertThat(unrelated.accountImpact().verified()).isTrue();
        assertThat(unrelated.accountImpact().codes()).isEmpty();
        when(eligibility.matchedPermissions(GLOBAL, IMPACT)).thenReturn(Set.of(USER_ROLES));
        var unknown = grants.restore(SUBJECT);
        assertThat(unknown.accountImpact()).isEqualTo(new GrantService.AccountImpact(
                Direction.RESTORE, false, List.of(), false, SUBJECT, null, null));
        assertThat(grants.removal(new Target(REVOKE_ROLE, SUBJECT, ROLE.id(), null)).accountImpact())
                .isEqualTo(new GrantService.AccountImpact(
                        Direction.REMOVE, false, List.of(), false, SUBJECT, ROLE.id(), null));
        verify(users, times(2)).findById(SUBJECT);
        verify(permissions, times(3)).subjectRoles(GLOBAL, SUBJECT);
        verify(permissions, times(3)).configuredPermissionsByRole(GLOBAL, ids);
        verify(permissions, never()).rolePermissions(eq(GLOBAL), anyLong());
    }

    private static UserAccount account(AccountStatus status) {
        return new UserAccount(SUBJECT, "person", new UserProfile("同名（甲 → 乙）", null, null, null),
                status, 2, Instant.EPOCH, ACTOR, Instant.EPOCH, ACTOR);
    }
}
