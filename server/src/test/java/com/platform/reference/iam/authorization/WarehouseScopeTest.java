package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.LongStream;
import java.util.stream.Stream;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.audit.api.command.AuditEventCommand;
import com.platform.capability.audit.api.dto.AuditAuthorizationRequest;
import com.platform.capability.audit.api.dto.AuditScope;
import com.platform.capability.audit.api.enums.AuditAction;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static com.platform.reference.iam.authorization.WarehouseScopeService.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 范围输入和审计授权边界。真实事务回滚另由 MySQL 验证。 */
class WarehouseScopeTest {
    /** 相同事实下，个人授权突出新增资格，共享变更即使只涉及一人也要显示人数。 */
    @Test
    void distinguishesPersonalAssignmentFromSharedChanges() {
        var codes = Set.of(WAREHOUSE_READ, WAREHOUSE_CREATE);
        var impact = new WarehouseGrantImpact(codes);
        impact.include(new WarehouseScopeStore.Revision(Mode.ALL, Mode.NONE, 1), Set.of(WAREHOUSE_READ), codes);
        assertThat(impact.describe(PermissionAction.ASSIGN_ROLE))
                .startsWith("将获得新增仓库资格。实际新增时仍须选择有效组织。")
                .contains("仍有仓库查询权限", "全部仓库（含未来新增）").doesNotContain("1 人");
        assertThat(impact.describe(PermissionAction.BIND_PERMISSION)).contains("新增满足 1 人", "查看动作：仍有效 1 人");
    }

    /** 解除最后的权限来源会撤销查询入口和新增资格，修改与启停须分别说明。 */
    @Test
    void explainsLossOfLastRoleWithoutCountingEmployees() {
        var codes = Set.of(WAREHOUSE_READ, WAREHOUSE_CREATE, WAREHOUSE_UPDATE, WAREHOUSE_STATUS);
        var impact = new WarehouseGrantImpact(codes);
        impact.include(new WarehouseScopeStore.Revision(Mode.ALL, Mode.SPECIFIED, 1), codes, Set.of());
        assertThat(impact.describe(PermissionAction.REVOKE_ROLE)).startsWith("将失去新增仓库资格。")
                .contains("将失去仓库查询权限，无法再进入仓库管理", "将失去修改仓库资料的权限", "将失去启用或停用仓库的权限")
                .doesNotContain("1 人", "其他角色", "有效组织");
    }

    /** 重复授权的角色解除后仍有权限，仓库范围限制不因撤销角色而消失。 */
    @Test
    void keepsPersonalPermissionsSeparateFromWarehouseRanges() {
        var codes = Set.of(WAREHOUSE_READ, WAREHOUSE_UPDATE);
        var impact = new WarehouseGrantImpact(codes);
        impact.include(new WarehouseScopeStore.Revision(Mode.SPECIFIED, Mode.NONE, 2), codes, codes);
        assertThat(impact.describe(PermissionAction.REVOKE_ROLE))
                .contains("其他角色仍提供仓库查询权限，仅限指定仓库", "其他角色仍提供修改仓库资料的权限，但没有可维护的仓库",
                        "仍不具备新增仓库资格").doesNotContain("1 人", "失去", "有效组织");
    }

    /** 角色提供的是动作。同一账户失去建档资格后，仍可保留指定仓库编辑动作。 */
    @Test
    void explainsIndependentEffectsAcrossActiveRoles() {
        var all = new WarehouseScopeStore.Revision(Mode.ALL, Mode.SPECIFIED, 3);
        var both = Set.of(WAREHOUSE_CREATE, WAREHOUSE_READ, WAREHOUSE_UPDATE);
        var impact = new WarehouseGrantImpact(both);
        impact.include(all, both, Set.of(WAREHOUSE_READ, WAREHOUSE_UPDATE));
        assertThat(impact.describe()).contains("不再满足 1 人", "编辑动作：仍有效 1 人", "覆盖指定仓库 1 人",
                "覆盖全部仓库（含未来新增） 1 人");
    }

    /** 没有维护范围与没有动作是两件不同的事，授权不能混为一谈。 */
    @Test
    void separatesRemainingActionsFromScope() {
        var actions = Set.of(WAREHOUSE_UPDATE);
        var impact = new WarehouseGrantImpact(actions);
        impact.include(new WarehouseScopeStore.Revision(Mode.SPECIFIED, Mode.NONE, 4), actions, actions);
        impact.include(new WarehouseScopeStore.Revision(Mode.ALL, Mode.ALL, 5), Set.of(), actions);
        assertThat(impact.describe()).contains("新增 1 人", "仍有效 1 人", "没有相应仓库范围 1 人",
                "覆盖全部仓库（含未来新增） 1 人").doesNotContain("集中建档");
    }

