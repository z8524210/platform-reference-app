package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.stream.LongStream;

import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.dto.RoleMemberCursor;
import com.platform.capability.permission.api.dto.RoleMemberPage;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.ENABLE_ROLE;
import static com.platform.capability.permission.api.enums.PermissionBatchAction.ROLE_MEMBERS;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 只测装配与成员流协议。真实数据库的全量成员由独立样本核对，不能由同一服务自证。 */
class GrantMembersTest {
    private static final GrantService.Target TARGET = new GrantService.Target(ENABLE_ROLE, null, 8L, null);
    private final PermissionManagementService management = mock(PermissionManagementService.class);
    private final OperatorContext operator = mock(OperatorContext.class);
    private ConfiguredPermissions configured;
    private ManagementAuthorization policy;

    @BeforeEach
    void prepare() {
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("management", management);
        when(operator.getUserId()).thenReturn(12L);
        when(operator.requireUserId()).thenReturn(12L);
        when(operator.getTenantId()).thenReturn(null);
        configured = new ConfiguredPermissions(operator, beans.getBeanProvider(PermissionManagementService.class));
        policy = new ManagementAuthorization(operator, null, configured, null, null, null);
    }

    /** 回调必须唯一且精确，异常后在同一线程重新取新范围，其他线程无权使用。 */
    @Test
    void isolatesCurrentCallAcrossFailuresAndThreads() {
        var request = new PermissionBatchRequest(12L, null, GLOBAL, ROLE_MEMBERS, List.of(8L), null, 2);
        var empty = new RoleMemberPage(List.of(), null);
        assertThat(policy.authorizeBatch(request).allowed()).isFalse();
        for (var wrong : List.of(
                new PermissionBatchRequest(13L, null, GLOBAL, ROLE_MEMBERS, List.of(8L), null, 2),
                new PermissionBatchRequest(12L, 1L, PermissionScope.tenant(1), ROLE_MEMBERS, List.of(8L), null, 2),
                new PermissionBatchRequest(12L, null, GLOBAL, ROLE_MEMBERS, List.of(9L), null, 2),
                new PermissionBatchRequest(12L, null, GLOBAL, ROLE_MEMBERS, List.of(8L), null, 1),
                new PermissionBatchRequest(12L, null, GLOBAL, ROLE_MEMBERS, List.of(8L),
                        new RoleMemberCursor(GLOBAL, 8L, 7L), 2))) {
            doAnswer(call -> {
                assertThat(policy.authorizeBatch(wrong).allowed()).isFalse();
                return empty;
            }).when(management).configuredRoleMembers(GLOBAL, 8L, null, 2);
            assertThatThrownBy(() -> configured.members(TARGET, 8L, null, 2)).isInstanceOf(CoreException.class);
            assertThat(configured.readingBatch()).isFalse();
        }
        doReturn(empty).when(management).configuredRoleMembers(GLOBAL, 8L, null, 2);
        assertThatThrownBy(() -> configured.members(TARGET, 8L, null, 2)).isInstanceOf(CoreException.class);
        doAnswer(call -> {
            assertThat(policy.authorizeBatch(request).allowed()).isTrue();
            assertThat(policy.authorizeBatch(request).allowed()).isFalse();
            return empty;
        }).when(management).configuredRoleMembers(GLOBAL, 8L, null, 2);
        assertThatThrownBy(() -> configured.members(TARGET, 8L, null, 2)).isInstanceOf(CoreException.class);
        doAnswer(call -> {
            assertThatThrownBy(() -> configured.rolesOf(8L)).isInstanceOf(CoreException.class);
            assertThatThrownBy(() -> configured.members(TARGET, 8L, null, 2)).isInstanceOf(CoreException.class);
            assertThat(CompletableFuture.supplyAsync(() -> policy.authorizeBatch(request).allowed()).join()).isFalse();
            var result = policy.authorizeBatch(request);
            assertThat(result.allowed()).isTrue();
            assertThat(result.crossScopeAllowed()).isFalse();
            return empty;
        }).when(management).configuredRoleMembers(GLOBAL, 8L, null, 2);
        assertThat(configured.members(TARGET, 8L, null, 2)).isEqualTo(empty);
        assertThat(policy.authorizeBatch(request).allowed()).isFalse();
    }

    /** 逐个角色核对有序页。合法游标仍不能证明来源没有漏人，因此独立比较种子及写锁内摘要。 */
    @Test
    void comparesEverySubjectAndRejectsChangedMembership() {
        var expected = LongStream.rangeClosed(1, 201).boxed().toList();
        for (int length : List.of(0, 1, 99, 100, 101, 200, 201)) {
            var seed = expected.subList(0, length);
            var actual = collect(seed);
            assertThat(actual).containsExactlyElementsOf(seed);
            assertThat(GrantFingerprint.members(8, actual)).isEqualTo(GrantFingerprint.members(8, seed));
        }
        var hole = new ArrayList<>(expected);
        hole.remove(99);
        var swap = new ArrayList<>(hole);
        swap.add(202L);
        for (var changed : List.of(hole, swap, expected.subList(0, 100))) {
            var actual = collect(changed);
            assertThat(actual).isNotEqualTo(expected);
            assertThat(GrantFingerprint.members(8, actual)).isNotEqualTo(GrantFingerprint.members(8, expected));
        }
    }

