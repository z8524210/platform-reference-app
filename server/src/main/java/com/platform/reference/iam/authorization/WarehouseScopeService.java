package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.TreeSet;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.databind.annotation.JsonSerialize;
import com.fasterxml.jackson.databind.ser.std.ToStringSerializer;
import com.platform.capability.audit.api.service.AuditRecorderService;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.BusinessEvents;
import com.platform.reference.administration.CatalogInput;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 用户管理的仓库授权。仅准许具有显式全仓资格的系统管理员变更其他非系统账户。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class WarehouseScopeService {
    /** 两套指定范围合计最多 100 条物理关系，审计按每组 24 条无损分片。 */
    static final int MAX_SPECIFIED = 100;
    private final ManagementAuthorization authorization;
    private final UserManagementService users;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final WarehouseScopeStore store;
    private final WarehouseAuditAuthorizationExtServiceImpl auditPolicy;
    private final AuditRecorderService recorder;
    private final TransactionTemplate transaction;

    /** 同一个主库事务承载主表、明细与 Audit SUCCESS。 */
    WarehouseScopeService(ManagementAuthorization authorization,
                          UserManagementService users, ConfiguredPermissions configured, PermissionPolicies policies,
                          WarehouseScopeStore store, WarehouseAuditAuthorizationExtServiceImpl auditPolicy,
                          AuditRecorderService recorder, PlatformTransactionManager manager) {
        this.authorization = authorization;
        this.users = users;
        this.configured = configured;
        this.policies = policies;
        this.store = store;
        this.auditPolicy = auditPolicy;
        this.recorder = recorder;
        this.transaction = new TransactionTemplate(manager);
    }

    /** NONE 无范围，SPECIFIED 固定集合，ALL 显式包含未来仓库。 */
    public enum Mode {
        NONE, SPECIFIED, ALL;

        /** 仅接受明确的名称，防止数值按枚举位置被解释为全仓。 */
        @JsonCreator(mode = JsonCreator.Mode.DELEGATING)
        public static Mode parse(String value) {
            return valueOf(value);
        }
    }

    /** 回显已选仓库，避免跨页丢失选择及逐仓读取。 */
    public record Choice(String id, String code, String name) {}

    /** 两个维度使用相同的显式模式，固定集合始终按数值 ID 升序传输。 */
    public record Range(Mode mode, List<String> warehouseIds) {
        /** 对每一维独立取差集。固定全选改为包含未来仓库也属于扩权。 */
        boolean expands(Range previous) {
            return previous.mode != Mode.ALL && (mode == Mode.ALL || !previous.warehouseIds.containsAll(warehouseIds));
        }

        /** 先拒绝重复、超量和非法标识，再建立不可变快照。 */
        static Range canonical(Range range) {
            if (range == null) {
                throw new CoreException(PermissionErrorCode.INVALID_INPUT);
            }
            return new Range(range.mode, normalize(range.mode, range.warehouseIds).stream().map(String::valueOf).toList());
        }
    }

    /** 单次资源决定。两套范围仅有一个版本，物理明细取查看指定集或全仓查看下的维护指定集。 */
    record Ranges(Range read, Range write) {
        /** 不允许维护查看范围以外的仓库。 */
        static Ranges checked(Range read, Range write) {
            var ranges = new Ranges(Range.canonical(read), Range.canonical(write));
            if (ranges.write.expands(ranges.read)) {
                throw new CoreException(PermissionErrorCode.INVALID_INPUT);
            }
            return ranges;
        }

        /** 在包含条件成立时，这一组合最多 100 行，ALL 从不物化成当前目录。 */
        List<String> physicalIds() {
            return read.mode == Mode.SPECIFIED ? read.warehouseIds : write.warehouseIds;
        }
    }

    /** 只回显实际指定的仓库。大整数版本用十进制字符串，缺记录为零。 */
    public record View(Range read, Range write, @JsonSerialize(using = ToStringSerializer.class) long version,
                       List<Choice> warehouses) {
        /** 对比两个维度，避免把编码方式变化误作操作范围变化。 */
        Ranges ranges() {
            return new Ranges(read, write);
        }
    }

    /** 建档前后值只表示授权条件，仍须选择有效组织。无相应核对资格时不披露目标的实际动作。 */
    public record Preview(boolean changed, boolean requiresCheck, List<String> sensitive, String fingerprint,
                          Boolean creationBefore, Boolean creationAfter) {}

    /** 本次授权判断的权威事实，不对外提供完整角色和资格快照。 */
    private record Target(long actor, UserAccount account, List<PermissionRole> roles, View before) {}

    /** 风险和建档动作分别按全部绑定和当前有效绑定计算。 */
    private record Risk(List<String> sensitive, boolean creationActions) {}

    /** 规范化后的同一份变更供持久化和成功审计共用。 */
    record Change(long actor, long subject, View before, Ranges after, Preview preview) {}

    /** 加载受保护的目标配置，不允许通过此接口读取本人或系统账户。 */
    public View get(long subject) {
        return target(subject, false).before();
    }

    /** 预览与保存执行相同的资格、版本、范围和风险计算。 */
    public Preview preview(long subject, Range read, Range write, long version) {
        return inspect(subject, read, write, version).preview();
    }

    /** 在单实例独占请求内重新计算授权影响。无变化不增版本，不写流水；审计失败必须抛出。 */
    public boolean save(long subject, Range read, Range write, long version, String fingerprint, Boolean confirmed) {
        var change = inspect(subject, read, write, version);
        var preview = change.preview();
        if (!preview.fingerprint().equals(fingerprint) || !Objects.equals(preview.requiresCheck(), confirmed)) {
            BusinessEvents.record("warehouse-scope", "save", "confirmation-mismatch");
            throw new PolicyConflict("授权影响已变化或风险确认不匹配，请核对后重新确认。");
        }
        if (!preview.changed()) {
            return false;
        }
        transaction.executeWithoutResult(status -> {
            store.lockDelegation(change.actor());
            store.replace(change);
            auditPolicy.append(recorder, change);
            BusinessEvents.afterCommit("warehouse-scope", "replace", subject);
        });
        return true;
    }

    /** 读取配置不需要查看配置风险。预览和保存才同时判断角色、权限及完整目录的披露条件。 */
    private Target target(long subject, boolean assess) {
        authorization.prepareActions(assess
                ? Set.of(WAREHOUSE_SCOPE_MANAGE, USER_READ, WAREHOUSE_READ,
                        USER_ROLES, ROLE_PERMISSIONS, ROLE_READ, PERMISSION_READ)
                : Set.of(WAREHOUSE_SCOPE_MANAGE, USER_READ, WAREHOUSE_READ));
        long actor = authorization.requireAdmin(WAREHOUSE_SCOPE_MANAGE);
        // 管理页需要回显仓库资料。治理动作不能代替目录读取，目标资料仍由 User 独立鉴权。
        authorization.requireAction(USER_READ);
        authorization.requireAction(WAREHOUSE_READ);
        boolean all = store.hasAll(actor);
        if (subject == actor || !all) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var account = users.findById(CatalogInput.positive(subject))
                .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
        var roles = configured.rolesOf(subject);
        if (account.userId() != subject || roles.stream().anyMatch(ManagementAuthorization::systemRole)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return new Target(actor, account, roles, store.read(subject));
    }

    /** 混合增减按扩大处理。指定当前全部仓库仍为固定集合，只有从 ALL 降级才天然是缩减。 */
    private Change inspect(long subject, Range read, Range write, long version) {
        Target target = target(subject, true);
        View before = target.before();
        if (version != before.version()) {
            BusinessEvents.record("warehouse-scope", "save", "stale-version");
            throw WarehouseScopeStore.stale();
        }
        var after = Ranges.checked(read, write);
        store.requireExisting(after.physicalIds().stream().map(Long::valueOf).toList());
        boolean changed = !before.ranges().equals(after);
        boolean moreRead = after.read.expands(before.read);
        boolean moreWrite = after.write.expands(before.write);
        boolean expands = moreRead || moreWrite;
        if (expands && target.account().status() != AccountStatus.NORMAL) {
            throw new PolicyConflict("账户已停用，只能缩小或撤销仓库范围。");
        }
        var digest = new GrantService.Digest();
        digest.add("warehouse-scope-v2");
        digest.add(target.actor());
        digest.add(subject);
        digest.add(target.account().status());
        digest.add(target.account().eligibilityVersion());
        digest.add(before.ranges());
        digest.add(version);
        digest.add(after);
        var risk = configuredRisk(target.roles(), digest);
        boolean grantsAll = moreRead && after.read.mode == Mode.ALL || moreWrite && after.write.mode == Mode.ALL;
        boolean check = grantsAll || expands && !risk.sensitive.isEmpty();
        boolean disclose = authorization.has(USER_ROLES) && authorization.has(ROLE_PERMISSIONS)
                && authorization.has(ROLE_READ) && authorization.has(PERMISSION_READ);
        boolean eligible = target.account().status() == AccountStatus.NORMAL && risk.creationActions;
        digest.add(disclose);
        digest.add(check);
        var preview = new Preview(changed, check, disclose ? risk.sensitive : List.of(), digest.finish(),
                disclose ? eligible && before.read.mode == Mode.ALL : null,
                disclose ? eligible && after.read.mode == Mode.ALL : null);
        return new Change(target.actor(), subject, before, after, preview);
    }

    /** 停用角色和权限仍是已配置的敏感能力。状态参与摘要，恢复动作按 R03 另行确认。 */
    private Risk configuredRisk(List<PermissionRole> roles, GrantService.Digest digest) {
        var snapshot = policies.load();
        var sensitive = new TreeSet<String>();
        var active = new TreeSet<String>();
        var byRole = configured.permissionsOf(roles);
        for (var role : roles) {
            digest.add(role.id());
            digest.add(role.code());
            digest.add(role.enabled());
            for (var permission : byRole.get(role.id())) {
                var rule = snapshot.require(permission.code());
                digest.add(permission.id());
                digest.add(permission.code());
                digest.add(permission.enabled());
                if (role.enabled() && permission.enabled()) {
                    active.add(permission.code());
                }
                digest.add(rule);
                if (rule.sensitive()) {
                    sensitive.add(permission.code());
                }
            }
        }
        return new Risk(List.copyOf(sensitive), active.contains(WAREHOUSE_READ) && active.contains(WAREHOUSE_CREATE));
    }

    /** 严格区分缺失、空集合和显式全仓；重复项不能掩盖输入错误。 */
    static List<Long> normalize(Mode mode, List<String> ids) {
        if (mode == null || ids == null || ids.size() > MAX_SPECIFIED || (mode == Mode.SPECIFIED) == ids.isEmpty()) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        var sorted = new TreeSet<Long>();
        for (String id : ids) {
            if (!sorted.add(CatalogInput.id(id))) {
                throw new CoreException(PermissionErrorCode.INVALID_INPUT);
            }
        }
        return List.copyOf(sorted);
    }
}
