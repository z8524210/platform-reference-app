package com.platform.reference.iam.authorization;

import java.util.ArrayList;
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
import com.platform.capability.permission.api.dto.PermissionRoleMembershipRequest;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantOperations.CurrentUser;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.assertj.core.api.ThrowableAssert;
import org.junit.jupiter.api.Test;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.capability.permission.api.enums.PermissionBatchAction.ROLE_MEMBERS;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 真实 L3 策略与替换的 Permission 接口。目录批读跨越服务边界，未授权或残缺时不可交付半页。 */
class GrantHistoryAccessTest extends GrantHistoryFixture {
    /** 缺完整读取仍可撤销，登录身份、动作与启用系统角色均按每个请求重算。 */
    @Test
    void recomputesRealActionsWithoutBorrowingDirectoryRights() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES, USER_DIRECTORY_READ));
        assertThat(policy.history(ACTOR).actions()).containsExactly(REVOKE_ROLE);
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES))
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
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES))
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
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(ROLE_DISABLE));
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

    /** 旧成员页边界两侧的保护事实必须保留，但不能把候选以外的成员带回应用。 */
    @Test
    void preservesConfiguredProtectionAcrossMemberPages() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var members = new ArrayList<>(LongStream.rangeClosed(1, 100).boxed().toList());
        members.add(105L);
        members(members);
        var allowed = row(1, new Target(REVOKE_ROLE, 104L, 9L, null));
        var batch = List.of(allowed, row(2, new Target(REVOKE_ROLE, 100L, 9L, null)),
                row(3, new Target(REVOKE_ROLE, 105L, 9L, null)), row(4, new Target(REVOKE_ROLE, ACTOR, 9L, null)),
                row(5, new Target(ASSIGN_ROLE, 104L, 9L, null)));
        assertThat(policy.history(ACTOR).visible(batch)).containsExactly(allowed);
        var ids = List.of(100L, 104L, 105L);
        verify(management).configuredRoleMemberships(GLOBAL, SYSTEM, ids);
        verify(management, never()).configuredRoleMembers(any(), anyLong(), any(), anyInt());
        doAnswer(call -> {
            authorizeMembers(ids);
            return Map.of(100L, true);
        }).when(management).configuredRoleMemberships(GLOBAL, SYSTEM, ids);
        assertThatThrownBy(() -> policy.history(ACTOR).visible(batch)).isInstanceOf(CoreException.class);
    }

    /** 成员核对必须精确匹配同一次服务调用。拒绝后不能复用旧许可或临时退回全列表。 */
    @Test
    void bindsTheRoleDomainAndEveryCandidateToOneCallback() {
        var request = new PermissionRoleMembershipRequest(ACTOR, null, GLOBAL, SYSTEM, IDS);
        assertThat(policy.authorizeMemberships(request).allowed()).isFalse();
        for (var other : List.of(
                new PermissionRoleMembershipRequest(ACTOR + 1, null, GLOBAL, SYSTEM, IDS),
                new PermissionRoleMembershipRequest(ACTOR, 1L, GLOBAL, SYSTEM, IDS),
                new PermissionRoleMembershipRequest(ACTOR, null, PermissionScope.tenant(1), SYSTEM, IDS),
                new PermissionRoleMembershipRequest(ACTOR, null, GLOBAL, SYSTEM + 1, IDS),
                new PermissionRoleMembershipRequest(ACTOR, null, GLOBAL, SYSTEM, List.of(9L, 10L)))) {
            doAnswer(call -> {
                assertThat(policy.authorizeMemberships(other).allowed()).isFalse();
                assertThat(policy.authorizeMemberships(request).allowed()).isFalse();
                return Map.of(9L, false);
            }).when(management).configuredRoleMemberships(GLOBAL, SYSTEM, IDS);
            assertThatThrownBy(() -> configured.protectedMembers(ACTOR, SYSTEM, IDS)).isInstanceOf(CoreException.class);
            assertThat(configured.readingBatch()).isFalse();
        }
        doAnswer(call -> {
            assertThat(policy.authorizeMemberships(request).allowed()).isTrue();
            assertThat(policy.authorizeMemberships(request).allowed()).isFalse();
            return Map.of(9L, true);
        }).when(management).configuredRoleMemberships(GLOBAL, SYSTEM, IDS);
        assertThatThrownBy(() -> configured.protectedMembers(ACTOR, SYSTEM, IDS)).isInstanceOf(CoreException.class);
        doReturn(Map.of(9L, false)).when(management).configuredRoleMemberships(GLOBAL, SYSTEM, IDS);
        assertThatThrownBy(() -> configured.protectedMembers(ACTOR, SYSTEM, IDS)).isInstanceOf(CoreException.class);
        doThrow(UnsupportedOperationException.class).when(management).configuredRoleMemberships(GLOBAL, SYSTEM, IDS);
        assertThatThrownBy(() -> configured.protectedMembers(ACTOR, SYSTEM, IDS)).isInstanceOfSatisfying(
                CoreException.class, failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.AUTHORITY_FAILURE));
        assertThat(configured.readingBatch()).isFalse();
        verify(management, never()).configuredRoleMembers(any(), anyLong(), any(), anyInt());
    }

    /** 大批不得枚举无关账户。超过单批的最后一个仍受保护，重复目标按最后出现时间保留。 */
    @Test
    void rechecksDisplacedProtectionAndSplitsByCandidateCount() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        int size = PermissionRoleMembershipRequest.MAX_SUBJECTS;
        var ids = LongStream.rangeClosed(10, 10 + size).boxed().toList();
        members(ids);
        var rows = new ArrayList<Entry>();
        ids.forEach(id -> rows.add(row(id.intValue(), new Target(REVOKE_ROLE, id, 9L, null))));
        rows.add(row(1, rows.get(0).target()));
        var current = policy.history(ACTOR);
        assertThat(current.visible(rows)).isEmpty();
        verify(management).configuredRoleMemberships(GLOBAL, SYSTEM, ids.subList(0, size));
        verify(management).configuredRoleMemberships(GLOBAL, SYSTEM, ids.subList(size, size + 1));
        assertThat(current.excludedSubjects()).hasSize(GrantMembers.BATCH).contains(10L).doesNotContain(11L);
        assertThat(current.visible(List.of(rows.get(1)))).isEmpty();
        verify(management).configuredRoleMemberships(GLOBAL, SYSTEM, List.of(11L));
        verifyNoMoreInteractions(management);
    }

    /** 续查位置与本批目标一起授权一次。即使后续可见，旧位置当前不可见也必须放弃整页。 */
    @Test
    void validatesAnchorWithFirstBatchAndDoesNotIncludeIt() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(ROLE_DISABLE));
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
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        members(List.of(ACTOR, 11L, 12L));
        var access = policy.history(ACTOR);
        var target = row(1, new Target(REVOKE_ROLE, 11L, 9L, null));
        assertThat(access.excludedSubjects()).isEmpty();
        assertThat(access.visible(List.of(target, target))).isEmpty();
        assertThat(access.excludedSubjects()).containsExactly(11L);
        verify(management, never()).rolesByIds(any(), any());
        members(List.of(ACTOR));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var current = policy.history(ACTOR);
        assertThat(current.excludedSubjects()).isEmpty();
        assertThat(current.visible(List.of(target))).containsExactly(target);
        assertThat(current.excludedSubjects()).isEmpty();
    }

    /** 八方向同页。保护行使首批恰好凑满 20 项，跨批探测到下一项后只查一次入页人员。 */
    @Test
    void enrichesOnlyFinalVisibleSubjectsWithoutReplacingRegistrationLabels() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES))
                .thenReturn(Set.of(USER_ROLES, USER_READ, ROLE_PERMISSIONS, ROLE_DISABLE, ROLE_ENABLE, STATUS_MANAGE));
        members(List.of(ACTOR, 10L));
        catalog(Map.of(9L, Optional.of(ROLE)));
        when(management.permissionsByIds(List.of(11L))).thenAnswer(call -> {
            assertThat(policy.authorizeCatalog(new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_PERMISSION,
                    List.of(11L))).allowed()).isTrue();
            return Map.of(11L, Optional.of(new PermissionDefinition(11, PRODUCT_CREATE, "现权限名", null, true)));
        });
        long large = 9007199254740993L;
        var anchor = row(23, new Target(REVOKE_ROLE, 99L, 9L, null));
        var batch = new ArrayList<>(List.of(
                row(22, new Target(REVOKE_ROLE, 10L, 9L, null)),
                row(21, new Target(ASSIGN_ROLE, large, 9L, null)),
                row(20, new Target(REVOKE_ROLE, large, 9L, null)),
                row(19, new Target(BIND_PERMISSION, null, 9L, 11L)),
                row(18, new Target(UNBIND_PERMISSION, null, 9L, 11L)),
                row(17, new Target(ENABLE_ROLE, null, 9L, null)),
                row(16, new Target(DISABLE_ROLE, null, 9L, null)),
                row(15, new Target(ENABLE_PERMISSION, null, null, 11L)),
                row(14, new Target(DISABLE_PERMISSION, null, null, 11L)),
                row(13, new Target(REVOKE_ROLE, 12L, 9L, null))));
        for (int i = 12; i >= 2; i--) {
            batch.add(row(i, new Target(REVOKE_ROLE, 11L, 9L, null)));
        }
        var probe = row(1, new Target(REVOKE_ROLE, 98L, 9L, null));
        var ids = List.of(11L, 12L, large);
        var summaries = new LinkedHashMap<Long, Optional<UserSummary>>();
        summaries.put(11L, Optional.of(new UserSummary(11L, "staff_11", "同名", AccountStatus.DISABLED)));
        summaries.put(12L, Optional.empty());
        summaries.put(large, Optional.of(new UserSummary(large, "staff_13", "同名", AccountStatus.NORMAL)));
        when(users.userSummaries(ids)).thenReturn(summaries);

        var page = operations(List.of(List.of(anchor), batch, List.of(probe))).history("C" + anchor.id(), true);
        assertThat(page.hasNext()).isTrue();
        assertThat(page.items()).extracting(item -> item.receipt().operationId())
                .containsExactlyElementsOf(batch.subList(1, 21).stream().map(Entry::id).toList());
        for (var item : page.items()) {
            var target = item.receipt().target();
            assertThat(item.roleName()).isEqualTo(target.roleId() == null ? null : "登记角色");
            assertThat(item.roleCode()).isEqualTo(target.roleId() == null ? null : "normal");
            assertThat(item.permissionName()).isEqualTo(target.permissionId() == null ? null : "登记权限");
            assertThat(item.permissionCode()).isEqualTo(target.permissionId() == null ? null : PRODUCT_CREATE);
        }
        assertThat(page.currentUsers()).containsExactly(new CurrentUser("11", "staff_11", "同名"),
                new CurrentUser(Long.toString(large), "staff_13", "同名"));
        verify(users).userSummaries(ids);
        verifyNoMoreInteractions(users);
    }

    /** 无头、无目录权和非人员页不请求人员。单独的目录资格可以辨认撤销对象，不能解锁授予。 */
    @Test
    void keepsDirectoryDisclosureSeparateFromRecordVisibility() {
        members(List.of(ACTOR));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var revoked = row(2, new Target(REVOKE_ROLE, 11L, 9L, null));
        var assigned = row(1, new Target(ASSIGN_ROLE, 12L, 9L, null));
        var batch = List.of(List.of(revoked, assigned));
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES, USER_READ));
        var legacy = operations(batch).history(null, false);
        assertThat(legacy.items()).hasSize(2);
        assertThat(legacy.currentUsers()).isNull();

        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        var withoutDirectory = operations(batch).history(null, true);
        assertThat(withoutDirectory.items()).containsExactly(legacy.items().get(0));
        assertThat(withoutDirectory.currentUsers()).isEmpty();
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_READ, ROLE_DISABLE));
        var roles = operations(List.of(List.of(row(1, new Target(DISABLE_ROLE, null, 9L, null)))));
        assertThat(roles.history(null, true).currentUsers()).isEmpty();
        verifyNoInteractions(users);

        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES, USER_DIRECTORY_READ));
        var summary = new UserSummary(11L, "staff_11", "经办对象", AccountStatus.NORMAL);
        when(users.userSummaries(List.of(11L))).thenReturn(Map.of(11L, Optional.of(summary)));
        var directoryOnly = operations(batch).history(null, true);
        assertThat(directoryOnly.items()).isEqualTo(withoutDirectory.items());
        assertThat(directoryOnly.currentUsers()).containsExactly(new CurrentUser("11", "staff_11", "经办对象"));
        verify(users).userSummaries(List.of(11L));
        verifyNoMoreInteractions(users);
    }

    /** User 拒绝或取回时目录失权保留可见的解除记录，后置复核故障则整页失败。 */
    @Test
    void dropsNamesOnDirectoryDenialButPropagatesAuthorizationFailures() {
        members(List.of(ACTOR));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var rights = Set.of(USER_ROLES, USER_DIRECTORY_READ);
        var revoked = row(1, new Target(REVOKE_ROLE, 11L, 9L, null));
        var pages = List.of(List.of(revoked));
        var failure = new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(rights).thenReturn(Set.of(USER_ROLES))
                .thenReturn(rights).thenReturn(Set.of(USER_ROLES)).thenReturn(rights).thenThrow(failure);
        var summary = new UserSummary(11L, "staff_11", "当前昵称", AccountStatus.NORMAL);
        when(users.userSummaries(List.of(11L))).thenThrow(new CoreException(UserErrorCode.ACCESS_DENIED))
                .thenReturn(Map.of(11L, Optional.of(summary)));

        var denied = operations(pages).history(null, true);
        assertThat(denied.items()).singleElement().satisfies(item -> assertThat(item.receipt().target().subjectId())
                .isEqualTo("11"));
        assertThat(denied.currentUsers()).isEmpty();
        assertThat(operations(pages).history(null, true)).isEqualTo(denied);
        assertThatThrownBy(() -> operations(pages).history(null, true)).isSameAs(failure);
        verify(users, times(3)).userSummaries(List.of(11L));
        verifyNoMoreInteractions(users);
    }

    /** 摘要查询后失去本页任一动作时整页拒绝，不能只移除员工姓名或部分行。 */
    @Test
    void rejectsPageWhenAnyIncludedActionLosesAuthorizationDuringEnrichment() {
        members(List.of(ACTOR));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var assignment = row(2, new Target(ASSIGN_ROLE, 11L, 9L, null));
        var role = row(1, new Target(DISABLE_ROLE, null, 9L, null));
        var batch = List.of(List.of(assignment, role));
        var all = Set.of(USER_ROLES, USER_READ, ROLE_DISABLE);
        when(users.userSummaries(List.of(11L))).thenReturn(Map.of(11L, Optional.empty()));
        for (var remaining : List.of(Set.<String>of(), Set.of(USER_ROLES, USER_DIRECTORY_READ, ROLE_DISABLE),
                Set.of(USER_READ, ROLE_DISABLE), Set.of(USER_READ, USER_ROLES))) {
            when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(all).thenReturn(remaining);
            assertThatThrownBy(() -> operations(batch).history(null, true))
                    .isInstanceOfSatisfying(CoreException.class, error ->
                            assertThat(error.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
        }
        verify(eligibility, times(8)).matchedPermissions(GLOBAL, HISTORY_CODES);
        verify(users, times(4)).userSummaries(List.of(11L));
        verifyNoMoreInteractions(users);
    }

    /** 同码拒绝不依赖内部异常链。两端授权不一致、补查失败均不可误报摘要缺失。 */
    @Test
    void rechecksDirectoryDenialsAndRejectsConflictingDecisions() {
        var directory = new GrantHistoryDirectory(users, policy);
        var denied = new CoreException(UserErrorCode.ACCESS_DENIED);
        var wrapped = new CoreException(UserErrorCode.ACCESS_DENIED, new IllegalStateException("PRIVATE_MARKER"));
        var unavailable = new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        when(users.userSummaries(IDS)).thenThrow(denied).thenThrow(wrapped).thenThrow(denied);
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_READ, USER_ROLES))
                .thenReturn(Set.of(USER_ROLES)).thenThrow(unavailable);
        assertThatThrownBy(() -> directory.read(ACTOR, IDS, Set.of(REVOKE_ROLE)))
                .isInstanceOfSatisfying(CoreException.class, error -> {
                    assertThat(error.errorCode()).isEqualTo(PermissionErrorCode.AUTHORITY_FAILURE);
                    assertThat(error.getCause()).isSameAs(denied);
                    assertThat(error.publicMessage()).isEqualTo(PermissionErrorCode.AUTHORITY_FAILURE.message());
                });
        assertThat(directory.read(ACTOR, IDS, Set.of(REVOKE_ROLE))).isEmpty();
        assertThatThrownBy(() -> directory.read(ACTOR, IDS, Set.of(REVOKE_ROLE))).isSameAs(unavailable);
        verify(eligibility, times(3)).matchedPermissions(GLOBAL, HISTORY_CODES);
        verify(users, times(3)).userSummaries(IDS);
        verifyNoMoreInteractions(users);
    }

    /** 目录替换实现不能用漏键、错人、错位、脏值、存储故障或未支持伪造明确缺失。 */
    @Test
    void rejectsMalformedOrUnsupportedSummariesWithoutReadingIndividualAccounts() {
        var directory = new GrantHistoryDirectory(users, policy);
        var read = (ThrowableAssert.ThrowingCallable) () -> directory.read(ACTOR, IDS, Set.of(REVOKE_ROLE));
        var storage = new CoreException(UserErrorCode.STORAGE_FAILURE);
        when(users.userSummaries(IDS)).thenThrow(storage).thenThrow(UnsupportedOperationException.class)
                .thenReturn(null).thenReturn(Map.of()).thenReturn(Map.of(10L, Optional.empty()));
        assertThatThrownBy(read).isSameAs(storage);
        assertThatThrownBy(read).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isEqualTo(CoreErrorCode.INTERNAL_ERROR));
        for (int i = 0; i < 3; i++) {
            assertThatThrownBy(read).isInstanceOfSatisfying(CoreException.class,
                    failure -> assertThat(failure.errorCode()).isEqualTo(UserErrorCode.STORAGE_FAILURE));
        }
        for (var user : List.of(new UserSummary(10L, "other", "错人", AccountStatus.NORMAL),
                new UserSummary(9L, "name", "无状态", null),
                new UserSummary(9L, "UPPER", "大写", AccountStatus.NORMAL),
                new UserSummary(9L, "name", "　", AccountStatus.NORMAL),
                new UserSummary(9L, "name", "过".repeat(65), AccountStatus.NORMAL),
                new UserSummary(9L, "name", "控制\n字符", AccountStatus.NORMAL),
                new UserSummary(9L, "name", "\uD800", AccountStatus.NORMAL))) {
            when(users.userSummaries(IDS)).thenReturn(Map.of(9L, Optional.of(user)));
            assertThatThrownBy(read).isInstanceOfSatisfying(CoreException.class,
                    failure -> assertThat(failure.errorCode()).isEqualTo(UserErrorCode.STORAGE_FAILURE));
        }
        var reversed = new LinkedHashMap<Long, Optional<UserSummary>>();
        reversed.put(11L, Optional.empty());
        reversed.put(9L, Optional.empty());
        when(users.userSummaries(List.of(9L, 11L))).thenReturn(reversed);
        assertThatThrownBy(() -> directory.read(ACTOR, List.of(9L, 11L), Set.of(REVOKE_ROLE)))
                .isInstanceOfSatisfying(CoreException.class,
                        failure -> assertThat(failure.errorCode()).isEqualTo(UserErrorCode.STORAGE_FAILURE));
        verify(users, atLeastOnce()).userSummaries(anyList());
        verifyNoMoreInteractions(users);
    }
}
