package com.platform.reference.iam.authorization;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

import com.fasterxml.jackson.databind.annotation.JsonSerialize;
import com.fasterxml.jackson.databind.ser.std.ToStringSerializer;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.dto.AccountEligibility;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 单实例请求锁内生成风险提示或重新计算提交范围。只读公开关系，授权和状态写入仍由 Permission 执行。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class GrantService {
    /** 只在新办理核对的元数据中声明，历史预览形状和仓库范围自身摘要不变。 */
    public static final String FINGERPRINT_VERSION = GrantFingerprint.VERSION;
    private final ManagementAuthorization authorization;
    private final PermissionManagementService management;
    private final UserManagementService users;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final GrantConfirmation confirmation;
    private final WarehouseScopeStore warehouseScopes;

    /** 预览与写入不共享历史查询结果。 */
    GrantService(ManagementAuthorization authorization, PermissionManagementService management, UserManagementService users,
                 ConfiguredPermissions configured, PermissionPolicies policies, GrantConfirmation confirmation,
                 WarehouseScopeStore warehouseScopes) {
        this.authorization = authorization;
        this.management = management;
        this.users = users;
        this.configured = configured;
        this.policies = policies;
        this.confirmation = confirmation;
        this.warehouseScopes = warehouseScopes;
    }

    /** 由四类固定路由创建，未涉及的账户、角色或权限维度为空。 */
    public record Target(PermissionAction action, Long subject, Long role, Long permission) {}

    /** 普通确认、空角色风险提示、明确勾选、批量文字确认。 */
    public enum Kind { NONE, NOTICE, CHECK, TEXT }

    /** 停用仅影响生效状态，实际解除配置才可能降低持有人的保护。 */
    public enum Direction { GRANT, REMOVE, SUSPEND, RESTORE }

    /**
     * 本次操作涉及的账户能力。未获核对资格时不披露编码和敏感性，空列表不能解释成无影响。
     * 核实只指本次配置，不能推断某人合并其他角色后的最终权限。标识仅回显路由中的对象。
     */
    public record AccountImpact(Direction direction, boolean verified, List<String> codes, boolean protectionMayDecrease,
                                @JsonSerialize(using = ToStringSerializer.class) Long subjectId,
                                @JsonSerialize(using = ToStringSerializer.class) Long roleId,
                                @JsonSerialize(using = ToStringSerializer.class) Long permissionId) {}

    /** 授权对象、敏感编码、关联账户数及新增有效权限人数。普通确认无摘要，成员身份不下发。 */
    public record Preview(String label, List<String> sensitive, List<String> descriptions,
                          long accounts, long effective,
                          Kind kind, String fingerprint, String warehouseImpact, AccountImpact accountImpact) {}

    /** 固定一次写事务的精确委派编码与每个相关角色的成员摘要。 */
    record Scope(long actor, Target target, Set<String> codes, Map<Long, String> members, Preview preview) {}

    /** 已有身份和实际动作资格才可预览；不产生可代替授权的凭证。 */
    public Preview preview(Target target) {
        return inspect(target).preview();
    }

    /** 撤销和恢复仅提供核对依据，原写入口仍须在办理时独立复核。 */
    public record Review(String warehouseImpact, AccountImpact accountImpact) {}

    /** 直接从已核实的配置编码提取本次影响，不按名称、敏感性或查询后缀猜测，不增加成员扫描。 */
    private AccountImpact accountImpact(Target target, boolean verified, Set<String> involved) {
        var direction = switch (target.action()) {
            case ASSIGN_ROLE, BIND_PERMISSION -> Direction.GRANT;
            case ENABLE_ROLE, ENABLE_PERMISSION -> Direction.RESTORE;
            case DISABLE_ROLE, DISABLE_PERMISSION -> Direction.SUSPEND;
            case REVOKE_ROLE, UNBIND_PERMISSION -> Direction.REMOVE;
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        };
        boolean lowerProtection = false;
        if (verified && direction == Direction.REMOVE && !involved.isEmpty()) {
            var snapshot = policies.load();
            lowerProtection = involved.stream().anyMatch(code -> snapshot.require(code).sensitive());
        }
        return new AccountImpact(direction, verified, verified ? accountCodes(involved) : List.of(), lowerProtection,
                target.subject(), target.role(), target.permission());
    }

    /** 仅这三项资格影响全局目录、完整资料和管理编辑的组合。 */
    private static List<String> accountCodes(Set<String> involved) {
        return List.of(USER_DIRECTORY_READ, USER_READ, USER_UPDATE).stream().filter(involved::contains).toList();
    }

    /** 按原操作资格及完整读取资格核对停用、解绑或移除角色，不用客户端勾选状态推算。 */
    public Review removal(Target target) {
        long actor = authorization.requireAdmin(switch (target.action()) {
            case REVOKE_ROLE -> USER_ROLES;
            case UNBIND_PERMISSION -> ROLE_PERMISSIONS;
            case DISABLE_ROLE -> ROLE_DISABLE;
            case DISABLE_PERMISSION -> STATUS_MANAGE;
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        });
        if (!authorization.canInspectAccountImpact()) {
            return unverifiedRemoval(target);
        }
        // 只有全局停用按目录定义核对。解绑必须以该角色实际持有的配置为准，含停用项。
        var permission = target.action() == DISABLE_PERMISSION ? configured.definition(target.permission()) : null;
        var definitions = new HashMap<Long, List<PermissionDefinition>>();
        var roles = affectedRoles(target, permission, definitions);
        List<PermissionRole> held = List.of();
        if (target.action() == REVOKE_ROLE) {
            held = configured.rolesOf(target.subject());
            rejectProtected(actor, target.subject(), held);
            if (held.stream().noneMatch(role -> role.id() == target.role())) {
                return unverifiedRemoval(target);
            }
        }
        Set<String> involved;
        if (target.action() == UNBIND_PERMISSION) {
            var binding = configured.permissionsOf(target.role()).stream()
                    .filter(item -> item.id() == target.permission()).findFirst();
            if (binding.isEmpty()) {
                return unverifiedRemoval(target);
            }
            involved = Set.of(binding.get().code());
        } else {
            involved = permission == null
                    ? Set.copyOf(configured.permissionsOf(target.role()).stream().map(PermissionDefinition::code).toList())
                    : Set.of(permission.code());
        }
        var accounts = accountImpact(target, true, involved);
        if (!authorization.canInspectWarehouseImpact(actor)) {
            return new Review(WarehouseGrantImpact.UNKNOWN, accounts);
        }
        if (!WarehouseGrantImpact.relevant(involved)) {
            return new Review(null, accounts);
        }
        var impact = new Impact(roles, definitions, null, involved, Set.of());
        if (target.action() == REVOKE_ROLE) {
            var user = users.findById(target.subject()).orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
            impact.individual(user, held, Set.of(), target);
        } else if (!roles.isEmpty()) {
            impact.scan(actor, target, Set.of());
        }
        return new Review(impact.warehouse.describe(target.action()), accounts);
    }

    /** 关系已变化或无权核对时不披露该配置，也不推断保护将降低。 */
    private Review unverifiedRemoval(Target target) {
        return new Review(WarehouseGrantImpact.UNKNOWN, accountImpact(target, false, Set.of()));
    }

    /** 普通账户恢复按独立的人事动作授权。读取不完整时不推断账户当前配置。 */
    public Review restore(long subject) {
        authorization.requireUserAction(UserAction.RESTORE, subject);
        long actor = authorization.requireAction(USER_RESTORE);
        if (!authorization.canInspectAccountImpact()) {
            return new Review(WarehouseGrantImpact.UNKNOWN,
                    new AccountImpact(Direction.RESTORE, false, List.of(), false, subject, null, null));
        }
        var user = users.findById(subject).orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
        var held = configured.rolesOf(subject);
        rejectProtected(actor, user.userId(), held);
        var enabled = new TreeSet<String>();
        for (var role : held) {
            if (role.enabled()) {
                configured.permissionsOf(role.id()).stream().filter(PermissionDefinition::enabled)
                        .forEach(item -> enabled.add(item.code()));
            }
        }
        var accounts = new AccountImpact(Direction.RESTORE, true, accountCodes(enabled), false, subject, null, null);
        if (!authorization.canInspectWarehouseImpact(actor)) {
            return new Review(WarehouseGrantImpact.UNKNOWN, accounts);
        }
        if (!WarehouseGrantImpact.relevant(enabled)) {
            return new Review(null, accounts);
        }
        var impact = new WarehouseGrantImpact(enabled);
        impact.include(warehouseScopes.revision(subject),
                user.status() == AccountStatus.NORMAL ? enabled : Set.of(), enabled);
        return new Review(impact.describe(), accounts);
    }

    /**
     * 只由唯一受理者同步调用。反向已在锁定操作行的事务中，正向先复算，再由确认服务开启同源事务。
     * 关系返回实际是否变化，状态仅确认保存的对象和方向。状态异常必须在提交前抛出。
     */
    boolean execute(Target target, String fingerprint, String answer) {
        if (!GrantResource.expected(target.action())) {
            return switch (target.action()) {
                case UNBIND_PERMISSION -> management.unbindPermission(GLOBAL, target.role(), target.permission());
                case REVOKE_ROLE -> management.revokeRole(GLOBAL, target.subject(), target.role());
                case DISABLE_ROLE -> roleStatus(target.role(), false);
                case DISABLE_PERMISSION -> permissionStatus(target.permission(), false);
                default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
            };
        }
        var scope = inspect(target);
        return confirmation.execute(scope, fingerprint, answer, () -> switch (target.action()) {
            case ASSIGN_ROLE -> management.assignRole(GLOBAL, target.subject(), target.role());
            case BIND_PERMISSION -> management.bindPermission(GLOBAL, target.role(), target.permission());
            case ENABLE_ROLE -> roleStatus(target.role(), true);
            case ENABLE_PERMISSION -> permissionStatus(target.permission(), true);
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        });
    }

    /** 使用写内返回对象核验，不在提交后再读可能变化的配置。 */
    private boolean roleStatus(long id, boolean enabled) {
        var saved = management.setRoleEnabled(GLOBAL, id, enabled);
        if (saved.id() != id || saved.enabled() != enabled) {
            throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        }
        return true;
    }

    /** 目录项状态保存也要核对原目标，不将停用返回的 false 当作关系未变化。 */
    private boolean permissionStatus(long id, boolean enabled) {
        var saved = management.setPermissionEnabled(id, enabled);
        if (saved.id() != id || saved.enabled() != enabled) {
            throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        }
        return true;
    }

    /** 预览前先检查管理资格。权限恢复遍历实际关联角色，其他操作只涉及一个角色。 */
    private Scope inspect(Target target) {
        long actor = authorization.requireAdmin(switch (target.action()) {
            case ASSIGN_ROLE -> USER_ROLES;
            case BIND_PERMISSION -> ROLE_PERMISSIONS;
            case ENABLE_ROLE -> ROLE_ENABLE;
            case ENABLE_PERMISSION -> STATUS_MANAGE;
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        });
        if (target.action() == ASSIGN_ROLE) {
            // 个人授予必须能核对实际账户。独立读取和撤销角色关系仍各自授权。
            authorization.requireAction(USER_READ);
        }
        var snapshot = policies.load();
        var definitions = new HashMap<Long, List<PermissionDefinition>>();
        var permission = target.permission() == null ? null : configured.definition(target.permission());
        var roles = affectedRoles(target, permission, definitions);
        var descriptions = new TreeMap<String, String>();
        var configuredCodes = new TreeSet<String>();
        var enabledCodes = new TreeSet<String>();
        for (var role : roles.values()) {
            for (var item : definitions.get(role.id())) {
                descriptions.put(item.code(), describe(item));
                configuredCodes.add(item.code());
                if (item.enabled()) {
                    enabledCodes.add(item.code());
                }
            }
        }
        Set<String> codes = permission == null ? Set.copyOf(configuredCodes) : Set.of(permission.code());
        if (permission != null) {
            descriptions.put(permission.code(), describe(permission));
        }
        var sensitive = new TreeSet<String>();
        for (String code : codes) {
            var rule = snapshot.require(code);
            if (!rule.delegable() && (target.action() != ENABLE_PERMISSION
                    || roles.values().stream().anyMatch(role -> !ManagementAuthorization.systemRole(role)))) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
            if (rule.sensitive()) {
                sensitive.add(code);
            }
        }
        String label = permission == null ? "" : permission.name() + "（" + permission.code() + "）";
        if (target.role() != null) {
            var role = roles.get(target.role());
            label = role.name() + "（" + role.code() + "）" + (role.enabled() ? "" : " · 已停用")
                    + (permission == null ? "" : " → " + label);
        }
        boolean relevant = WarehouseGrantImpact.relevant(codes);
        boolean verified = authorization.canInspectAccountImpact();
        var accounts = accountImpact(target, verified, codes);
        boolean disclose = relevant && verified && authorization.canInspectWarehouseImpact(actor);
        boolean scan = target.action() != ASSIGN_ROLE && (!sensitive.isEmpty() || disclose) && !roles.isEmpty();
        var fingerprint = new GrantFingerprint(actor, target, permission, roles, definitions, snapshot, codes, scan);
        var impact = new Impact(roles, definitions, fingerprint, disclose ? codes : Set.of(), sensitive);
        Kind kind = Kind.NONE;
        if (target.action() == ASSIGN_ROLE) {
            var user = users.findById(target.subject()).orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
            var held = configured.rolesOf(user.userId());
            rejectProtected(actor, user.userId(), held);
            if (user.status() != AccountStatus.NORMAL) {
                throw new PolicyConflict("账户已停用，无法授予角色。");
            }
            label = user.username() + "（" + user.profile().nickname() + "） → " + label;
            if (!sensitive.isEmpty() || disclose) {
                impact.individual(user, held, roles.get(target.role()).enabled() ? enabledCodes : Set.of(), target);
                kind = sensitive.isEmpty() ? Kind.NONE : Kind.CHECK;
            }
        } else if (!sensitive.isEmpty() || disclose) {
            if (target.action() == ENABLE_ROLE) {
                if (roles.get(target.role()).enabled()) {
                    enabledCodes.clear();
                }
            } else {
                enabledCodes.clear();
                if (target.action() == ENABLE_PERMISSION || permission.enabled()) {
                    enabledCodes.add(permission.code());
                }
            }
            if (!roles.isEmpty()) {
                impact.scan(actor, target, enabledCodes);
            }
            if (!sensitive.isEmpty() && target.action() == BIND_PERMISSION) {
                kind = impact.accounts == 0 ? Kind.NOTICE : Kind.TEXT;
            } else if (!sensitive.isEmpty() && impact.effective > 0) {
                kind = Kind.CHECK;
            }
        }
        var details = sensitive.stream().map(descriptions::get).toList();
        String warehouseImpact = disclose ? impact.warehouse.describe(target.action()) : null;
        if (relevant && !disclose) {
            warehouseImpact = WarehouseGrantImpact.UNKNOWN;
        }
        var ordered = List.copyOf(sensitive);
        String hash = fingerprint.finish(label, kind, ordered, details, disclose, accounts, impact.accounts, impact.effective);
        var preview = new Preview(label, ordered, details, impact.accounts, impact.effective, kind, hash, warehouseImpact, accounts);
        return new Scope(actor, target, codes, fingerprint.members(), preview);
    }

    /** 保留真实目录名称，标明当前停用配置，便于核对暂未生效的保护项。 */
    private static String describe(PermissionDefinition item) {
        return item.name() + "（" + item.code() + "）" + (item.enabled() ? "" : " · 当前停用");
    }

    /** 确定受影响角色，目录启停按原角色分页收集 P2，同一批定义不重复取得。 */
    private Map<Long, PermissionRole> affectedRoles(Target target, PermissionDefinition permission,
                                                    Map<Long, List<PermissionDefinition>> definitions) {
        var roles = new TreeMap<Long, PermissionRole>();
        if (target.action() == ENABLE_PERMISSION || target.action() == DISABLE_PERMISSION) {
            if (!STATUS_MUTABLE.contains(permission.code())) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
            if (!permission.enabled() || target.action() == DISABLE_PERMISSION) {
                collectRoles(target, permission, roles, definitions);
            }
        } else {
            var role = management.role(GLOBAL, target.role())
                    .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
            if (role.id() != target.role() || !GLOBAL.equals(role.scope()) || ManagementAuthorization.systemRole(role)) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
            roles.put(role.id(), role);
            if (GrantResource.expected(target.action())) {
                definitions.putAll(readDefinitions(target, List.of(role.id())));
            }
        }
        return roles;
    }

    /** 每页只按本页角色查配置，包含已停用角色。页内和跨页重复均不能作为进度。 */
    private void collectRoles(Target target, PermissionDefinition permission, Map<Long, PermissionRole> roles,
                              Map<Long, List<PermissionDefinition>> definitions) {
        var seen = new HashSet<Long>();
        // 目录只保存每种定义的一份说明。跨页看到同一权限的不同版本时不能合并。
        var catalog = new HashMap<Long, PermissionDefinition>();
        long total = -1;
        for (int page = 1; ; page++) {
            var result = configured.roles(new PageRequest(page, 20));
            if (page == 1) {
                total = result.totalItems();
            }
            if (result.totalItems() != total || result.items().size() > 20) {
                throw GrantMembers.invalid();
            }
            for (var role : result.items()) {
                if (!GLOBAL.equals(role.scope()) || role.id() <= 0 || !seen.add(role.id())) {
                    throw GrantMembers.invalid();
                }
            }
            if (!result.items().isEmpty()) {
                var ids = result.items().stream().map(PermissionRole::id).sorted().toList();
                var configuredByRole = readDefinitions(target, ids);
                for (var role : result.items()) {
                    var items = configuredByRole.get(role.id());
                    if (items.stream().anyMatch(item -> item.id() == permission.id())) {
                        roles.put(role.id(), role);
                        definitions.put(role.id(), items.stream().map(item -> {
                            var known = catalog.computeIfAbsent(item.id(), ignored -> item);
                            if (!known.equals(item) || item.id() == permission.id() && !permission.equals(item)) {
                                throw GrantMembers.invalid();
                            }
                            return known;
                        }).toList());
                    }
                }
            }
            if (seen.size() == total) {
                return;
            }
            if (seen.size() > total || result.items().isEmpty()) {
                throw GrantMembers.invalid();
            }
        }
    }

    /** 只接受已授权批次的全部键及有序关系，空列表与漏键不同。 */
    private Map<Long, List<PermissionDefinition>> readDefinitions(Target target, List<Long> ids) {
        var result = configured.definitions(target, ids);
        if (!ids.equals(List.copyOf(result.keySet()))) {
            throw GrantMembers.invalid();
        }
        for (var items : result.values()) {
            long last = 0;
            for (var item : items) {
                if (item.id() <= last) {
                    throw GrantMembers.invalid();
                }
                last = item.id();
            }
        }
        return result;
    }

    /** 不为普通角色提供自授或影响系统账户的确认入口。 */
    private static void rejectProtected(long actor, long subject, List<PermissionRole> held) {
        if (actor == subject || held.stream().anyMatch(ManagementAuthorization::systemRole)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** 影响复算只持有目标角色的已授权定义和当前成员批次，来源按角色并集取得。 */
    private final class Impact {
        private final Map<Long, PermissionRole> roles;
        private final Map<Long, List<PermissionDefinition>> definitions;
        private final GrantFingerprint fingerprint;
        private final WarehouseGrantImpact warehouse;
        private final Set<String> sensitive;
        // 单次复算至多额外复用一个 P2 批次的配置，超预算只停止留存，不影响完整读取。
        private final Map<Long, List<PermissionDefinition>> reusable = new HashMap<>();
        private int retainedRows;
        private long accounts;
        private long effective;

        /** 可选收权影响不产生授权摘要，任何必要事实错误均直接中止。 */
        Impact(Map<Long, PermissionRole> roles, Map<Long, List<PermissionDefinition>> definitions,
               GrantFingerprint fingerprint, Set<String> reportedCodes, Set<String> sensitive) {
            this.warehouse = reportedCodes.isEmpty() ? null : new WarehouseGrantImpact(reportedCodes);
            this.sensitive = sensitive;
            this.roles = roles;
            this.definitions = definitions;
            this.fingerprint = fingerprint;
        }

        /** 空角色也先验 LIST。只在原先确需扫描的路径进入，独立收权不调用此方法。 */
        void scan(long actor, Target target, Set<String> enabledCodes) {
            var empty = users.accountEligibilities(List.of());
            if (empty == null || !empty.isEmpty()) {
                throw GrantMembers.invalid();
            }
            new GrantMembers(configured, target, GrantMembers.BATCH).scan(roles.keySet(),
                    related -> batch(actor, target, enabledCodes, related));
        }

        /** 本批每个主体一个累加器。只在原有增量分支核对其他来源，集合不跨批保留。 */
        private final class Person {
            private final AccountEligibility user;
            private final List<Long> related;
            private final Set<String> enabled;
            private final Set<String> before = new TreeSet<>();
            private final Set<String> after = new TreeSet<>();

            /** 角色重复归属已在入口核实，个人授予按原规则不附带角色列表。 */
            Person(AccountEligibility user, List<Long> related, Set<String> enabled) {
                this.user = user;
                this.related = related;
                this.enabled = enabled;
            }

            /** 未进入此分支的增量按缺省编码，不能与已经核实但没有新增混同。 */
            boolean computesChange() {
                return user.status() == AccountStatus.NORMAL && (warehouse != null || !enabled.isEmpty());
            }
        }

        /** 独立核 P1 与反查的精确归属。停用者仍保留版本和完整的仓库范围修订。 */
        private void batch(long actor, Target target, Set<String> enabledCodes, Map<Long, List<Long>> related) {
            var ids = List.copyOf(related.keySet());
            var holdings = configured.holdings(target, ids);
            var qualifications = users.accountEligibilities(ids);
            if (!ids.equals(List.copyOf(holdings.keySet())) || qualifications == null
                    || !ids.equals(List.copyOf(qualifications.keySet()))) {
                throw GrantMembers.invalid();
            }
            var people = new ArrayList<Person>();
            for (long id : ids) {
                var account = qualifications.get(id);
                if (account == null || account.isEmpty() || account.get().userId() != id
                        || account.get().status() == null || account.get().eligibilityVersion() <= 0) {
                    throw GrantMembers.invalid();
                }
                boolean active = active(actor, id, target, holdings.get(id), related.get(id));
                people.add(new Person(account.get(), related.get(id), active ? enabledCodes : Set.of()));
            }
            var revisions = warehouseScopes.revisions(ids);
            combine(target, people, holdings);
            for (var person : people) {
                include(person, target, revisions.get(person.user.userId()));
            }
        }

        /** 系统角色特例仅限该来源。同时关联普通角色仍须拒绝本人或受保护主体。 */
        private boolean active(long actor, long id, Target target, List<PermissionRole> held, List<Long> expected) {
            var membership = new ArrayList<Long>();
            boolean active = false;
            boolean ordinary = false;
            long last = 0;
            for (var role : held) {
                if (role.id() <= last || !GLOBAL.equals(role.scope())) {
                    throw GrantMembers.invalid();
                }
                last = role.id();
                if (roles.containsKey(role.id())) {
                    if (!role.equals(roles.get(role.id()))) {
                        throw GrantMembers.invalid();
                    }
                    membership.add(role.id());
                    ordinary |= !ManagementAuthorization.systemRole(role);
                    active |= role.enabled() || target.action() == ENABLE_ROLE;
                }
            }
            if (!membership.equals(expected)) {
                throw GrantMembers.invalid();
            }
            if (ordinary) {
                rejectProtected(actor, id, held);
            }
            return active;
        }

        /** 单人授予及可选移除仍使用原账户详情授权，不增加 LIST 或角色成员扫描。 */
        void individual(UserAccount account, List<PermissionRole> held, Set<String> enabled, Target target) {
            var user = new AccountEligibility(account.userId(), account.status(), account.eligibilityVersion());
            var person = new Person(user, List.of(), enabled);
            combine(target, List.of(person), Map.of(user.userId(), held));
            include(person, target, warehouseScopes.revision(user.userId()));
        }

        /** 按来源把启用编码归给每名主体。每批额外 P2 读完即归并，不累计多批权限明细。 */
        private void combine(Target target, List<Person> people, Map<Long, List<PermissionRole>> holdings) {
            var byRole = new TreeMap<Long, List<Person>>();
            for (var person : people) {
                if (person.computesChange()) {
                    for (var role : holdings.get(person.user.userId())) {
                        if (role.enabled()) {
                            byRole.computeIfAbsent(role.id(), key -> new ArrayList<>()).add(person);
                        }
                    }
                }
            }
            var missing = new ArrayList<Long>();
            byRole.forEach((id, recipients) -> {
                var known = definitions.getOrDefault(id, reusable.get(id));
                if (known == null) {
                    missing.add(id);
                } else {
                    apply(target, id, recipients, known);
                }
            });
            for (int start = 0; start < missing.size(); start += GrantMembers.BATCH) {
                var part = missing.subList(start, Math.min(start + GrantMembers.BATCH, missing.size()));
                readDefinitions(target, part).forEach((id, items) -> {
                    apply(target, id, byRole.get(id), items);
                    if (reusable.size() < GrantMembers.BATCH && retainedRows + items.size() <= GrantMembers.MAX_RELATIONS) {
                        reusable.put(id, items);
                        retainedRows += items.size();
                    }
                });
            }
        }

        /** 停用定义不计入有效来源，解除关系仅扣除该来源，其他角色仍可提供同一编码。 */
        private void apply(Target target, long role, List<Person> recipients, List<PermissionDefinition> items) {
            for (var item : items) {
                if (item.enabled()) {
                    boolean retain = !removing(target, role, item.id());
                    for (var person : recipients) {
                        person.before.add(item.code());
                        if (retain) {
                            person.after.add(item.code());
                        }
                    }
                }
            }
        }

        /** 先合并各来源再判断是否新增，恢复角色在记入全部增量后按敏感交集计数。 */
        private void include(Person person, Target target, WarehouseScopeStore.Revision revision) {
            accounts++;
            Set<String> added = null;
            if (person.computesChange()) {
                person.after.addAll(person.enabled);
                added = new TreeSet<>(person.enabled);
                added.removeAll(person.before);
                if (!added.isEmpty() && (target.action() != ENABLE_ROLE || added.stream().anyMatch(sensitive::contains))) {
                    effective++;
                }
            }
            if (fingerprint != null) {
                var user = person.user;
                fingerprint.person(user.userId(), person.related, user.status(), user.eligibilityVersion(), revision, added,
                        warehouse == null ? null : person.before, warehouse == null ? null : person.after);
            }
            if (warehouse != null) {
                warehouse.include(revision, person.before, person.after);
            }
        }

        /** 目录停用影响所有角色，解绑和角色撤销只影响指定来源。 */
        private boolean removing(Target target, long role, long permission) {
            return switch (target.action()) {
                case DISABLE_PERMISSION -> target.permission() == permission;
                case DISABLE_ROLE, REVOKE_ROLE -> target.role() == role;
                case UNBIND_PERMISSION -> target.role() == role && target.permission() == permission;
                default -> false;
            };
        }
    }

    /** 仅保留仓库范围自身的既有指纹，不用于新版账户授权确认。 */
    static final class Digest {
        private final MessageDigest digest;

        /** Java 17 必须支持 SHA-256。 */
        Digest() {
            try {
                digest = MessageDigest.getInstance("SHA-256");
            } catch (NoSuchAlgorithmException failure) {
                throw new IllegalStateException(failure);
            }
        }

        /** 编码集合由调用方按稳定顺序提供。 */
        void add(Object value) {
            var text = value.toString();
            digest.update((text.length() + ":" + text).getBytes(StandardCharsets.UTF_8));
        }

        /** 只在全部事实收齐后调用一次。 */
        String finish() {
            return HexFormat.of().formatHex(digest.digest());
        }
    }
}
