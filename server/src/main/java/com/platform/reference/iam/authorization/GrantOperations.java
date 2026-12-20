package com.platform.reference.iam.authorization;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.TreeSet;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantService.Kind;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.GrantOperationConflict.*;
import static com.platform.reference.iam.authorization.GrantOperationStore.PAGE_SIZE;
import static com.platform.reference.iam.authorization.GrantResource.expected;
import static com.platform.reference.iam.authorization.GrantResource.invalid;

/** GLOBAL 八向授权办理。所有入口均要求请求协调和在线验证，登记、受理、业务分开提交。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class GrantOperations {
    /** 登记和查证版本，与业务确认指纹版本分开。 */
    public static final String PROTOCOL = "grant-v1";
    private final GrantProofs proofs = new GrantProofs(System::currentTimeMillis, System::nanoTime);
    private final OperatorContext operator;
    private final GrantOperationAccess access;
    private final GrantOperationStore store;
    private final GrantExecution execution;
    private final GrantService grants;
    private final GrantHistoryDirectory directory;
    private final TransactionTemplate independent;

    /** 登记、受理和明确停止分别使用独立主库短事务。目录只在历史页短读结束后使用。 */
    GrantOperations(OperatorContext operator, GrantOperationAccess access, GrantOperationStore store,
                    GrantExecution execution, GrantService grants, GrantHistoryDirectory directory,
                    PlatformTransactionManager manager) {
        this.operator = operator;
        this.access = access;
        this.store = store;
        this.execution = execution;
        this.grants = grants;
        this.directory = directory;
        independent = new TransactionTemplate(manager);
        independent.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        independent.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
    }

    /** 仅返回原路由内正标识的规范十进制字符串，其他维度为空。 */
    public record TargetView(String subjectId, String roleId, String permissionId) {}

    /** 主库事实。未决的 result 和 closedAt 均为空，claimedAt 为空表示尚未受理。 */
    public record Receipt(String protocol, String operationId, PermissionAction action, TargetView target,
                          String state, String result, LocalDateTime createdAt, LocalDateTime expiresAt,
                          LocalDateTime claimedAt, LocalDateTime closedAt) {
        @Override public String toString() { return "Receipt[" + state + "]"; }
    }

    /** 历史名称独立于最小回执。旧行及当时不涉及的维度留空。 */
    public record HistoryItem(Receipt receipt, String roleName, String roleCode,
                              String permissionName, String permissionCode) {
        @Override public String toString() { return "HistoryItem[redacted]"; }
    }

    /** 仅供本页辨认当前账户。用户名和昵称不属于登记快照或办理回执。 */
    public record CurrentUser(String userId, String username, String nickname) {
        /** 禁止诊断输出人员资料。 */
        @Override public String toString() { return "CurrentUser[redacted]"; }
    }

    /** 旧请求省略 currentUsers。新请求只列获准披露的本页账户，空列表不区分无权或缺失。 */
    public record HistoryPage(List<HistoryItem> items, boolean hasNext,
                              @JsonInclude(JsonInclude.Include.NON_NULL) List<CurrentUser> currentUsers) {}

    /** 仅首次明确创建时有执行校验值，重包不能转换成新的发送资格。 */
    public record Registration(String registrationKey, boolean created, String proof, Receipt receipt) {
        @Override public String toString() { return "Registration[redacted]"; }
    }

    /** 仅本人在现权下查到的活动项，credential 仅可申请停止指定项。 */
    public record Active(Receipt receipt, String credential) {
        @Override public String toString() { return "Active[redacted]"; }
    }

    /** 核对页完成后签发，既不占用资源，也不披露上一申请人的操作号。 */
    public String issue(Target target, Kind kind, String fingerprint) {
        GrantProofs.validate(target, kind, fingerprint);
        long actor = require(target);
        GrantResource key = GrantResource.of(target);
        return independent.execute(status -> {
            if (store.active(key, false) != null) {
                throw GrantOperationConflict.active();
            }
            return proofs.issue(GrantProofs.preview(target, actor, kind, fingerprint, store.latest(key, false)));
        });
    }

    /** T1 只验证之前签发的原事实和当前许可。首次插入提交异常时绝不返回发送资格。 */
    public Registration register(Target target, Kind kind, String fingerprint, String predecessor, String registrationKey) {
        execution.requireIdle();
        GrantProofs.validate(target, kind, fingerprint);
        long actor = actor();
        var snapshot = access.inspect(target);
        if (snapshot.actor() != actor) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        String session = session(actor);
        GrantProofs.id(registrationKey);
        String parameters = GrantProofs.parameters(target, actor, kind, fingerprint, predecessor);
        GrantResource key = GrantResource.of(target);
        try {
            return independent.execute(status -> {
                var existing = store.registered(actor, registrationKey);
                if (existing != null) {
                    if (!parameters.equals(existing.parameters()) || !target.equals(existing.target())) {
                        throw mismatch();
                    }
                    return new Registration(registrationKey, false, null, receipt(existing));
                }
                if (store.active(key, true) != null) {
                    throw GrantOperationConflict.active();
                }
                String previous = store.latest(key, true);
                if (expected(target.action())) {
                    store.requireCapacity(actor);
                }
                proofs.verify(predecessor, GrantProofs.preview(target, actor, kind, fingerprint, previous));
                var row = store.register(proofs.randomId(), target, snapshot, registrationKey, kind, parameters,
                        fingerprint, previous);
                return new Registration(registrationKey, true, proofs.proof(row.id(), parameters, session), receipt(row));
            });
        } catch (DuplicateKeyException conflict) {
            // 包括同前序并发首次占用。短事务已经回滚，禁止自动换号。
            throw changed();
        }
    }

    /** T2 校验答案、动作、会话、待执行状态和截止时刻。仅明确提交的原胜者可进入 T3。 */
    public Receipt execute(Target target, String operationId, String proof, String fingerprint, String answer) {
        execution.requireIdle();
        long actor = require(target);
        String session = session(actor);
        GrantProofs.id(operationId);
        if (proof == null || !proof.matches("[0-9a-f]{64}")) {
            throw invalid();
        }
        var admission = independent.execute(status -> {
            Entry row = available(store.find(actor, operationId, true));
            if (!target.equals(row.target()) || !Objects.equals(row.fingerprint(), fingerprint)
                    || !Objects.equals(GrantConfirmation.answer(row.kind()), answer)
                    || !GrantProofs.same(proof, proofs.proof(row.id(), row.parameters(), session))) {
                throw mismatch();
            }
            if (row.claimed() != null || row.closed() != null) {
                return new Admission(row, false);
            }
            store.requireCurrent(row);
            return new Admission(store.claim(row), true);
        });
        if (admission == null) {
            throw GrantOperationStore.storage();
        }
        if (!admission.won()) {
            return receipt(admission.row());
        }
        Entry completed = execution.execute(admission.row(), () -> grants.execute(target, fingerprint, answer));
        return receipt(completed);
    }

    /** 业务调用资格仅存在于本次已提交的 T2 调用栈。 */
    private record Admission(Entry row, boolean won) {}

    /** 按本人的原登记键或操作号之一找回，所有查询均无写副作用。 */
    public Receipt result(String operationId, String registrationKey) {
        if ((operationId == null) == (registrationKey == null)) {
            throw invalid();
        }
        long actor = actor();
        Entry row = independent.execute(status -> operationId == null
                ? store.lookup(actor, GrantProofs.id(registrationKey))
                : store.find(actor, GrantProofs.id(operationId), false));
        require(available(row).target());
        return receipt(row);
    }

    /** 只页取本人记录。每项以当前动作与目标权复核，不回总量，失权项不可见。 */
    public List<Receipt> recent(Target target, int page) {
        if (page < 1) {
            throw invalid();
        }
        long actor = target == null ? actor() : require(target);
        GrantResource key = target == null ? null : GrantResource.of(target);
        var rows = independent.execute(status -> store.recent(actor, key, page));
        return access.history(actor).visible(Objects.requireNonNull(rows)).stream()
                .map(GrantOperations::receipt).toList();
    }

    /** 仅查本人可见记录。第 21 条可见项只用于判定续查，按需读取人员时也不纳入。 */
    public HistoryPage history(String after, boolean includeDirectory) {
        long actor = actor();
        if (after != null && !after.matches("[AC][0-9a-f]{32}")) {
            throw invalid();
        }
        GrantHistoryAccess current = access.history(actor);
        Entry anchor = after == null ? null : anchor(actor, current, after);
        Entry cursor = anchor;
        var items = new ArrayList<HistoryItem>(PAGE_SIZE);
        var included = new HashSet<String>();
        var subjects = new TreeSet<Long>();
        var pageActions = EnumSet.noneOf(PermissionAction.class);
        boolean hasNext = false;
        if (anchor != null) {
            included.add(anchor.id());
        }
        while (!current.actions().isEmpty()) {
            Entry start = cursor;
            // 先结束流水短事务，再调用 Permission 的独立快照。避免嵌套占用连接。
            var batch = Objects.requireNonNull(independent.execute(status -> store.history(actor, current, start)));
            for (var row : current.visibleAfter(anchor, batch)) {
                // 维护边界跨过多次短读时，同号从未决移至已结不能构成下一条。
                if (!included.add(row.id())) {
                    continue;
                }
                if (items.size() == PAGE_SIZE) {
                    hasNext = true;
                    break;
                }
                // GrantResource 仅允许授予和解除角色含人员键。目录资格不影响记录是否入页。
                if (includeDirectory && current.directoryReadable()) {
                    pageActions.add(row.target().action());
                    if (row.target().subject() != null) {
                        subjects.add(row.target().subject());
                    }
                }
                var names = row.snapshot();
                items.add(new HistoryItem(receipt(row), names.roleName(), names.roleCode(),
                        names.permissionName(), names.permissionCode()));
            }
            if (hasNext || batch.size() <= PAGE_SIZE) {
                break;
            }
            // 有目标被撤回或保护时，以最后检查的位置继续，不能将本批不足当作末页。
            anchor = null;
            cursor = batch.get(batch.size() - 1);
        }
        var users = includeDirectory ? directory.read(actor, List.copyOf(subjects), pageActions) : null;
        return new HistoryPage(List.copyOf(items), hasNext, users);
    }

    /** 只定位本人同域同组且仍具对应动作的上页尾项。目标可见性随第一批复核。 */
    private Entry anchor(long actor, GrantHistoryAccess current, String after) {
        String id = GrantProofs.id(after.substring(1));
        var row = independent.execute(status -> store.find(actor, id, false));
        if (row == null || (row.closed() == null) != (after.charAt(0) == 'A')
                || !current.actions().contains(row.target().action())) {
            throw changed();
        }
        return row;
    }

    /** 标准模式仅定位本人同资源未决项，没有独立处置权时不能据空闲资源签发作废凭据。 */
    public Active active(Target target) {
        long actor = require(target);
        var key = GrantResource.of(target);
        Entry row = independent.execute(status -> {
            String current = store.active(key, false);
            return current == null ? null : store.find(actor, current, false);
        });
        require(available(row).target());
        if (row.closed() != null) {
            throw changed();
        }
        return new Active(receipt(row), proofs.issue(disposition(row)));
    }

    /** T4 必须再次持有同一活动项并核实当时的状态。不能代办、按资源名批量封存或声称已受理项必然回滚。 */
    public Receipt seal(Target target, String operationId, String state, String credential, String reason) {
        execution.requireIdle();
        long actor = require(target);
        if (!"STOP".equals(reason)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        GrantProofs.id(operationId);
        return independent.execute(status -> {
            Entry row = available(store.find(actor, operationId, true));
            if (!target.equals(row.target()) || row.closed() != null || !row.state().equals(state)) {
                throw changed();
            }
            store.requireCurrent(row);
            require(row.target());
            proofs.verify(credential, disposition(row));
            String basis = GrantProofs.hash("grant-stop-v1", actor, operationId, state, reason, credential);
            return receipt(store.finish(row, row.claimed() == null ? "NOT_EXECUTED" : "SEALED", reason, basis));
        });
    }

    /** 处置用途独立签名，绑定原人、原资源、精确动作、当前号与状态。 */
    private static Object[] disposition(Entry row) {
        return new Object[]{"grant-seal-v1", row.actor(), GrantResource.of(row.target()).tuple(),
                row.target().action().name(), row.id(), row.state()};
    }

    /** 校验同域、同一可信身份和动作范围。 */
    private long require(Target target) {
        GrantResource.of(target);
        long actor = actor();
        if (access.require(target) != actor) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return actor;
    }

    /** 本人查证也不能回落到匿名或租户身份。 */
    private long actor() {
        long actor = operator.requireUserId();
        if (actor <= 0 || operator.getTenantId() != null) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return actor;
    }

    /** 仅从平台在线验证后重建的 JWT 提取 sid，不能来自客户端自报字段。 */
    private static String session(long actor) {
        var authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !authentication.isAuthenticated()
                || !(authentication.getPrincipal() instanceof Jwt jwt)
                || !Long.toString(actor).equals(jwt.getSubject())
                || !(jwt.getClaims().get("sid") instanceof String sid) || sid.isBlank()) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return sid;
    }

    /** 跨人查号与不存在统一处理。 */
    private static Entry available(Entry row) {
        if (row == null) {
            throw unavailable();
        }
        return row;
    }

    /** 只回显必要事实，不回显确认、参数摘要、人员资料或上一个申请。 */
    private static Receipt receipt(Entry entry) {
        Target target = entry.target();
        return new Receipt(PROTOCOL, entry.id(), target.action(),
                new TargetView(decimal(target.subject()), decimal(target.role()), decimal(target.permission())),
                entry.state(), entry.result(), entry.created(), entry.expiry(), entry.claimed(), entry.closed());
    }

    /** 标识按十进制字符串编码，未涉及的维度保持为空。 */
    private static String decimal(Long value) {
        return value == null ? null : value.toString();
    }
}
