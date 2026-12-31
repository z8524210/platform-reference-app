package com.platform.reference.iam.authorization;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.LongStream;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionDecision;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.enums.PermissionBatchAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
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
    private static final Set<String> PAGE_ACTIONS = Set.of(USER_DIRECTORY_READ, USER_READ, USER_UPDATE,
            USER_DISABLE, USER_RESTORE, USER_RESET, USER_ROLES, WAREHOUSE_SCOPE_MANAGE, WAREHOUSE_READ);
    private static final Set<String> DIRECTORY = Set.of(USER_DIRECTORY_READ, USER_READ);
    private static final long ACTOR = 71L;
    private static final long TARGET = 83L;
    private final OperatorContext operator = mock(OperatorContext.class);
    private final PermissionEligibilityService eligibility = mock(PermissionEligibilityService.class);
    private final PermissionManagementService management = mock(PermissionManagementService.class);
    private ManagementAuthorization policy;
    private final GrantExecution execution = new GrantExecution(null, mock(PlatformTransactionManager.class)) {
        // 此处仅观察写策略的确认范围，登记与事务绑定另走独立实库验证。
        @Override
        <T> T withinTransaction(GrantService.Target target, java.util.function.Supplier<T> write) {
            return write.get();
        }
    };
    private final GrantConfirmation confirmation = new GrantConfirmation(new JdbcTemplate(),
            mock(PlatformTransactionManager.class), execution);
    private final PermissionPolicies policies = new PermissionPolicies(null, mock(PlatformTransactionManager.class)) {
        @Override Snapshot loadForWrite() {
            return load();
        }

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
                confirmation, new WarehouseScopeStore(new JdbcTemplate() {
                    @Override
                    @SuppressWarnings("unchecked")
                    public <T> T query(String sql, org.springframework.jdbc.core.ResultSetExtractor<T> extractor, Object... args) {
                        var all = new WarehouseScopeService.Range(WarehouseScopeService.Mode.ALL, List.of());
                        return (T) new WarehouseScopeService.View(all, all, 6L, List.of());
                    }

                    @Override
                    @SuppressWarnings("unchecked")
                    public <T> T queryForObject(String sql, org.springframework.jdbc.core.RowMapper<T> mapper, Object... args) {
                        var all = WarehouseScopeService.Mode.ALL;
                        return (T) new WarehouseScopeStore.Revision(all, all, 6L);
                    }
                }));
        for (var group : List.of(BUSINESS_WRITES, QUERIES, CORE)) {
            group.forEach(code -> rules.put(code, new PermissionPolicies.Rule(code, true, false)));
        }
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        when(operator.requireUserId()).thenReturn(ACTOR);
    }

    /** 展示仅查三项，创建仅查两项。任何未授权或不支持的组合均不降级为逐项或全量读取。 */
    @Test
    void warehouseActionsUseExactCurrentSubsets() {
        var view = Set.of(WAREHOUSE_READ, WAREHOUSE_UPDATE, WAREHOUSE_STATUS);
        var create = Set.of(WAREHOUSE_READ, WAREHOUSE_CREATE);
        when(eligibility.matchedPermissions(GLOBAL, view)).thenReturn(Set.of(WAREHOUSE_UPDATE))
                .thenReturn(Set.of(WAREHOUSE_READ, WAREHOUSE_STATUS))
                .thenReturn(Set.of(WAREHOUSE_READ, USER_READ))
                .thenThrow(new UnsupportedOperationException());
        when(eligibility.matchedPermissions(GLOBAL, create)).thenReturn(Set.of(WAREHOUSE_CREATE)).thenReturn(create);
        assertThatThrownBy(() -> policy.catalog(WAREHOUSE_READ)).isInstanceOf(CoreException.class);
        assertThat(policy.catalog(WAREHOUSE_READ)).isEqualTo(new ManagementAuthorization.CatalogAccess(ACTOR,
                new WarehouseScopeStore.Access(true, true, Set.of(), Set.of()), Set.of(WAREHOUSE_READ, WAREHOUSE_STATUS)));
        for (int attempt = 0; attempt < 2; attempt++) {
            assertThatExceptionOfType(CoreException.class).isThrownBy(() -> policy.catalog(WAREHOUSE_READ))
                    .satisfies(e -> assertThat(e.errorCode()).isEqualTo(PermissionErrorCode.AUTHORITY_FAILURE));
        }
        assertThatThrownBy(() -> policy.catalog(WAREHOUSE_CREATE)).isInstanceOf(CoreException.class);
        assertThat(policy.catalog(WAREHOUSE_CREATE).actor()).isEqualTo(ACTOR);
        when(operator.getTenantId()).thenReturn(3L);
        assertThatThrownBy(() -> policy.catalog(WAREHOUSE_READ)).isInstanceOf(CoreException.class);
        verify(eligibility, times(4)).matchedPermissions(GLOBAL, view);
        verify(eligibility, times(2)).matchedPermissions(GLOBAL, create);
        verifyNoMoreInteractions(eligibility);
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

    /** 目录回调按可信身份重取合并后的 GLOBAL 资格。查询失败由 User 选择拒绝语义。 */
    @Test
    void checksDirectoryIndependentlyOnEveryCall() {
        assertThat(policy.directoryReadAllowed(TARGET)).isFalse();
        assertThat(policy.directoryReadAllowed(0)).isFalse();
        when(operator.getTenantId()).thenReturn(1L);
        assertThat(policy.directoryReadAllowed(ACTOR)).isFalse();
        when(operator.getTenantId()).thenReturn(null);
        verifyNoInteractions(eligibility);
        when(eligibility.matchedPermissions(GLOBAL, DIRECTORY))
                .thenReturn(Set.of(USER_DIRECTORY_READ))
                .thenReturn(Set.of(USER_READ))
                .thenReturn(Set.of()) // 只有修改权时，两项读取权均未命中。
                .thenThrow(new IllegalStateException("资格读取失败"));
        assertThat(policy.directoryReadAllowed(ACTOR)).isTrue();
        assertThat(policy.userAllowed(ACTOR, UserAction.READ, ACTOR)).isFalse();
        assertThat(policy.userAllowed(ACTOR, UserAction.LIST, null)).isFalse();
        assertThat(policy.directoryReadAllowed(ACTOR)).isTrue();
        assertThat(policy.directoryReadAllowed(ACTOR)).isFalse();
        assertThatIllegalStateException().isThrownBy(() -> policy.directoryReadAllowed(ACTOR));
    }

    /** 目录加修改不足以读取目标配置。无完整读取时不展示治理入口，独立查询和撤销关系仍可用。 */
    @Test
    void pageRestrictionsDoNotPreventIndependentRevocation() {
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(
                Set.of(USER_DIRECTORY_READ, USER_UPDATE, USER_ROLES, WAREHOUSE_SCOPE_MANAGE, WAREHOUSE_READ));
        when(eligibility.hasPermission(GLOBAL, USER_ROLES)).thenReturn(true);
        when(eligibility.hasPermission(GLOBAL, USER_UPDATE)).thenReturn(true);
        var access = policy.pageAccess();
        assertThat(access.policies()).isNull();
        assertThat(policy.options(access, TARGET, AccountStatus.NORMAL))
                .isEqualTo(new ManagementAuthorization.Options(null, Set.of()));
        assertThat(policy.userAllowed(ACTOR, UserAction.UPDATE_PROFILE, TARGET)).isFalse();
        verifyNoInteractions(management);

        assertThat(policy.authorize(request(READ_SUBJECT_ROLES, GLOBAL, TARGET, null, Set.of(), List.of()))
                .allowed()).isTrue();
        assertThat(withFact(request(REVOKE_ROLE, GLOBAL, TARGET, "reader", Set.of(USER_READ), List.of(TARGET)))
                .allowed()).isTrue();
        assertThat(withFact(request(ASSIGN_ROLE, GLOBAL, TARGET, "reader", Set.of(USER_READ), List.of(TARGET)))
                .allowed()).isFalse();
    }

    /** 保留不依赖完整读取的独立动作。只有完整读取和修改同时具备时才可能编辑合格目标。 */
    @Test
    void checksStatusSelfAndProtectionForRowActions() {
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS))
                .thenReturn(Set.of(USER_DIRECTORY_READ, USER_UPDATE, USER_RESET, USER_DISABLE, USER_RESTORE))
                .thenReturn(Set.of(USER_READ, USER_UPDATE));
        var access = policy.pageAccess();
        assertThat(policy.options(access, TARGET, AccountStatus.NORMAL).actions())
                .containsExactlyInAnyOrder(USER_RESET, USER_DISABLE);
        assertThat(policy.options(access, TARGET, AccountStatus.DISABLED).actions())
                .containsExactlyInAnyOrder(USER_RESET, USER_RESTORE);
        assertThat(policy.options(access, ACTOR, AccountStatus.NORMAL).actions()).isEmpty();
        var editor = policy.pageAccess();
        assertThat(policy.options(editor, ACTOR, AccountStatus.NORMAL).actions()).containsExactly(USER_UPDATE);
        assertThat(policy.options(editor, TARGET, AccountStatus.NORMAL).actions()).containsExactly(USER_UPDATE);
        when(eligibility.hasPermission(GLOBAL, USER_READ)).thenReturn(true);
        when(eligibility.hasPermission(GLOBAL, USER_UPDATE)).thenReturn(true);
        assertThat(policy.userAllowed(ACTOR, UserAction.UPDATE_PROFILE, TARGET)).isTrue();
        when(management.subjectRoles(GLOBAL, TARGET)).thenReturn(List.of(system(false)));
        assertThat(policy.options(editor, TARGET, AccountStatus.NORMAL).actions()).isEmpty();
        assertThat(policy.userAllowed(ACTOR, UserAction.UPDATE_PROFILE, TARGET)).isFalse();
    }

    /** 无行或只有查询动作时不访问目标关系。取回完整页后只剩目录权也不能返回总数。 */
    @Test
    void skipsTargetReadsForPureSearchAndEmptyPages() {
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(Set.of(USER_READ, USER_RESET));
        assertThat(policy.accountOptions(List.of())).isEmpty();
        assertThat(policy.directoryOptions(List.of())).isEmpty();
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(Set.of(USER_DIRECTORY_READ));
        var user = new UserSummary(TARGET, "ordinary", "同名", AccountStatus.NORMAL);
        assertThat(policy.directoryOptions(List.of(user))).containsEntry(TARGET,
                new ManagementAuthorization.Options(null, Set.of()));
        assertThatThrownBy(() -> policy.accountOptions(List.of())).isInstanceOfSatisfying(CoreException.class,
                ex -> assertThat(ex.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
        verifyNoInteractions(management);
    }

    /** 本人、停用系统角色、重复来源、最后一名敏感账户。权限和角色均停用也不能跳过保护。 */
    @Test
    void protectsLastSubjectAndRechecksWritesWithoutReusingPage() {
        var users = List.of(new UserSummary(92, "former", "同名", AccountStatus.DISABLED),
                new UserSummary(ACTOR, "gov", "本人", AccountStatus.NORMAL),
                new UserSummary(TARGET, "staff", "同名", AccountStatus.NORMAL));
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS))
                .thenReturn(Set.of(USER_READ, USER_UPDATE, USER_ROLES, USER_RESET, USER_RESTORE));
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        var ordinary = new PermissionRole(5, GLOBAL, "plain", "普通", null, true);
        var sensitive = new PermissionRole(8, GLOBAL, "past", "历史", null, false);
        var held = new LinkedHashMap<Long, List<PermissionRole>>();
        held.put(ACTOR, List.of(system(false)));
        held.put(TARGET, List.of(ordinary));
        held.put(92L, List.of(ordinary, sensitive));
        var ids = List.copyOf(held.keySet());
        when(management.configuredRolesBySubject(GLOBAL, ids)).thenAnswer(call -> {
            approvePageRead(PermissionBatchAction.SUBJECT_ROLES, ids);
            return held;
        });
        var byRole = new LinkedHashMap<Long, List<PermissionDefinition>>();
        byRole.put(5L, List.of());
        byRole.put(8L, List.of(new PermissionDefinition(1, USER_RESET, "重置", null, false)));
        var roles = List.copyOf(byRole.keySet());
        when(management.configuredPermissionsByRole(GLOBAL, roles)).thenAnswer(call -> {
            approvePageRead(PermissionBatchAction.ROLE_PERMISSIONS, roles);
            return byRole;
        });
        var options = policy.directoryOptions(users);
        assertThat(options.get(ACTOR)).isEqualTo(new ManagementAuthorization.Options(true, Set.of(USER_UPDATE)));
        assertThat(options.get(TARGET).protectedAccount()).isFalse();
        assertThat(options.get(92L)).isEqualTo(new ManagementAuthorization.Options(true,
                Set.of(USER_RESET, USER_ROLES, USER_UPDATE, USER_RESTORE)));
        verify(management).configuredRolesBySubject(GLOBAL, ids);
        verify(management).configuredPermissionsByRole(GLOBAL, roles);
        verifyNoMoreInteractions(management);
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(Set.of(USER_DIRECTORY_READ, USER_RESET));
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of());
        var it = policy.directoryOptions(users);
        assertThat(it.get(92L)).isEqualTo(new ManagementAuthorization.Options(null, Set.of()));
        assertThat(it.get(TARGET).actions()).containsExactly(USER_RESET);
        when(eligibility.hasPermission(GLOBAL, USER_RESET)).thenReturn(true);
        when(management.subjectRoles(GLOBAL, TARGET)).thenReturn(List.of(system(false)));
        assertThat(policy.userAllowed(ACTOR, UserAction.RESET_PASSWORD, TARGET)).isFalse();
    }

    /** 批次范围必须与策略完全一致。漏键、错域或重复行不能折算成普通账户。 */
    @Test
    void rejectsIncompleteOrUnapprovedPageProtection() {
        var user = new UserSummary(TARGET, "target", "同名", AccountStatus.NORMAL);
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(Set.of(USER_READ, USER_DISABLE));
        var ids = List.of(TARGET);
        var role = new PermissionRole(7, GLOBAL, "role", "角色", null, true);
        var other = new PermissionRole(7, PermissionScope.tenant(2), "role", "角色", null, true);
        var subjects = Map.of(TARGET, List.of(role));
        var roles = List.of(7L);
        when(management.configuredRolesBySubject(GLOBAL, ids)).thenAnswer(call -> {
            assertThat(policy.authorizeBatch(new PermissionBatchRequest(ACTOR, null, GLOBAL,
                    PermissionBatchAction.SUBJECT_ROLES, List.of(ACTOR), null, 0)).allowed()).isFalse();
            return subjects;
        });
        assertThatThrownBy(() -> policy.directoryOptions(List.of(user))).isInstanceOfSatisfying(CoreException.class,
                ex -> assertThat(ex.errorCode()).isEqualTo(PermissionErrorCode.AUTHORITY_FAILURE));
        doAnswer(call -> {
            approvePageRead(PermissionBatchAction.ROLE_PERMISSIONS, roles);
            return Map.of();
        }).when(management).configuredPermissionsByRole(GLOBAL, roles);
        for (var result : List.of(Map.of(), Map.of(TARGET, List.of(other)), Map.of(TARGET, List.of(role, role)), subjects)) {
            doAnswer(call -> {
                approvePageRead(PermissionBatchAction.SUBJECT_ROLES, ids);
                return result;
            }).when(management).configuredRolesBySubject(GLOBAL, ids);
            assertThatThrownBy(() -> policy.directoryOptions(List.of(user))).isInstanceOfSatisfying(CoreException.class,
                    ex -> assertThat(ex.errorCode()).isEqualTo(PermissionErrorCode.STORAGE_FAILURE));
        }
        verify(management).configuredPermissionsByRole(GLOBAL, roles);
    }

    /** 101 种不同来源按 100 + 1 读取，最后一个角色影响本页动作。 */
    @Test
    void protectsAcrossDistinctRoleBatches() {
        var user = new UserSummary(TARGET, "target", "目标", AccountStatus.NORMAL);
        when(eligibility.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(Set.of(USER_READ, USER_DISABLE));
        var roles = LongStream.rangeClosed(1, 101)
                .mapToObj(id -> new PermissionRole(id, GLOBAL, "r" + id, "角色", null, true)).toList();
        when(management.configuredRolesBySubject(GLOBAL, List.of(TARGET))).thenAnswer(call -> {
            approvePageRead(PermissionBatchAction.SUBJECT_ROLES, List.of(TARGET));
            return Map.of(TARGET, roles);
        });
        when(management.configuredPermissionsByRole(eq(GLOBAL), anyList())).thenAnswer(call -> {
            List<Long> ids = call.getArgument(1);
            approvePageRead(PermissionBatchAction.ROLE_PERMISSIONS, ids);
            var result = new LinkedHashMap<Long, List<PermissionDefinition>>();
            ids.forEach(id -> result.put(id, id == 101L
                    ? List.of(new PermissionDefinition(1, USER_RESET, "重置", null, true)) : List.of()));
            return result;
        });
        assertThat(policy.directoryOptions(List.of(user)).get(TARGET).actions()).isEmpty();
        verify(management).configuredPermissionsByRole(GLOBAL, LongStream.rangeClosed(1, 100).boxed().toList());
        verify(management).configuredPermissionsByRole(GLOBAL, List.of(101L));
    }

    /** 模拟已核验操作者的 L2 对本次有序目标调用独立批策略。 */
    private void approvePageRead(PermissionBatchAction action, List<Long> ids) {
        var response = policy.authorizeBatch(new PermissionBatchRequest(ACTOR, null, GLOBAL, action, ids, null, 0));
        assertThat(response.allowed()).isTrue();
        assertThat(response.crossScopeAllowed()).isFalse();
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
            var change = request(action, GLOBAL, target, "reader", Set.of(USER_READ), List.of(TARGET));
            assertThat(policy.authorize(change).allowed()).isFalse();
            assertThat(policy.affectedSubjectRoleCode(change)).contains(SYSTEM_ADMIN);
            assertThat(policy.authorizeWithRoleFact(change, "other", false).allowed()).isFalse();
            assertThat(policy.authorizeWithRoleFact(change, SYSTEM_ADMIN, true).allowed()).isFalse();
            var allowed = withFact(change);
            assertThat(allowed.allowed()).isTrue();
            assertThat(allowed.delegablePermissions()).isEqualTo(
                    Set.of(BIND_PERMISSION, ENABLE_ROLE, ASSIGN_ROLE).contains(action) ? Set.of(USER_READ) : Set.of());
            assertThat(allowed.selfGrantAllowed()).isFalse();
            assertThat(allowed.crossScopeAllowed()).isFalse();
            assertThat(withFact(request(action, GLOBAL, target, "reader", Set.of(ROLE_CREATE), List.of(TARGET))).allowed()).isFalse();
            assertThat(withFact(request(action, GLOBAL, target, "reader", Set.of(USER_RESET), List.of(TARGET))).allowed())
                    .isEqualTo(action != ASSIGN_ROLE && action != BIND_PERMISSION && action != ENABLE_ROLE);
            assertThat(withFact(request(action, GLOBAL, target, "reader", Set.of(), List.of(TARGET, ACTOR))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, GLOBAL, target, SYSTEM_ADMIN, Set.of(), List.of(TARGET))).allowed()).isFalse();
            assertThat(policy.authorize(request(action, PermissionScope.tenant(2), target, "reader", Set.of(), List.of(TARGET))).allowed()).isFalse();
            assertThat(withFact(request(action, PermissionScope.tenant(2), target, "reader", Set.of(), List.of(TARGET))).allowed()).isFalse();
        }
        var assign = request(ASSIGN_ROLE, GLOBAL, TARGET, "reader", Set.of(), List.of(TARGET));
        assertThat(policy.authorizeWithRoleFact(assign, SYSTEM_ADMIN, true).allowed()).isFalse();
        verifyNoInteractions(management);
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

    /** 相同请求的每次判断重新核对当前权限、完整范围与策略，最后一个主体也不能是本人或非法标识。 */
    @Test
    void rechecksPolicyAtEveryWriteBoundary() {
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        when(eligibility.hasPermission(GLOBAL, ROLE_PERMISSIONS)).thenReturn(true);
        var subjects = java.util.stream.LongStream.range(1000, 2000).boxed().toList();
        var bind = request(BIND_PERMISSION, GLOBAL, null, "reader", Set.of(USER_READ), subjects);
        assertThat(withFact(bind).allowed()).isTrue();
        assertThat(withFact(bind).allowed()).isTrue();
        rules.put(USER_READ, new PermissionPolicies.Rule(USER_READ, false, false));
        assertThat(withFact(bind).allowed()).isFalse();
        rules.put(USER_READ, new PermissionPolicies.Rule(USER_READ, true, false));
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(false)));
        assertThat(withFact(bind).allowed()).isFalse();
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        for (long invalid : List.of(ACTOR, 0L, -1L)) {
            var changed = new java.util.ArrayList<>(subjects);
            changed.set(999, invalid);
            assertThat(withFact(request(BIND_PERMISSION, GLOBAL, null, "reader", Set.of(USER_READ), changed))
                    .allowed()).isFalse();
        }
        assertThat(withFact(request(BIND_PERMISSION, GLOBAL, TARGET, "reader", Set.of(USER_READ), subjects))
                .allowed()).isFalse();
        assertThat(policy.affectedSubjectRoleCode(bind)).contains(SYSTEM_ADMIN);
        when(operator.getUserId()).thenReturn(TARGET);
        assertThat(withFact(bind).allowed()).isFalse();
        verifyNoInteractions(management);
    }

    /** 普通角色的目录启停同样要求锁内事实。停用无需恢复确认，恢复仍要求确认。 */
    @Test
    void doesNotApplySystemRoleExceptionToOrdinaryCatalogChanges() {
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(system(true)));
        when(eligibility.hasPermission(GLOBAL, STATUS_MANAGE)).thenReturn(true);
        for (var action : List.of(ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE)) {
            var request = new PermissionAuthorizationRequest(ACTOR, null, action, GLOBAL, null, 12L, 6L,
                    "reader", Set.of(USER_UPDATE), List.of(TARGET));
            assertThat(policy.affectedSubjectRoleCode(request)).contains(SYSTEM_ADMIN);
            assertThat(policy.authorize(request).allowed()).isFalse();
            assertThat(policy.authorizeWithRoleFact(request, SYSTEM_ADMIN, true).allowed()).isFalse();
            assertThat(withFact(request).allowed()).isEqualTo(action == DISABLE_PERMISSION_IN_ROLE);
        }
        verifyNoInteractions(management);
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
            String members = GrantFingerprint.members(34L, List.of(ACTOR));
            var scope = new GrantService.Scope(ACTOR, new GrantService.Target(ENABLE_PERMISSION, null, null, 6L),
                    Set.of(code), java.util.Map.of(34L, members),
                    new GrantService.Preview("恢复", List.of(code), List.of(code), 1, 1, GrantService.Kind.CHECK, "scope", null,
                            new GrantService.AccountImpact(GrantService.Direction.RESTORE, false, List.of(), false,
                                    null, null, 6L)));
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

    /** 模拟 L2 已在本次真实写锁下排除系统角色命中的分支。 */
    private PermissionDecision withFact(PermissionAuthorizationRequest request) {
        return policy.authorizeWithRoleFact(request, SYSTEM_ADMIN, false);
    }

    private static PermissionAuthorizationRequest request(PermissionAction action, PermissionScope scope,
                                                          Long subject, String role, Set<String> codes, List<Long> subjects) {
        Long permissionId = action == BIND_PERMISSION || action == UNBIND_PERMISSION ? 6L : null;
        return new PermissionAuthorizationRequest(ACTOR, null, action, scope, subject,
                action == READ_SUBJECT_ROLES ? null : 12L, permissionId, role, codes, subjects);
    }

    private static PermissionRole system(boolean enabled) {
        return new PermissionRole(34, GLOBAL, SYSTEM_ADMIN, "系统管理员", null, enabled);
    }
}
