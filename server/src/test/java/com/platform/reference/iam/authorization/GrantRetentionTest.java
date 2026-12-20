package com.platform.reference.iam.authorization;

import java.sql.Connection;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import javax.sql.DataSource;

import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.context.OperatorContext;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.ENABLE_ROLE;
import static com.platform.reference.iam.authorization.GrantService.Kind.NONE;
import static com.platform.reference.iam.authorization.ManagementPermissions.ROLE_ENABLE;
import static com.platform.reference.iam.authorization.ManagementPermissions.SYSTEM_ADMIN;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

/** 以只读结果集模拟老配对归档，不执行维护清理。 */
class GrantRetentionTest {
    /** 登记键与旧号均不可查，仍保留本资源最新终态。未模拟的写操作会因无数据源直接失败。 */
    private static final class Retained extends JdbcTemplate {
        private String latest = GrantProofs.INITIAL;

        @Override
        public <T> List<T> queryForList(String sql, Class<T> type, Object... args) {
            return sql.contains("idx_grant_latest") ? List.of(type.cast(latest)) : List.of();
        }

        @Override
        public <T> List<T> query(String sql, RowMapper<T> mapper, Object... args) {
            return List.of();
        }
    }

    /** 即便模拟清理发生在有效期内，旧登记与执行也不能因查空重新生效。 */
    @Test
    void preservesLatestWhenOldPairLeavesOnlineHistory() throws SQLException {
        var target = new GrantService.Target(ENABLE_ROLE, null, 17L, null);
        var jdbc = new Retained();
        var store = new GrantOperationStore(jdbc);
        var operator = mock(OperatorContext.class);
        var eligibility = mock(PermissionEligibilityService.class);
        var management = mock(PermissionManagementService.class);
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        beans.registerSingleton("management", management);
        var configured = new ConfiguredPermissions(operator, beans.getBeanProvider(PermissionManagementService.class));
        var policy = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                configured, null, null, null);
        // 用真实 Spring 事务边界配合无外部资源的 JDBC 接口夹具。
        var source = mock(DataSource.class);
        when(source.getConnection()).thenAnswer(call -> mock(Connection.class));
        var manager = new DataSourceTransactionManager(source);
        var service = new GrantOperations(operator, new GrantOperationAccess(policy, configured, null), store,
                new GrantExecution(store, manager), null, null, manager, new GrantSearchTimeout(source));
        when(operator.getTenantId()).thenReturn(null);
        when(operator.requireUserId()).thenReturn(7L);
        when(operator.getUserId()).thenReturn(7L);
        when(eligibility.hasPermission(GLOBAL, ROLE_ENABLE)).thenReturn(true);
        when(eligibility.effectiveRoles(GLOBAL, 7L)).thenReturn(List.of(
                new PermissionRole(9, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, true)));
        when(management.role(GLOBAL, 17L)).thenReturn(Optional.of(
                new PermissionRole(17, GLOBAL, "normal", "业务", null, false)));
        var authentication = mock(Authentication.class);
        var principal = Jwt.withTokenValue("unit").header("typ", "unit").subject("7").claim("sid", "test").build();
        when(authentication.isAuthenticated()).thenReturn(true);
        when(authentication.getPrincipal()).thenReturn(principal);
        var original = SecurityContextHolder.getContext();
        var current = SecurityContextHolder.createEmptyContext();
        current.setAuthentication(authentication);
        SecurityContextHolder.setContext(current);
        try {
            String ticket = service.issue(target, NONE, null);
            // 模拟后续办理结束且最早一对已离线。未知结果不能误报失败，原前序不能重新登记。
            jdbc.latest = "b".repeat(32);
            String old = "a".repeat(32);
            assertThatThrownBy(() -> service.result(old, null)).isInstanceOfSatisfying(GrantOperationConflict.class,
                    failure -> assertThat(failure.code()).isEqualTo("REFERENCE_GRANT_UNAVAILABLE"));
            assertThatThrownBy(() -> service.register(target, NONE, null, ticket, "c".repeat(32)))
                    .isInstanceOfSatisfying(GrantOperationConflict.class,
                            failure -> assertThat(failure.code()).isEqualTo("REFERENCE_GRANT_STALE"));
            assertThatThrownBy(() -> service.execute(target, old, "d".repeat(64), null, null))
                    .isInstanceOfSatisfying(GrantOperationConflict.class,
                            failure -> assertThat(failure.code()).isEqualTo("REFERENCE_GRANT_UNAVAILABLE"));
            verify(management, never()).setRoleEnabled(any(), anyLong(), anyBoolean());
        } finally {
            SecurityContextHolder.setContext(original);
        }
    }
}
