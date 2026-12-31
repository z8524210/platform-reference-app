package com.platform.reference.iam.authorization;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import javax.sql.DataSource;

import com.platform.capability.permission.api.dto.PermissionCatalogRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.PermissionRoleMembershipRequest;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.transaction.PlatformTransactionManager;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 复用真实 L3 办理服务和策略，仅在测试侧提供固定的目录接口与流水行。 */
public class GrantHistoryFixture {
    static final Set<String> HISTORY_CODES = Set.of(USER_ROLES, USER_READ, ROLE_PERMISSIONS, ROLE_DISABLE,
            ROLE_ENABLE, STATUS_MANAGE, USER_DIRECTORY_READ);
    static final long ACTOR = 7;
    static final long SYSTEM = 8;
    static final PermissionRole ADMIN = new PermissionRole(SYSTEM, GLOBAL, SYSTEM_ADMIN, "系统管理", null, true);
    static final PermissionRole ROLE = new PermissionRole(9, GLOBAL, "normal", "普通角色", null, false);
    static final PermissionDefinition PERMISSION = new PermissionDefinition(11, USER_READ, "读取", null, false);
    static final List<Long> IDS = List.of(9L);
    static final PermissionCatalogRequest REQUEST =
            new PermissionCatalogRequest(ACTOR, null, GLOBAL, READ_ROLE, IDS);
    final OperatorContext operator = mock(OperatorContext.class);
    final PermissionEligibilityService eligibility = mock(PermissionEligibilityService.class);
    final PermissionManagementService management = mock(PermissionManagementService.class);
    final UserManagementService users = mock(UserManagementService.class);
    final ConfiguredPermissions configured;
    final ManagementAuthorization policy;

    /** 为每个用例创建独立的接口和授权范围。 */
    public GrantHistoryFixture() {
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

    /** 协议空结果测试不提供业务行，误查存储会耗尽空迭代器并失败。 */
    public GrantOperations emptyHistory() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of());
        return operations(List.of());
    }

    /** 非法请求不能借入查询资格或目录结果。 */
    public void verifyNotRead() {
        verifyNoInteractions(eligibility, management, users);
    }

    int statements;
    int boundaries;
    Entry boundary;

    /** 固定各次短读的结果，复用实际行映射、资格检查和分页逻辑，不代替实库顺序与事务验证。 */
    GrantOperations operations(List<List<Entry>> pages) {
        var batches = pages.iterator();
        var jdbc = new JdbcTemplate() {
            @Override
            public <T> List<T> query(String sql, RowMapper<T> mapper, Object... args) {
                var result = new ArrayList<T>();
                try {
                    // 只模拟物理顺位键，后续由真实核权逻辑判定可见顺位。
                    if (sql.startsWith("SELECT active,created_at,row_seq FROM reference_grant_operation")) {
                        boundaries++;
                        assertThat(args).containsExactly(ACTOR, 979);
                        if (boundary != null) {
                            var key = mock(ResultSet.class);
                            when(key.getObject(2, LocalDateTime.class)).thenReturn(boundary.created());
                            when(key.getLong(3)).thenReturn(boundary.sequence());
                            result.add(mapper.mapRow(key, 0));
                        }
                        return result;
                    }
                    statements++;
                    for (var row : batches.next()) {
                        result.add(mapper.mapRow(stored(row), result.size()));
                    }
                } catch (SQLException failure) {
                    throw new AssertionError(failure);
                }
                return result;
            }
        };
        return new GrantOperations(operator, new GrantOperationAccess(policy, configured, null),
                new GrantOperationStore(jdbc), null, null, new GrantHistoryDirectory(users, policy),
                mock(PlatformTransactionManager.class), new GrantSearchTimeout(mock(DataSource.class)));
    }

    /** 构造已结束、登记名与现名不同的只读 R/T 配对。 */
    private static ResultSet stored(Entry row) throws SQLException {
        var source = mock(ResultSet.class);
        var key = GrantResource.of(row.target());
        when(source.getString(1)).thenReturn(row.id());
        when(source.getString(2)).thenReturn(key.family());
        when(source.getLong(3)).thenReturn(key.first());
        when(source.getLong(4)).thenReturn(key.second());
        when(source.getLong(5)).thenReturn(row.actor());
        when(source.getString(6)).thenReturn(row.target().action().name());
        when(source.getString(7)).thenReturn(row.kind().name());
        when(source.getObject(11, LocalDateTime.class)).thenReturn(row.created());
        when(source.getObject(12, LocalDateTime.class)).thenReturn(row.expiry());
        when(source.getObject(14, LocalDateTime.class)).thenReturn(row.created());
        when(source.getString(15)).thenReturn("NOT_EXECUTED");
        when(source.getBoolean(16)).thenReturn(true);
        when(source.getLong(17)).thenReturn(row.sequence());
        if (row.target().role() != null) {
            when(source.getString(18)).thenReturn("登记角色");
            when(source.getString(19)).thenReturn("normal");
        }
        if (row.target().permission() != null) {
            when(source.getString(20)).thenReturn("登记权限");
            when(source.getString(21)).thenReturn(PRODUCT_CREATE);
        }
        return source;
    }

    void catalog(Map<Long, Optional<PermissionRole>> result) {
        doAnswer(call -> {
            assertThat(policy.authorizeCatalog(REQUEST).allowed()).isTrue();
            return result;
        }).when(management).rolesByIds(GLOBAL, IDS);
    }

    /** 使用与候选独立的系统角色配置，逐键回答完整授权范围。 */
    void members(List<Long> protectedIds) {
        doAnswer(call -> {
            List<Long> ids = call.getArgument(2);
            authorizeMembers(ids);
            var result = new LinkedHashMap<Long, Boolean>();
            ids.forEach(id -> result.put(id, protectedIds.contains(id)));
            return result;
        }).when(management).configuredRoleMemberships(eq(GLOBAL), eq(SYSTEM), anyList());
    }

    void authorizeMembers(List<Long> ids) {
        assertThat(policy.authorizeMemberships(new PermissionRoleMembershipRequest(
                ACTOR, null, GLOBAL, SYSTEM, ids)).allowed()).isTrue();
    }

    static Entry row(int number, Target target) {
        var created = LocalDateTime.of(2026, 12, 19, 10, 0);
        return new Entry("%032x".formatted(number), target, ACTOR, GrantService.Kind.NONE, null, null, null,
                created, created.plusMinutes(5), null, null, null, number,
                new GrantOperationAccess.Snapshot(ACTOR, null, null, null, null));
    }
}
