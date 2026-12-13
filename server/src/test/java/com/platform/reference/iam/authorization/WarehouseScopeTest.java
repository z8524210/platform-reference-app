package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.LongStream;
import java.util.stream.Stream;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.audit.api.command.AuditEventCommand;
import com.platform.capability.audit.api.dto.AuditAuthorizationRequest;
import com.platform.capability.audit.api.dto.AuditScope;
import com.platform.capability.audit.api.enums.AuditAction;
import com.platform.capability.permission.api.dto.PermissionRole;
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
        var after = LongStream.range(0, 100).map(i -> Long.MAX_VALUE - 99 + i).boxed().toList();
        var codes = Stream.of(QUERIES, BUSINESS_WRITES, CORE).flatMap(group -> group.stream()).sorted().toList();
        return new Change(71, 83, new View(Mode.SPECIFIED, before, Long.MAX_VALUE - 1, List.of()),
                Mode.SPECIFIED, after, new Preview(true, true, codes, "a".repeat(64)));
    }

    /** 每个字段、详情总量和序列化后的 UTF-8 长度均不得超出 Audit 的限制。 */
    @Test
    void fitsCompleteChangesWithoutTruncation() throws Exception {
        var details = WarehouseAuditAuthorizationExtServiceImpl.details(maximumChange());
        assertThat(details).hasSize(15);
        assertThat(details.values()).allMatch(value -> value.length() <= 512);
        assertThat(new ObjectMapper().writeValueAsBytes(details).length).isLessThanOrEqualTo(8192);
        assertThat(details.get("beforeIds4")).hasSize(499);
        assertThat(details.get("afterIds4")).endsWith(Long.toString(Long.MAX_VALUE));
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
                null, null, null);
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