    /** 模拟独立实现按给定的配置供页，不读取参考种子。 */
    private List<Long> collect(List<Long> returned) {
        doAnswer(call -> {
            RoleMemberCursor after = call.getArgument(2);
            approve(after, 100);
            var items = returned.stream().filter(id -> after == null || id > after.afterSubjectId()).limit(101).toList();
            return items.size() <= 100 ? new RoleMemberPage(items, null)
                    : new RoleMemberPage(items.subList(0, 100), new RoleMemberCursor(GLOBAL, 8L, items.get(99)));
        }).when(management).configuredRoleMembers(eq(GLOBAL), eq(8L), any(), eq(100));
        var result = new ArrayList<Long>();
        new GrantMembers(configured, TARGET, 100).scan(Set.of(8L), batch -> {
            assertThat(batch.size()).isBetween(1, 100);
            batch.forEach((id, roles) -> {
                assertThat(roles).containsExactly(8L);
                result.add(id);
            });
        });
        return result;
    }

    /** 只允许同角色同域的页尾继续，不接受空续页、重叠、错域与重复。 */
    @Test
    void refusesBrokenPages() {
        var first = List.of(1L, 2L);
        for (var page : List.of(new RoleMemberPage(List.of(), new RoleMemberCursor(GLOBAL, 8L, 1)),
                new RoleMemberPage(List.of(1L, 1L), null), new RoleMemberPage(List.of(2L, 1L), null),
                new RoleMemberPage(first, new RoleMemberCursor(GLOBAL, 7L, 2)),
                new RoleMemberPage(first, new RoleMemberCursor(PermissionScope.tenant(2), 8L, 2)),
                new RoleMemberPage(first, new RoleMemberCursor(GLOBAL, 8L, 1)),
                new RoleMemberPage(first, new RoleMemberCursor(GLOBAL, 8L, 2)))) {
            doAnswer(call -> {
                approve(call.getArgument(2), 2);
                return page;
            }).when(management).configuredRoleMembers(eq(GLOBAL), eq(8L), any(), eq(2));
            assertThatThrownBy(() -> new GrantMembers(configured, TARGET, 2).scan(List.of(8L),
                    batch -> fail("异常页不能交付"))).isInstanceOf(CoreException.class);
        }
    }

    /** 同一百人被 101 角色同时引用。P1 至少需要 10100 行，不能先积压归属再交付残缺批次。 */
    @Test
    void rejectsGuaranteedOverBudgetBeforeRequestingHoldings() {
        var target = new GrantService.Target(
                com.platform.capability.permission.api.enums.PermissionAction.ENABLE_PERMISSION, null, null, 4L);
        doAnswer(call -> {
            long role = call.getArgument(1);
            RoleMemberCursor after = call.getArgument(2);
            int limit = call.getArgument(3);
            assertThat(policy.authorizeBatch(new PermissionBatchRequest(12, null, GLOBAL, ROLE_MEMBERS,
                    List.of(role), after, limit)).allowed()).isTrue();
            long from = after == null ? 1 : after.afterSubjectId() + 1;
            long last = Math.min(100, from + limit - 1);
            return new RoleMemberPage(LongStream.rangeClosed(from, last).boxed().toList(),
                    last < 100 ? new RoleMemberCursor(GLOBAL, role, last) : null);
        }).when(management).configuredRoleMembers(eq(GLOBAL), anyLong(), any(), anyInt());
        var ids = LongStream.rangeClosed(1, 101).boxed().toList();
        assertThatThrownBy(() -> new GrantMembers(configured, target, 100).scan(ids,
                batch -> fail("不能交付超限批次"))).isInstanceOfSatisfying(CoreException.class, failure -> {
            assertThat(failure.errorCode()).isEqualTo(
                    com.platform.capability.permission.api.error.PermissionErrorCode.STORAGE_FAILURE);
            assertThat(failure.getCause()).hasMessageContaining("10000");
        });
        assertThat(configured.readingBatch()).isFalse();
    }

    /** 本组只准读取原角色及当次精确游标。 */
    private void approve(RoleMemberCursor after, int limit) {
        assertThat(policy.authorizeBatch(new PermissionBatchRequest(12, null, GLOBAL, ROLE_MEMBERS,
                List.of(8L), after, limit)).allowed()).isTrue();
    }
}

