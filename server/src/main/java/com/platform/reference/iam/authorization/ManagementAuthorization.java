package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.function.Function;
import java.util.function.LongPredicate;
import java.util.function.ToLongFunction;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionBatchDecision;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionCatalogRequest;
import com.platform.capability.permission.api.dto.PermissionRoleMembershipRequest;
import com.platform.capability.permission.api.dto.PermissionDecision;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.auth.CatalogRequest;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** GLOBAL 单企业管理授权。操作者按有效授权，目标按全部配置关系，二者不能混用。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class ManagementAuthorization {
    private static final Set<String> DIRECTORY = Set.of(USER_DIRECTORY_READ, USER_READ);
    static final Set<String> ACCOUNT_IMPACT = Set.of(USER_READ, ROLE_READ, PERMISSION_READ, USER_ROLES, ROLE_PERMISSIONS);
    private static final Set<String> ACCOUNT_PAGE = Set.of(USER_DIRECTORY_READ, USER_READ, USER_UPDATE,
            USER_DISABLE, USER_RESTORE, USER_RESET, USER_ROLES, WAREHOUSE_SCOPE_MANAGE, WAREHOUSE_READ);
    private static final Set<String> HISTORY_ACTIONS = Set.of(USER_DIRECTORY_READ, USER_READ, USER_ROLES,
            ROLE_PERMISSIONS, ROLE_ENABLE, ROLE_DISABLE, STATUS_MANAGE);
    private final OperatorContext operator;
    private final ObjectProvider<PermissionEligibilityService> eligibility;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final GrantConfirmation confirmation;
    private final WarehouseScopeStore warehouseScopes;

    /** 资格服务延迟解析，内部关系读取有单独的精确授权边界。 */
    public ManagementAuthorization(OperatorContext operator, ObjectProvider<PermissionEligibilityService> eligibility,
                            ConfiguredPermissions configured, PermissionPolicies policies, GrantConfirmation confirmation,
                            WarehouseScopeStore warehouseScopes) {
        this.operator = operator;
        this.eligibility = eligibility;
        this.configured = configured;
        this.policies = policies;
        this.confirmation = confirmation;
        this.warehouseScopes = warehouseScopes;
    }

    /** 仅由当前管理请求持有。无跨请求缓存，不保存其他人的资格、委派结果或写内影响。 */
    public static final class ActorFacts {
        private final Map<String, Boolean> actions = new HashMap<>();
        private Boolean administrator;
        private UserAction approvedAction;
        private Long approvedTarget;
    }

    /** 已通过本应用的管理协调、在线身份与单企业限制才会得到实例。 */
    private ActorFacts facts() {
        return CatalogRequest.management(operator.requireUserId());
    }

    /** 成组查尚未判定的动作。不在本应用同步窗口内的独立服务调用，仍由实际判断点自行取权。 */
    void prepareActions(Set<String> codes) {
        var facts = facts();
        if (facts == null || facts.actions.keySet().containsAll(codes)) {
            return;
        }
        var missing = new HashSet<>(codes);
        missing.removeAll(facts.actions.keySet());
        var granted = matched(Set.copyOf(missing));
        missing.forEach(code -> facts.actions.put(code, granted.contains(code)));
    }

    /** 仅取本次所需集合。无请求上下文时直接向权威来源求交，不能使用上次调用的结果。 */
    private Set<String> selected(Set<String> codes) {
        var facts = facts();
        if (facts == null) {
            return matched(codes);
        }
        prepareActions(codes);
        return codes.stream().filter(facts.actions::get).collect(java.util.stream.Collectors.toUnmodifiableSet());
    }

    /** 管理端即使操作本人也先核对动作，独立本人改密走 User 原契约。 */
    public void requireUserAction(UserAction action, Long target) {
        if (target != null && target <= 0) {
            throw new CoreException(UserErrorCode.INVALID_SUBJECT);
        }
        if (action == UserAction.LIST || action == UserAction.READ) {
            prepareActions(ACCOUNT_PAGE);
        }
        if (!userAllowed(operator.requireUserId(), action, target)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        // 本应用入口先处理依赖故障和本人业务限制。User 回调用同一主体、动作和目标时沿用结论。
        var facts = facts();
        if (facts != null) {
            facts.approvedAction = action;
            facts.approvedTarget = target;
        }
    }

    /** L3 在调用查询服务前独立核对，保留权限依赖故障与 User 回调拒绝的不同语义。 */
    public void requireDirectoryRead() {
        prepareActions(ACCOUNT_PAGE);
        if (!directoryReadAllowed(operator.requireUserId())) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** 目录只接纳与当前可信主体一致的全局身份。完整读取可查摘要，反向不成立。 */
    public boolean directoryReadAllowed(long actor) {
        if (actor <= 0 || !Objects.equals(operator.getUserId(), actor) || operator.getTenantId() != null) {
            return false;
        }
        return canReadDirectory(selected(DIRECTORY));
    }

    /** 办理历史披露前按本页动作重取授权，动作失权时不能仅去掉姓名后返回旧记录。 */
    boolean historyDirectoryAllowed(long actor, Set<PermissionAction> actions) {
        if (actor <= 0 || !Objects.equals(operator.getUserId(), actor) || operator.getTenantId() != null) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var permissions = matched(HISTORY_ACTIONS);
        if (actions.isEmpty() || actions.stream().anyMatch(action -> !GrantHistoryAccess.permits(action, permissions))) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return canReadDirectory(permissions);
    }

    /** 管理编辑即使指向本人仍须双权。重置与启停各自独立授权且禁止办理本人。 */
    public boolean userAllowed(long actor, UserAction action, Long target) {
        if (actor <= 0 || !Objects.equals(operator.getUserId(), actor) || operator.getTenantId() != null || action == null) {
            return false;
        }
        var facts = CatalogRequest.management(actor);
        if (facts != null && facts.approvedAction == action && Objects.equals(facts.approvedTarget, target)) {
            return true;
        }
        if (action == UserAction.UPDATE_PROFILE) {
            prepareActions(Set.of(USER_READ, USER_UPDATE));
        }
        return switch (action) {
            case BOOTSTRAP -> false;
            case LIST -> target == null && has(USER_READ);
            case READ -> valid(target) && has(USER_READ);
            case CREATE -> target == null && has(USER_CREATE);
            case UPDATE_PROFILE -> valid(target) && has(USER_READ) && has(USER_UPDATE)
                    && (actor == target || manageable(actor, target));
            case RESTORE -> valid(target) && has(USER_RESTORE) && manageable(actor, target);
            case DISABLE -> valid(target) && has(USER_DISABLE) && manageable(actor, target);
            case RESET_PASSWORD -> valid(target) && has(USER_RESET) && manageable(actor, target);
        };
    }

    /** 只收窄用户页动作。无完整读取时不为编辑或治理读取目标关系，独立收权仍按原资格判断。 */
    public PageAccess pageAccess() {
        long actor = operator.requireUserId();
        var actions = new HashSet<>(selected(ACCOUNT_PAGE));
        if (!actions.contains(USER_READ)) {
            actions.remove(USER_UPDATE);
            actions.remove(USER_ROLES);
            actions.remove(WAREHOUSE_SCOPE_MANAGE);
        } else if (actions.contains(WAREHOUSE_SCOPE_MANAGE)
                && (!actions.contains(WAREHOUSE_READ) || !warehouseScopes.hasAll(actor))) {
            actions.remove(WAREHOUSE_SCOPE_MANAGE);
        }
        boolean inspect = actions.contains(USER_ROLES) || actions.contains(WAREHOUSE_SCOPE_MANAGE)
                || actions.stream().anyMatch(code -> USER_WRITES.contains(code) && !USER_CREATE.equals(code));
        return new PageAccess(actor, Set.copyOf(actions), inspect && admin(), inspect ? policies.load() : null);
    }

    /** 页面资格只用于展示。写入时不复用。 */
    public record PageAccess(long actor, Set<String> actions, boolean admin, PermissionPolicies.Snapshot policies) {}

    /** 保护标志仅向同时具备完整读取和角色管理资格的系统管理人员开放。 */
    public record Options(Boolean protectedAccount, Set<String> actions) {}

    /** 只投影 User 已授权的当页摘要。未获本次读取资格连同总数一起拒绝。 */
    public Map<Long, Options> directoryOptions(List<UserSummary> users) {
        return pageOptions(users, false, UserSummary::userId, UserSummary::status);
    }

    /** 原完整列表须独立具备完整读取权，摘要权不够。 */
    public Map<Long, Options> accountOptions(List<UserAccount> users) {
        return pageOptions(users, true, UserAccount::userId, UserAccount::status);
    }

    /** 仅本页共享保护事实。排序用于精确批授权，控制器仍按 User 原顺序装配。 */
    private <T> Map<Long, Options> pageOptions(List<T> users, boolean full, ToLongFunction<T> key,
                                              Function<T, AccountStatus> status) {
        var page = new ConfiguredPermissions.UserPage(pageAccess(), full);
        if (!page.readable()) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var states = new TreeMap<Long, AccountStatus>();
        for (var user : users) {
            long id = key.applyAsLong(user);
            var state = status.apply(user);
            if (id <= 0 || state == null || states.put(id, state) != null) {
                throw GrantMembers.invalid();
            }
        }
        var result = new HashMap<Long, Options>();
        if (page.access().policies() == null) {
            states.keySet().forEach(id -> result.put(id, new Options(null, Set.of())));
            return Map.copyOf(result);
        }
        var subjects = List.copyOf(states.keySet());
        var sensitive = new HashMap<Long, Boolean>();
        for (int start = 0; start < subjects.size(); start += GrantMembers.BATCH) {
            var ids = subjects.subList(start, Math.min(start + GrantMembers.BATCH, subjects.size()));
            var held = configured.pageHoldings(page, ids);
            if (!ids.equals(new ArrayList<>(held.keySet()))) {
                throw GrantMembers.invalid();
            }
            readSensitivity(page, held, sensitive);
            held.forEach((id, roles) -> result.put(id, options(page.access(), id, states.get(id),
                    protection(roles, sensitive::get))));
        }
        return Map.copyOf(result);
    }

    /** 逐批消费权限明细，仅保留角色是否敏感。配置了系统角色的主体已受最高保护。 */
    private void readSensitivity(ConfiguredPermissions.UserPage page, Map<Long, List<PermissionRole>> held,
                                 Map<Long, Boolean> sensitive) {
        var missing = new TreeSet<Long>();
        for (var roles : held.values()) {
            if (roles == null) {
                throw GrantMembers.invalid();
            }
            long last = 0;
            for (var role : roles) {
                if (role == null || role.id() <= last || !GLOBAL.equals(role.scope())
                        || role.code() == null || role.code().isBlank()) {
                    throw GrantMembers.invalid();
                }
                last = role.id();
            }
            if (roles.stream().noneMatch(ManagementAuthorization::systemRole)) {
                for (var role : roles) {
                    if (!sensitive.containsKey(role.id())) {
                        missing.add(role.id());
                    }
                }
            }
        }
        var roles = List.copyOf(missing);
        for (int start = 0; start < roles.size(); start += GrantMembers.BATCH) {
            var ids = roles.subList(start, Math.min(start + GrantMembers.BATCH, roles.size()));
            configured.pageDefinitions(page, ids).forEach((id, items) ->
                    sensitive.put(id, hasSensitive(items, page.access().policies())));
        }
    }

    /** 按当前状态、本人限制及目标保护筛选操作；纯查询者无需读取目标关系。 */
    public Options options(PageAccess page, long target, AccountStatus status) {
        if (page.policies() == null) {
            return new Options(null, Set.of());
        }
        return options(page, target, status, targetRoles(target, page.policies()).protection());
    }

    /** 详情、摘要和完整列表使用同一动作及保护披露规则。 */
    private static Options options(PageAccess page, long target, AccountStatus status, Protection protection) {
        boolean self = target == page.actor();
        boolean manage = !self && protection.permits(page.admin());
        boolean roles = page.admin() && page.actions().contains(USER_ROLES);
        var actions = new HashSet<String>();
        if (manage || self) {
            actions.add(USER_UPDATE);
        }
        if (manage) {
            actions.add(USER_RESET);
            actions.add(status == AccountStatus.NORMAL ? USER_DISABLE : USER_RESTORE);
            if (roles) {
                actions.add(USER_ROLES);
            }
            if (page.admin()) {
                actions.add(WAREHOUSE_SCOPE_MANAGE);
            }
        }
        actions.retainAll(page.actions());
        return new Options(roles ? protection != Protection.ORDINARY : null, Set.copyOf(actions));
    }

    /** 只有当前全局主体的普通角色变更需要核对系统角色绑定，角色编码由应用固定。 */
    public Optional<String> affectedSubjectRoleCode(PermissionAuthorizationRequest request) {
        return trusted(request) && requiresRoleFact(request) ? Optional.of(SYSTEM_ADMIN) : Optional.empty();
    }

    /** 只接收当前受控动作的精确事实。未命中仍须逐次复核动作、本人、委派与确认范围。 */
    public PermissionDecision authorizeWithRoleFact(PermissionAuthorizationRequest request, String roleCode,
                                                    boolean matched) {
        if (!trusted(request) || !requiresRoleFact(request) || !validRoleTarget(request)
                || !SYSTEM_ADMIN.equals(roleCode) || matched) {
            return PermissionDecision.deny();
        }
        return decide(request);
    }

    /** 保留原查询、目录顶层以及系统角色逐角色例外。普通写缺少锁内事实时不得回退。 */
    public PermissionDecision authorize(PermissionAuthorizationRequest request) {
        if (!trusted(request) || requiresRoleFact(request)) {
            return PermissionDecision.deny();
        }
        return decide(request);
    }

    /** 仅放行当前绑定的同域授权影响计算或已授权用户页的目标保护批读。 */
    public PermissionBatchDecision authorizeBatch(PermissionBatchRequest request) {
        return new PermissionBatchDecision(request != null && configured.approve(request), false);
    }

    /** 目录精确批读使用独立的授权回调，普通关系批读不能为其授权。 */
    public PermissionBatchDecision authorizeCatalog(PermissionCatalogRequest request) {
        return new PermissionBatchDecision(request != null && configured.approveCatalog(request), false);
    }

    /** 系统角色保护只核对本次候选，成员列表读取权与本次授权互不替代。 */
    public PermissionBatchDecision authorizeMemberships(PermissionRoleMembershipRequest request) {
        return new PermissionBatchDecision(request != null && configured.approveMemberships(request), false);
    }

    /** 只在本人查证请求内使用。管理身份与动作独立取有效授权，撤销不要求完整用户读取。 */
    GrantHistoryAccess history(long actor) {
        if (actor <= 0 || operator.getTenantId() != null || !Objects.equals(operator.getUserId(), actor)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var current = eligibility.getObject();
        var system = current.effectiveRoles(GLOBAL, actor).stream()
                .filter(role -> role.enabled() && systemRole(role)).findFirst();
        return system.map(role -> new GrantHistoryAccess(configured, actor, role.id(),
                        matched(HISTORY_ACTIONS)))
                .orElseGet(() -> new GrantHistoryAccess(configured, actor, 0, Set.of()));
    }

    /** 选码与决策各自核对同一个全局身份，选码不产生任何授权。 */
    private boolean trusted(PermissionAuthorizationRequest request) {
        return !configured.readingBatch() && request != null && request.operatorId() > 0 && request.action() != null && GLOBAL.equals(request.scope())
                && request.operatorTenantId() == null && operator.getTenantId() == null
                && Objects.equals(operator.getUserId(), request.operatorId());
    }

    /** 目录启停只有系统角色分支不检查普通角色的保护条件，其他角色一律要求限定事实。 */
    private static boolean requiresRoleFact(PermissionAuthorizationRequest request) {
        return switch (request.action()) {
            case ENABLE_ROLE, DISABLE_ROLE, BIND_PERMISSION, UNBIND_PERMISSION, ASSIGN_ROLE, REVOKE_ROLE,
                    ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE -> ordinaryRole(request);
            default -> false;
        };
    }

    /** 校验原请求的目标维度。目录项已失联时绑定回调没有编码，仍由 L2 按原契约报告目标缺失。 */
    private static boolean validRoleTarget(PermissionAuthorizationRequest request) {
        if (!valid(request.roleId())) {
            return false;
        }
        return switch (request.action()) {
            case ASSIGN_ROLE, REVOKE_ROLE -> valid(request.subjectId()) && request.permissionId() == null
                    && request.affectedSubjects().size() == 1 && request.affectedSubjects().contains(request.subjectId());
            case BIND_PERMISSION, UNBIND_PERMISSION, ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE ->
                    request.subjectId() == null && valid(request.permissionId()) && request.affectedPermissions().size() <= 1;
            case ENABLE_ROLE, DISABLE_ROLE -> request.subjectId() == null && request.permissionId() == null;
            default -> false;
        };
    }

    /** 本人动作可复用，写入各阶段仍按本次真实影响、委派和确认重新判断。 */
    private PermissionDecision decide(PermissionAuthorizationRequest request) {
        if (configured.matches(request)) {
            return new PermissionDecision(true, false, false, Set.of());
        }
        boolean allowed = switch (request.action()) {
            case LIST_PERMISSIONS, READ_PERMISSION -> has(PERMISSION_READ);
            case LIST_ROLES, READ_ROLE -> has(ROLE_READ);
            case READ_ROLE_PERMISSIONS -> valid(request.roleId()) && canManage(ROLE_PERMISSIONS);
            case READ_SUBJECT_ROLES -> valid(request.subjectId()) && canManage(USER_ROLES);
            case CREATE_ROLE -> ordinaryRole(request) && canManage(ROLE_CREATE);
            case UPDATE_ROLE -> ordinaryRole(request) && canManage(ROLE_UPDATE);
            case ENABLE_ROLE -> roleChangeAllowed(request, ROLE_ENABLE);
            case DISABLE_ROLE -> roleChangeAllowed(request, ROLE_DISABLE);
            case BIND_PERMISSION, UNBIND_PERMISSION -> roleChangeAllowed(request, ROLE_PERMISSIONS);
            case ASSIGN_ROLE, REVOKE_ROLE -> (request.action() != ASSIGN_ROLE || has(USER_READ))
                    && roleChangeAllowed(request, USER_ROLES);
            case ENABLE_PERMISSION, DISABLE_PERMISSION, ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE ->
                    statusAllowed(request);
            default -> false;
        };
        if (!allowed) {
            return PermissionDecision.deny();
        }
        // 对扩大敏感权限的操作，还要精确匹配当前事务已校验的授权范围。
        if ((request.action() == ENABLE_PERMISSION || request.action() == ENABLE_PERMISSION_IN_ROLE)
                && !confirmation.matches(request)) {
            return PermissionDecision.deny();
        }
        boolean restoreSelf = request.action() == ENABLE_PERMISSION_IN_ROLE && SYSTEM_ADMIN.equals(request.roleCode())
                && request.affectedSubjects().contains(request.operatorId());
        var delegated = switch (request.action()) {
            case ASSIGN_ROLE, ENABLE_ROLE, BIND_PERMISSION, ENABLE_PERMISSION, ENABLE_PERMISSION_IN_ROLE ->
                    request.affectedPermissions();
            default -> Set.<String>of();
        };
        return new PermissionDecision(true, false, restoreSelf, delegated);
    }

    /** 逐角色恢复仅允许可启停动作的既有合法绑定，系统角色例外不能用于普通角色自授。 */
    private boolean statusAllowed(PermissionAuthorizationRequest request) {
        if (request.subjectId() != null || !valid(request.permissionId()) || request.affectedPermissions().size() != 1
                || !STATUS_MUTABLE.containsAll(request.affectedPermissions()) || !canManage(STATUS_MANAGE)) {
            return false;
        }
        var rule = policies.loadForWrite().require(request.affectedPermissions().iterator().next());
        if (request.action() == ENABLE_PERMISSION || request.action() == DISABLE_PERMISSION) {
            return request.roleId() == null && request.roleCode() == null && request.affectedSubjects().isEmpty();
        }
        if (!valid(request.roleId()) || !request.affectedSubjects().stream().allMatch(ManagementAuthorization::valid)) {
            return false;
        }
        if (SYSTEM_ADMIN.equals(request.roleCode())) {
            return request.affectedSubjects().contains(request.operatorId());
        }
        return ordinaryRole(request) && rule.delegable() && !request.affectedSubjects().contains(request.operatorId());
    }

    /** 写锁下的实际权限必须可委派。确认不能解除动作、配置、系统账户或自授权限制。 */
    private boolean roleChangeAllowed(PermissionAuthorizationRequest request, String action) {
        if (!ordinaryRole(request) || !valid(request.roleId()) || !canManage(action) || !safeSubjects(request)) {
            return false;
        }
        var snapshot = policies.loadForWrite();
        boolean sensitive = false;
        for (String code : request.affectedPermissions()) {
            var rule = snapshot.require(code);
            if (!rule.delegable()) {
                return false;
            }
            sensitive |= rule.sensitive();
        }
        return switch (request.action()) {
            case ASSIGN_ROLE, BIND_PERMISSION, ENABLE_ROLE -> !sensitive || confirmation.matches(request);
            default -> true;
        };
    }

    /** 锁内已排除系统管理绑定。保留对完整主体集合的合法性及本人冲突检查，不重入管理服务。 */
    private static boolean safeSubjects(PermissionAuthorizationRequest request) {
        return request.affectedSubjects().stream().allMatch(id -> valid(id) && id != request.operatorId());
    }

    /** 菜单只用于本次显示。此路径不作为权限码，也不能用于任何写入。 */
    public static final String MENU = "/api/auth/access-context";

    /** 本次操作者及动作，只为需要仓库范围的入口携带同一时点的个人授权。 */
    public record CatalogAccess(long actor, WarehouseScopeStore.Access warehouses, Set<String> actions) {
        /** 只有显式全仓查看资格才允许集中建档。 */
        public boolean allWarehouses() {
            return warehouses != null && warehouses.readAll();
        }
    }

    /** 普通资料仅接收本次身份与动作，不让其他动作或后来新授的范围参与原请求。 */
    public CatalogAccess catalog(String action) {
        return catalog(action, null);
    }

    /** 服务端以实际业务标识领取本次授权，不能从列表许可派生单目标许可。 */
    public CatalogAccess catalog(String action, Long target) {
        CatalogRequest.requireTarget(target);
        var approved = CatalogRequest.access(operator.requireUserId(), action);
        var access = approved != null ? approved : readCatalogAccess(action);
        if (access.warehouses() != null) {
            warehouseScopes.requireValid(access.warehouses());
            if (WAREHOUSE_CREATE.equals(action) && !access.allWarehouses()) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
        }
        return access;
    }

    /** 服务端决定用途。身份、动作、系统角色和个人范围以同一个短事务中的事实为准。 */
    public CatalogAccess readCatalogAccess(String action) {
        long actor = operator.requireUserId();
        if (MENU.equals(action)) {
            var granted = new HashSet<>(eligibility.getObject().effectivePermissions(GLOBAL, actor));
            if (granted.stream().anyMatch(CORE::contains) && !admin()) {
                granted.removeAll(CORE);
            }
            var scopes = granted.contains(WAREHOUSE_CREATE) || granted.contains(WAREHOUSE_SCOPE_MANAGE)
                    ? warehouseScopes.atDecision(actor) : null;
            return new CatalogAccess(actor, scopes, Set.copyOf(granted));
        }
        if (WAREHOUSE_READ.equals(action)) {
            var granted = warehousePermissions(Set.of(WAREHOUSE_READ, WAREHOUSE_UPDATE, WAREHOUSE_STATUS));
            return new CatalogAccess(actor, warehouseScopes.atDecision(actor), granted);
        }
        if (WAREHOUSE_CREATE.equals(action)) {
            if (!warehousePermissions(Set.of(WAREHOUSE_READ, WAREHOUSE_CREATE)).contains(WAREHOUSE_CREATE)) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
        } else {
            requireAction(action);
        }
        var scopes = WAREHOUSE_CREATE.equals(action) || WAREHOUSE_UPDATE.equals(action) || WAREHOUSE_STATUS.equals(action)
                ? warehouseScopes.atDecision(actor) : null;
        return new CatalogAccess(actor, scopes, Set.of(action));
    }

    /** 只供普通仓库业务调用，旧客户实现不支持时拒绝，不能用全量动作或菜单代判。 */
    private Set<String> warehousePermissions(Set<String> requested) {
        if (operator.getTenantId() != null) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        Set<String> granted = matched(requested);
        if (!granted.contains(WAREHOUSE_READ)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return granted;
    }

    /** 只接受限定集合内的权威结果，缺能力或错误结果须拒绝。 */
    private Set<String> matched(Set<String> requested) {
        Set<String> granted;
        try {
            granted = eligibility.getObject().matchedPermissions(GLOBAL, requested);
        } catch (UnsupportedOperationException unsupported) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE, unsupported);
        }
        if (granted == null || !requested.containsAll(granted)) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        return granted;
    }

    /** 核心操作不能只凭动作编码或只凭角色执行。 */
    public long requireAdmin(String action) {
        if (operator.getTenantId() != null || !canManage(action)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return operator.requireUserId();
    }

    /** 检查当前 GLOBAL 动作并返回可信主体。核心操作即使经此入口也必须核验管理资格。 */
    public long requireAction(String action) {
        if (CORE.contains(action)) {
            return requireAdmin(action);
        }
        if ((!QUERIES.contains(action) && !BUSINESS_WRITES.contains(action)) || !has(action)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return operator.requireUserId();
    }

    /** 系统资格和当前有效动作必须同时满足。 */
    public boolean canManage(String action) {
        return has(action) && admin();
    }

    /** 核对账户组合需要系统资格和完整的人员、角色及权限读取依据，无须仓库范围。 */
    boolean canInspectAccountImpact() {
        return operator.getTenantId() == null && admin() && selected(ACCOUNT_IMPACT).containsAll(ACCOUNT_IMPACT);
    }

    /** 仅在获准核对账户关系后追加仓库管理、查询与实际全仓范围检查。 */
    boolean canInspectWarehouseImpact(long actor) {
        prepareActions(Set.of(WAREHOUSE_SCOPE_MANAGE, WAREHOUSE_READ));
        return has(WAREHOUSE_SCOPE_MANAGE) && has(WAREHOUSE_READ) && warehouseScopes.hasAll(actor);
    }

    /** 仅当前启用的 GLOBAL 系统角色提供管理资格。 */
    private boolean admin() {
        var facts = facts();
        if (facts != null && facts.administrator != null) {
            return facts.administrator;
        }
        boolean allowed = eligibility.getObject().effectiveRoles(GLOBAL, operator.requireUserId())
                .stream().anyMatch(role -> role.enabled() && systemRole(role));
        if (facts != null) {
            facts.administrator = allowed;
        }
        return allowed;
    }

    /** 故障向调用方传播，不折算为无权限。 */
    public boolean has(String action) {
        if (operator.getTenantId() != null) {
            return false;
        }
        var facts = facts();
        return facts == null ? eligibility.getObject().hasPermission(GLOBAL, action)
                : facts.actions.computeIfAbsent(action, code -> eligibility.getObject().hasPermission(GLOBAL, code));
    }

    /** 目标保护看全部已配置关系，恢复影响只取启用角色及启用权限，二者共用本次读取。 */
    record TargetRoles(Protection protection, List<PermissionRole> roles, Map<Long, List<PermissionDefinition>> definitions) {
        /** 仅在允许披露恢复影响后调用。 */
        Set<String> enabledCodes() {
            var active = new TreeSet<String>();
            for (var role : roles) {
                if (role.enabled()) {
                    definitions.get(role.id()).stream().filter(PermissionDefinition::enabled)
                            .forEach(item -> active.add(item.code()));
                }
            }
            return active;
        }
    }

    /** 所有管理写都排除本人和系统目标，普通管理员还须排除敏感目标。 */
    private boolean manageable(long actor, long target) {
        return actor != target && targetRoles(target, policies.load()).protection().permits(admin());
    }

    /** 已有恢复动作时仍须核对实际目标，不能因预览不披露明细而绕过保护。 */
    TargetRoles restorable(long actor, long target) {
        if (target <= 0) {
            throw new CoreException(UserErrorCode.INVALID_SUBJECT);
        }
        if (actor == target) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var access = targetRoles(target, policies.load());
        if (!access.protection().permits(admin())) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return access;
    }

    /** 系统角色无论启停均禁止普通管理，命中后不再读取其配置明细。 */
    private TargetRoles targetRoles(long target, PermissionPolicies.Snapshot snapshot) {
        var roles = configured.rolesOf(target);
        if (roles.stream().anyMatch(ManagementAuthorization::systemRole)) {
            return new TargetRoles(Protection.SYSTEM, roles, Map.of());
        }
        var definitions = configured.permissionsOf(roles);
        boolean sensitive = definitions.values().stream().anyMatch(items -> hasSensitive(items, snapshot));
        return new TargetRoles(sensitive ? Protection.SENSITIVE : Protection.ORDINARY, roles, definitions);
    }

    /** 启停不改变配置保护。页面按角色复用本次判定，单条办理每次独立取数。 */
    private static Protection protection(List<PermissionRole> roles, LongPredicate sensitive) {
        if (roles.stream().anyMatch(ManagementAuthorization::systemRole)) {
            return Protection.SYSTEM;
        }
        return roles.stream().anyMatch(role -> sensitive.test(role.id()))
                ? Protection.SENSITIVE : Protection.ORDINARY;
    }

    /** 停用角色和停用权限的敏感配置同样有效。 */
    private static boolean hasSensitive(List<PermissionDefinition> permissions, PermissionPolicies.Snapshot snapshot) {
        return permissions.stream().anyMatch(permission -> snapshot.require(permission.code()).sensitive());
    }

    /** 仅限本次判断，不持久化目标等级。 */
    private enum Protection {
        SYSTEM, SENSITIVE, ORDINARY;

        /** 管理员可以操作其他敏感账户，系统账户始终拒绝。 */
        boolean permits(boolean admin) {
            return this == ORDINARY || (admin && this == SENSITIVE);
        }
    }

    /** 未找到角色时编码为空，不能据此放行。 */
    private static boolean ordinaryRole(PermissionAuthorizationRequest request) {
        return request.roleCode() != null && !request.roleCode().isBlank() && !SYSTEM_ADMIN.equals(request.roleCode());
    }

    /** 目标保护按已保存关系识别系统角色。 */
    static boolean systemRole(PermissionRole role) {
        return GLOBAL.equals(role.scope()) && SYSTEM_ADMIN.equals(role.code());
    }

    /** 目标标识遵守 L2 正数契约。 */
    private static boolean valid(Long id) {
        return id != null && id > 0;
    }
}
