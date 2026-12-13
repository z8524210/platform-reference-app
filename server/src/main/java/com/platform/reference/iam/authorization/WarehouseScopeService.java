package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.Objects;
import java.util.TreeSet;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.platform.capability.audit.api.service.AuditRecorderService;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.CatalogInput;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_SCOPE_MANAGE;

/** 用户管理的仓库授权。仅准许具有显式全仓资格的系统管理员变更其他非系统账户。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class WarehouseScopeService {
    /** 每 25 个最长十进制 ID 放入一个 Audit 字段，前后各至多四组。 */
    static final int MAX_SPECIFIED = 100;
    private final ManagementAuthorization authorization;
    private final ReferenceWarehouseMapper warehouses;
    private final UserManagementService users;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final WarehouseScopeStore store;
    private final WarehouseAuditAuthorizationExtServiceImpl auditPolicy;
    private final AuditRecorderService recorder;
    private final TransactionTemplate transaction;

    /** 同一个主库事务承载主表、明细与 Audit SUCCESS。 */
    WarehouseScopeService(ManagementAuthorization authorization, ReferenceWarehouseMapper warehouses,
                          UserManagementService users, ConfiguredPermissions configured, PermissionPolicies policies,
                          WarehouseScopeStore store, WarehouseAuditAuthorizationExtServiceImpl auditPolicy,
                          AuditRecorderService recorder, PlatformTransactionManager manager) {
        this.authorization = authorization;
        this.warehouses = warehouses;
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

    /** 读模型中的仓库 ID 均按数值升序输出，未配置时版本为零。 */
    public record View(Mode mode, List<String> warehouseIds, long version, List<Choice> warehouses) {}

    /** 只有真实扩权且命中敏感配置或改为 ALL 才要求勾选，摘要用于检测两次请求间的变化。 */
    public record Preview(boolean changed, boolean requiresCheck, List<String> sensitive, String fingerprint) {}

    /** 本次授权判断的权威事实，不对外提供完整角色和资格快照。 */
    private record Target(long actor, UserAccount account, List<PermissionRole> roles, View before) {}

    /** 已规范化的变更供写入与成功审计共用。 */
    record Change(long actor, long subject, View before, Mode mode, List<Long> ids, Preview preview) {}

    /** 加载受保护的目标配置，不允许通过此接口读取本人或系统账户。 */
    public View get(long subject) {
        return target(subject, false).before();
    }

    /** 预览与保存走完全相同的资格、版本、范围和风险计算。 */
    public Preview preview(long subject, Mode mode, List<String> ids, Long version) {
        return inspect(subject, mode, ids, version, false).preview();
    }

    /** 在单实例独占请求内重新计算授权影响。无变化不增版本，不写流水；审计失败必须抛出。 */
    public boolean save(long subject, Mode mode, List<String> ids, Long version, String fingerprint, Boolean confirmed) {
        return Boolean.TRUE.equals(transaction.execute(status -> {
            var change = inspect(subject, mode, ids, version, true);
            var preview = change.preview();
            if (!preview.fingerprint().equals(fingerprint) || !Objects.equals(preview.requiresCheck(), confirmed)) {
                throw new PolicyConflict("授权影响已变化或风险确认不匹配，请核对后重新确认。");
            }
            if (!preview.changed()) {
                return false;
            }
            store.replace(change.actor(), subject, change.before(), mode, change.ids());
            auditPolicy.append(recorder, change);
            return true;
        }));
    }

    /** 动作和系统资格之外还须实际持有 ALL。保存时锁住委派资格直至主库事务结束。 */
    private Target target(long subject, boolean writing) {
        long actor = authorization.requireAdmin(WAREHOUSE_SCOPE_MANAGE);
        boolean all = writing ? warehouses.lockAll(actor) != null : warehouses.hasAll(actor);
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
    private Change inspect(long subject, Mode mode, List<String> requested, Long version, boolean writing) {
        Target target = target(subject, writing);
        View before = target.before();
        if (version == null || version < 0) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        if (version != before.version()) {
            throw WarehouseScopeStore.stale();
        }
        var ids = normalize(mode, requested);
        store.requireExisting(ids);
        var values = ids.stream().map(String::valueOf).toList();
        boolean changed = before.mode() != mode || !before.warehouseIds().equals(values);
        boolean expands = before.mode() != Mode.ALL && (mode == Mode.ALL || !before.warehouseIds().containsAll(values));
        if (expands && target.account().status() != AccountStatus.NORMAL) {
            throw new PolicyConflict("账户已停用，只能缩小或撤销仓库范围。");
        }
        var digest = new GrantService.Digest();
        digest.add(target.actor());
        digest.add(subject);
        digest.add(target.account().status());
        digest.add(target.account().eligibilityVersion());
        digest.add(before.mode());
        digest.add(before.version());
        digest.add(before.warehouseIds());
        digest.add(mode);
        digest.add(ids);
        var sensitive = configuredRisk(target.roles(), digest);
        boolean check = expands && (mode == Mode.ALL || !sensitive.isEmpty());
        digest.add(check);
        var preview = new Preview(changed, check, sensitive, digest.finish());
        return new Change(target.actor(), subject, before, mode, ids, preview);
    }

    /** 停用角色和权限仍是已配置的敏感能力。状态参与摘要，恢复动作按 R03 另行确认。 */
    private List<String> configuredRisk(List<PermissionRole> roles, GrantService.Digest digest) {
        var snapshot = policies.load();
        var sensitive = new TreeSet<String>();
        for (var role : roles) {
            digest.add(role.id());
            digest.add(role.code());
            digest.add(role.enabled());
            for (var permission : configured.permissionsOf(role.id())) {
                var rule = snapshot.require(permission.code());
                digest.add(permission.id());
                digest.add(permission.enabled());
                digest.add(rule);
                if (rule.sensitive()) {
                    sensitive.add(permission.code());
                }
            }
        }
        return List.copyOf(sensitive);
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
