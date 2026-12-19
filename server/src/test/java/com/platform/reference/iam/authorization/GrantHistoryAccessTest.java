package com.platform.reference.iam.authorization;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.stream.LongStream;

import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionCatalogRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.dto.RoleMemberCursor;
import com.platform.capability.permission.api.dto.RoleMemberPage;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.capability.permission.api.enums.PermissionBatchAction.ROLE_MEMBERS;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 真实 L3 策略与替换的 Permission 接口。目录批读跨越服务边界，未授权或残缺时不可交付半页。 */
class GrantHistoryAccessTest {
    private static final long ACTOR = 7;
    private static final long SYSTEM = 8;
    private static final PermissionRole ADMIN = new PermissionRole(SYSTEM, GLOBAL, SYSTEM_ADMIN, "系统管理", null, true);
    private static final PermissionRole ROLE = new PermissionRole(9, GLOBAL, "normal", "普通角色", null, false);
    private static final PermissionDefinition PERMISSION = new PermissionDefinition(11, USER_READ, "读取", null, false);
    private static final List<Long> IDS = List.of(9L);
    private static final PermissionCatalogRequest REQUEST =
            new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_ROLE, IDS);
    private final OperatorContext operator = mock(OperatorContext.class);
    private final PermissionEligibilityService eligibility = mock(PermissionEligibilityService.class);
    private final PermissionManagementService management = mock(PermissionManagementService.class);
    private ConfiguredPermissions configured;
    private ManagementAuthorization policy;

    @BeforeEach
    void prepare() {
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        beans.registerSingleton("management", management);
        when(operator.requireUserId()).thenReturn(ACTOR);
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(ADMIN));
        configured = new ConfiguredPermissions(operator, beans.getBeanProvider(PermissionManagementService.class));
        policy = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                configured, null, null, null);
    }

    /** 缺完整读取仍可撤销，登录身份、动作与启用系统角色均按每个请求重算。 */
    @Test
    void recomputesRealActionsWithoutBorrowingDirectoryRights() {
        when(eligibility.effectivePermissions(GLOBAL, ACTOR)).thenReturn(Set.of(USER_ROLES, USER_DIRECTORY_READ));
        assertThat(policy.history(ACTOR).actions()).containsExactly(REVOKE_ROLE);
        when(eligibility.effectivePermissions(GLOBAL, ACTOR))
                .thenReturn(Set.of(USER_ROLES, USER_READ, ROLE_PERMISSIONS, ROLE_DISABLE, ROLE_ENABLE, STATUS_MANAGE));
        assertThat(policy.history(ACTOR).actions()).containsExactlyInAnyOrder(ASSIGN_ROLE, REVOKE_ROLE,
                BIND_PERMISSION, UNBIND_PERMISSION, ENABLE_PERMISSION, DISABLE_PERMISSION, ENABLE_ROLE, DISABLE_ROLE);
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(
                new PermissionRole(SYSTEM, GLOBAL, SYSTEM_ADMIN, "系统管理", null, false)));
        assertThat(policy.history(ACTOR).actions()).isEmpty();
        assertThatThrownBy(() -> policy.history(12)).isInstanceOf(CoreException.class);
        when(operator.getTenantId()).thenReturn(3L);
        assertThatThrownBy(() -> policy.history(ACTOR)).isInstanceOf(CoreException.class);
        verifyNoInteractions(management);
    }

    /** 旧 SPI、跨线程、错主体、错类型、漏调、重入、重复回调均不能共享本次资格。 */
    @Test
    void permitsExactlyOneMatchingCatalogDecision() {
        assertThat(policy.authorizeCatalog(REQUEST).allowed()).isFalse();
        for (var wrong : List.of(new PermissionCatalogRequest(5, null, GLOBAL, READ_ROLE, IDS),
                new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_PERMISSION, IDS),
                new PermissionCatalogRequest(ACTOR, null, PermissionScope.tenant(3), READ_ROLE, IDS),
                new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_ROLE, List.of(9L, 10L)))) {
            doAnswer(call -> {
                assertThat(policy.authorizeCatalog(wrong).allowed()).isFalse();
                return Map.of();
            }).when(management).rolesByIds(GLOBAL, IDS);
            assertThatThrownBy(() -> configured.historyRoles(ACTOR, IDS)).isInstanceOf(CoreException.class);
            assertThat(configured.readingBatch()).isFalse();
        }
        doReturn(Map.of()).when(management).rolesByIds(GLOBAL, IDS);
        assertThatThrownBy(() -> configured.historyRoles(ACTOR, IDS)).isInstanceOf(CoreException.class);
        doAnswer(call -> {
            assertThat(policy.authorizeBatch(new PermissionBatchRequest(ACTOR, null, GLOBAL, ROLE_MEMBERS,
                    IDS, null, 100)).allowed()).isFalse();
            assertThat(policy.authorizeCatalog(REQUEST).allowed()).isFalse();
            return Map.of();
        }).when(management).rolesByIds(GLOBAL, IDS);
        assertThatThrownBy(() -> configured.historyRoles(ACTOR, IDS)).isInstanceOf(CoreException.class);
        doAnswer(call -> {
            assertThat(CompletableFuture.supplyAsync(() -> policy.authorizeCatalog(REQUEST)).join().allowed()).isFalse();
            assertThatThrownBy(() -> configured.historyRoles(ACTOR, IDS)).isInstanceOf(CoreException.class);
            assertThatThrownBy(() -> configured.role(9)).isInstanceOf(CoreException.class);
            assertThat(policy.authorizeCatalog(REQUEST).allowed()).isTrue();
            assertThat(policy.authorizeCatalog(REQUEST).allowed()).isFalse();
            return Map.of();
        }).when(management).rolesByIds(GLOBAL, IDS);
        assertThatThrownBy(() -> configured.historyRoles(ACTOR, IDS)).isInstanceOf(CoreException.class);
        doThrow(UnsupportedOperationException.class).when(management).rolesByIds(GLOBAL, IDS);
        assertThatThrownBy(() -> configured.historyRoles(ACTOR, IDS)).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.AUTHORITY_FAILURE));
        assertThat(configured.readingBatch()).isFalse();
        assertThat(policy.authorizeCatalog(REQUEST).allowed()).isFalse();
    }

    /** 同批按键去重，保留停用对象，系统角色及不在启停白名单的权限不泄露。 */
    @Test
    void checksActualTargetsWithOneReadPerCatalog() {
        when(eligibility.effectivePermissions(GLOBAL, ACTOR))
                .thenReturn(Set.of(ROLE_PERMISSIONS, ROLE_DISABLE, STATUS_MANAGE));
        catalog(Map.of(9L, Optional.of(ROLE)));
        when(management.permissionsByIds(List.of(11L))).thenAnswer(call -> {
            assertThat(policy.authorizeCatalog(new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_PERMISSION,
                    List.of(11L))).allowed()).isTrue();
            return Map.of(11L, Optional.of(PERMISSION));
        });
        var one = row(1, new Target(BIND_PERMISSION, null, 9L, 11L));
        var two = row(2, new Target(UNBIND_PERMISSION, null, 9L, 11L));
        var three = row(3, new Target(DISABLE_ROLE, null, 9L, null));
        var page = List.of(one, two, three, row(4, new Target(DISABLE_PERMISSION, null, null, 11L)),
                row(5, new Target(DISABLE_ROLE, null, SYSTEM, null)));
        assertThat(policy.history(ACTOR).visible(page)).containsExactly(one, two, three);
        verify(management).rolesByIds(GLOBAL, IDS);
        verify(management).permissionsByIds(List.of(11L));
        verifyNoMoreInteractions(management);
    }

    /** 目标缺失可略过，漏键、对象错位、乱序及错域都不能按无记录返回。 */
    @Test
    void rejectsPartialOrWrongResults() {
        var row = row(1, new Target(DISABLE_ROLE, null, 9L, null));
        when(eligibility.effectivePermissions(GLOBAL, ACTOR)).thenReturn(Set.of(ROLE_DISABLE));
        var access = policy.history(ACTOR);
        catalog(Map.of(9L, Optional.empty()));
        assertThat(access.visible(List.of(row))).isEmpty();
        catalog(Map.of());
        assertThatThrownBy(() -> access.visible(List.of(row))).isInstanceOf(CoreException.class);
        catalog(Map.of(9L, Optional.of(ADMIN)));
        assertThatThrownBy(() -> access.visible(List.of(row))).isInstanceOf(CoreException.class);
        catalog(Map.of(9L, Optional.of(new PermissionRole(9, PermissionScope.tenant(1), "bad", "错域", null, true))));
        assertThatThrownBy(() -> access.visible(List.of(row))).isInstanceOf(CoreException.class);
        var reversed = new LinkedHashMap<Long, Optional<PermissionRole>>();
        reversed.put(10L, Optional.empty());
        reversed.put(9L, Optional.of(ROLE));
        when(management.rolesByIds(GLOBAL, List.of(9L, 10L))).thenAnswer(call -> {
            assertThat(policy.authorizeCatalog(new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_ROLE,
                    List.of(9L, 10L))).allowed()).isTrue();
            return reversed;
        });
        var next = row(2, new Target(DISABLE_ROLE, null, 10L, null));
        assertThatThrownBy(() -> access.visible(List.of(row, next))).isInstanceOf(CoreException.class);
    }

    /** 按系统角色配置成员复核保护，跨越成员页边界时不读人员资料。 */
    @Test
    void preservesConfiguredProtectionAcrossMemberPages() {
        when(eligibility.effectivePermissions(GLOBAL, ACTOR)).thenReturn(Set.of(USER_ROLES));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var first = LongStream.rangeClosed(1, 100).boxed().toList();
        var cursor = new RoleMemberCursor(GLOBAL, SYSTEM, 100);
        members(null, new RoleMemberPage(first, cursor));
        members(cursor, new RoleMemberPage(List.of(105L), null));
        var allowed = row(1, new Target(REVOKE_ROLE, 104L, 9L, null));
        var batch = List.of(allowed, row(2, new Target(REVOKE_ROLE, 100L, 9L, null)),
                row(3, new Target(REVOKE_ROLE, 105L, 9L, null)), row(4, new Target(REVOKE_ROLE, ACTOR, 9L, null)),
                row(5, new Target(ASSIGN_ROLE, 104L, 9L, null)));
        assertThat(policy.history(ACTOR).visible(batch)).containsExactly(allowed);
        members(cursor, new RoleMemberPage(List.of(100L), null));
        assertThatThrownBy(() -> policy.history(ACTOR).visible(batch)).isInstanceOf(CoreException.class);
    }

    /** 续查位置与本批目标一起授权一次。即使后续可见，旧位置当前不可见也必须放弃整页。 */
    @Test
    void validatesAnchorWithFirstBatchAndDoesNotIncludeIt() {
        when(eligibility.effectivePermissions(GLOBAL, ACTOR)).thenReturn(Set.of(ROLE_DISABLE));
        var anchor = row(1, new Target(DISABLE_ROLE, null, 9L, null));
        var next = row(2, new Target(DISABLE_ROLE, null, 9L, null));
        var access = policy.history(ACTOR);
        catalog(Map.of(9L, Optional.of(ROLE)));
        assertThat(access.visibleAfter(anchor, List.of(next))).containsExactly(next);
        verify(management, times(1)).rolesByIds(GLOBAL, IDS);
        var hidden = row(3, new Target(DISABLE_ROLE, null, SYSTEM, null));
        assertThatThrownBy(() -> access.visibleAfter(hidden, List.of(next)))
                .isInstanceOf(GrantOperationConflict.class);
        catalog(Map.of(9L, Optional.empty()));
        assertThatThrownBy(() -> access.visibleAfter(anchor, List.of()))
                .isInstanceOf(GrantOperationConflict.class);
    }

    /** 大段保护行不应重复拉回或读取其目标角色。下次列表重新核实，不能继承上一次排除集合。 */
    @Test
    void skipsOnlyVerifiedProtectedTargetsUntilEndOfRequest() {
        when(eligibility.effectivePermissions(GLOBAL, ACTOR)).thenReturn(Set.of(USER_ROLES));
        members(null, new RoleMemberPage(List.of(ACTOR, 11L, 12L), null));
        var access = policy.history(ACTOR);
        var target = row(1, new Target(REVOKE_ROLE, 11L, 9L, null));
        assertThat(access.excludedSubjects()).isEmpty();
        assertThat(access.visible(List.of(target, target))).isEmpty();
        assertThat(access.excludedSubjects()).containsExactly(11L);
        verify(management, never()).rolesByIds(any(), any());
        members(null, new RoleMemberPage(List.of(ACTOR), null));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var current = policy.history(ACTOR);
        assertThat(current.excludedSubjects()).isEmpty();
        assertThat(current.visible(List.of(target))).containsExactly(target);
        assertThat(current.excludedSubjects()).isEmpty();
    }

    private void catalog(Map<Long, Optional<PermissionRole>> result) {
        doAnswer(call -> {
            assertThat(policy.authorizeCatalog(REQUEST).allowed()).isTrue();
            return result;
        }).when(management).rolesByIds(GLOBAL, IDS);
    }

    private void members(RoleMemberCursor cursor, RoleMemberPage result) {
        doAnswer(call -> {
            assertThat(policy.authorizeBatch(new PermissionBatchRequest(ACTOR, null, GLOBAL, ROLE_MEMBERS,
                    List.of(SYSTEM), cursor, GrantMembers.BATCH)).allowed()).isTrue();
            return result;
        }).when(management).configuredRoleMembers(GLOBAL, SYSTEM, cursor, GrantMembers.BATCH);
    }

    private static Entry row(int number, Target target) {
        var created = LocalDateTime.of(2026, 12, 19, 10, 0);
        return new Entry("%032x".formatted(number), target, ACTOR, GrantService.Kind.NONE, null, null, null,
                created, created.plusMinutes(5), null, null, null, number,
                new GrantOperationAccess.Snapshot(ACTOR, null, null, null, null));
    }
}