    /** 不接受隐式模式、空指定集、重复或不规范的标识。 */
    @Test
    void acceptsOnlyExplicitCanonicalScopes() throws Exception {
        var json = new ObjectMapper();
        assertThat(json.readValue("\"ALL\"", Mode.class)).isEqualTo(Mode.ALL);
        assertThatThrownBy(() -> json.readValue("2", Mode.class)).isInstanceOf(java.io.IOException.class);
        assertThat(normalize(Mode.SPECIFIED, List.of("10", "2"))).containsExactly(2L, 10L);
        assertThatThrownBy(() -> normalize(Mode.NONE, null)).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> normalize(Mode.ALL, List.of("1"))).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> normalize(Mode.SPECIFIED, List.of())).isInstanceOf(CoreException.class);
        for (String invalid : List.of("1", "01", "-1", "0", "9223372036854775808")) {
            assertThatThrownBy(() -> normalize(Mode.SPECIFIED, List.of("1", invalid))).isInstanceOf(CoreException.class);
        }
    }

    /** 两组互不重叠的最长正 BIGINT 和所有敏感编码用于核对公开的长度契约。 */
    private static Change maximumChange() {
        var before = LongStream.range(0, 100).mapToObj(i -> Long.toString(Long.MAX_VALUE - 199 + i)).toList();
        var after = LongStream.range(0, 100).mapToObj(i -> Long.toString(Long.MAX_VALUE - 99 + i)).toList();
        var codes = Stream.of(QUERIES, BUSINESS_WRITES, CORE).flatMap(group -> group.stream()).sorted().toList();
        var original = new Range(Mode.SPECIFIED, before);
        var target = new Range(Mode.SPECIFIED, after);
        return new Change(71, 83, new View(original, original, Long.MAX_VALUE - 1, List.of()),
                Ranges.checked(target, target), new Preview(true, true, codes, "a".repeat(64), false, false));
    }

    /** 维护上限是实际集合，不能以数量或当前目录全选代替。 */
    @Test
    void comparesBothDimensionsIncludingFutureWarehouses() {
        var none = new Range(Mode.NONE, List.of());
        var both = new Range(Mode.SPECIFIED, List.of("10", "2"));
        var east = new Range(Mode.SPECIFIED, List.of("2"));
        var west = new Range(Mode.SPECIFIED, List.of("10"));
        var all = new Range(Mode.ALL, List.of());
        assertThat(Ranges.checked(none, none).physicalIds()).isEmpty();
        assertThat(Ranges.checked(both, none).physicalIds()).containsExactly("2", "10");
        assertThat(Ranges.checked(both, east).physicalIds()).containsExactly("2", "10");
        assertThat(Ranges.checked(all, none).physicalIds()).isEmpty();
        assertThat(Ranges.checked(all, east).physicalIds()).containsExactly("2");
        assertThat(Ranges.checked(all, all).physicalIds()).isEmpty();
        assertThatThrownBy(() -> Ranges.checked(none, all)).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> Ranges.checked(none, west)).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> Ranges.checked(both, all)).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> Ranges.checked(west, east)).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> Ranges.checked(both, null)).isInstanceOf(CoreException.class);
        assertThat(west.expands(east)).isTrue();
        assertThat(all.expands(both)).isTrue();
        assertThat(both.expands(all)).isFalse();
        assertThat(east.expands(both)).isFalse();
    }

    /** 版本不经过 JS number 转换；同仓的维护标记只保存一次。 */
    @Test
    void preservesLargeVersionAndMixedFlags() throws Exception {
        var read = new Range(Mode.SPECIFIED, List.of("2", "10"));
        var write = new Range(Mode.SPECIFIED, List.of("10"));
        var before = new View(read, write, Long.MAX_VALUE - 1, List.of());
        var json = new ObjectMapper();
        assertThat(json.readTree(json.writeValueAsString(before)).get("version").isTextual()).isTrue();
        var all = new Range(Mode.ALL, List.of());
        var change = new Change(71, 83, before, Ranges.checked(all, write), maximumChange().preview());
        assertThat(WarehouseAuditAuthorizationExtServiceImpl.details(change)).containsEntry("beforeItems1", "Q2,W10")
                .containsEntry("afterItems1", "W10").containsEntry("afterReadMode", "ALL")
                .containsEntry("afterVersion", Long.toString(Long.MAX_VALUE));
    }

    /** 每个字段、详情总量和序列化后的 UTF-8 长度均不得超出 Audit 的限制。 */
    @Test
    void fitsCompleteChangesWithoutTruncation() throws Exception {
        var details = WarehouseAuditAuthorizationExtServiceImpl.details(maximumChange());
        assertThat(details).hasSize(20);
        assertThat(details.values()).allMatch(value -> value.length() <= 512);
        assertThat(new ObjectMapper().writeValueAsBytes(details).length).isLessThanOrEqualTo(8192);
        assertThat(details.get("beforeItems4")).hasSize(503);
        assertThat(details.get("afterItems5")).endsWith(Long.toString(Long.MAX_VALUE));
    }

    /** 只允许当前调用栈内的同一授权事实，异常退出也必须清理许可证。 */
    @Test
    void confinesApprovalToThisActorTargetAndSynchronousAppend() {
        var operator = mock(OperatorContext.class);
        when(operator.requireUserId()).thenReturn(71L);
        when(operator.getOperatorType()).thenReturn("JWT");
        when(operator.getTenantId()).thenReturn(null);
        var eligibility = mock(PermissionEligibilityService.class);
        when(eligibility.hasPermission(GLOBAL, WAREHOUSE_SCOPE_MANAGE)).thenReturn(true);
        when(eligibility.effectiveRoles(GLOBAL, 71)).thenReturn(
                List.of(new PermissionRole(34, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, true)));
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        var authorization = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                null, null, null, null);
        var policy = new WarehouseAuditAuthorizationExtServiceImpl(operator, authorization);
        var seen = new AtomicReference<AuditAuthorizationRequest>();
        assertThatThrownBy(() -> policy.append(command -> 1, maximumChange())).isInstanceOf(CoreException.class);
        TransactionSynchronizationManager.setActualTransactionActive(true);
        try {
            assertThatThrownBy(() -> policy.append(command -> {
                var valid = request(71, AuditScope.GLOBAL, AuditAction.APPEND, command);
                seen.set(valid);
                assertThat(policy.authorize(valid)).isTrue();
                assertThat(policy.authorize(request(72, AuditScope.GLOBAL, AuditAction.APPEND, command))).isFalse();
                assertThat(policy.authorize(request(71, AuditScope.tenant(1), AuditAction.APPEND, command))).isFalse();
                assertThat(policy.authorize(request(71, AuditScope.GLOBAL, AuditAction.LIST, null))).isFalse();
                assertThat(policy.authorize(request(71, AuditScope.GLOBAL, AuditAction.READ, null))).isFalse();
                var other = new AuditEventCommand(command.scope(), command.moduleCode(), command.actionCode(),
                        command.resourceType(), "84", command.result(), command.summary(), command.details(), null);
                assertThat(policy.authorize(request(71, AuditScope.GLOBAL, AuditAction.APPEND, other))).isFalse();
                when(operator.getOperatorType()).thenReturn("SYSTEM");
                assertThat(policy.authorize(valid)).isFalse();
                when(operator.getOperatorType()).thenReturn("JWT");
                when(eligibility.hasPermission(GLOBAL, WAREHOUSE_SCOPE_MANAGE)).thenReturn(false);
                assertThat(policy.authorize(valid)).isFalse();
                when(eligibility.hasPermission(GLOBAL, WAREHOUSE_SCOPE_MANAGE)).thenReturn(true);
                throw new IllegalStateException("写入中断");
            }, maximumChange())).isInstanceOf(IllegalStateException.class);
            assertThat(seen.get()).isNotNull();
            assertThat(policy.authorize(seen.get())).isFalse();
        } finally {
            TransactionSynchronizationManager.setActualTransactionActive(false);
        }
    }

    /** 使用与实际 SPI 回调相同的类型，不附带额外事件或查询。 */
    private static AuditAuthorizationRequest request(long actor, AuditScope scope, AuditAction action,
                                                     AuditEventCommand command) {
        return new AuditAuthorizationRequest(actor, "JWT", scope, action, command, null, null, null);
    }
}
