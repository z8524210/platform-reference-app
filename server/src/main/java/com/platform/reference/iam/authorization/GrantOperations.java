package com.platform.reference.iam.authorization;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Objects;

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
    private final GrantSearchTimeout searchTimeout;

    /** 登记、受理和明确停止分别使用独立主库短事务。目录只在历史页短读结束后使用。 */
    GrantOperations(OperatorContext operator, GrantOperationAccess access, GrantOperationStore store,
                    GrantExecution execution, GrantService grants, GrantHistoryDirectory directory,
                    PlatformTransactionManager manager, GrantSearchTimeout searchTimeout) {
        this.operator = operator;
        this.access = access;
        this.store = store;
        this.execution = execution;
        this.grants = grants;
        this.directory = directory;
        independent = new TransactionTemplate(manager);
        independent.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        independent.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
        this.searchTimeout = searchTimeout;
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

    /** 正反向核对只返回本次方向及已核准的资源，反向不返回人员、关系和额外风险详情。 */
    public record Review(String protocol, String fingerprintVersion, PermissionAction action, TargetView target,
                         boolean expected, Kind kind, String fingerprint, String predecessor, GrantService.Preview preview,
                         boolean ready) {
        /** 避免诊断输出前序、摘要和人员信息。 */
        @Override public String toString() { return "Review[redacted]"; }
    }

    /** 本次核对与凭据签发使用同一份真实目标。前序仍以主库中的最新办理为准，不占用资源。 */
    public Review review(Target target) {
        GrantResource key = GrantResource.of(target);
        long approvedActor;
        boolean expanding = expected(target.action());
        GrantService.Preview preview = null;
        if (expanding) {
            var checked = grants.inspect(target);
            approvedActor = checked.actor();
            preview = checked.preview();
        } else {
            approvedActor = access.application(target).actor();
        }
        if (approvedActor != actor()) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        Kind kind = preview == null ? Kind.NONE : preview.kind();
        String fingerprint = preview == null ? null : preview.fingerprint();
        GrantProofs.validate(target, kind, fingerprint);
        String predecessor = independent.execute(status -> {
            if (store.active(key, false) != null) {
                throw GrantOperationConflict.active();
            }
            return proofs.issue(GrantProofs.preview(target, approvedActor, kind, fingerprint, store.latest(key, false)));
        });
        return new Review(PROTOCOL, GrantService.FINGERPRINT_VERSION, target.action(), view(target), expanding,
                kind, fingerprint, predecessor, preview, true);
    }

    /** T1 只验证之前签发的原事实和当前许可。首次插入提交异常时绝不返回发送资格。 */
    public Registration register(Target target, Kind kind, String fingerprint, String predecessor, String registrationKey) {
        execution.requireIdle();
        GrantProofs.validate(target, kind, fingerprint);
        long actor = actor();
        var snapshot = access.application(target);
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

    /** 独立列出仍可查证的未结申请，沿用分页上限。 */
    public HistoryPage pending(String after, boolean includeDirectory) {
        var page = reader(GrantHistoryFilter.ALL, includeDirectory).pending(after);
        searchTimeout.check();
        return page;
    }

    /** 保留原恢复首读和快速查询形状，未决始终优先。 */
    public HistoryPage history(String after, boolean includeDirectory) {
        return history(GrantHistoryFilter.ALL, after, includeDirectory);
    }

    /** 按登记日和办理方向查阅。第 21 条可见项仅用于判断下一页。 */
    public HistoryPage history(GrantHistoryFilter filter, String after, boolean includeDirectory) {
        var page = reader(filter, includeDirectory).fast(after);
        searchTimeout.check();
        return page;
    }

    /** 同次求值的精确总量和所选页。请求页已消失时返回新总量及空明细。 */
    public record CountedHistory(HistoryPage page, long total) {
        /** 先减再除，避免大总数在向上取整时溢出。 */
        public long pages() {
            return total == 0 ? 0 : 1 + (total - 1) / GrantOperationStore.PAGE_SIZE;
        }

        /** 空集合仍允许请求首页。页数按真实总数计算，独立判断本次能否取页。 */
        public boolean outOfRange(long number) {
            return number > GrantHistoryWindow.PAGES || number > Math.max(1, pages());
        }
    }

    /** 每一次精确跳转都在当前授权下从头核清，不能以旧总数定位。 */
    public CountedHistory countHistory(GrantHistoryFilter filter, long page, boolean includeDirectory) {
        return reader(filter, includeDirectory).exact(page, searchTimeout);
    }

    /** 本次同步请求的读取器。每个入口重新取得身份，禁止跨次沿用目录授权。 */
    private GrantHistoryReader reader(GrantHistoryFilter filter, boolean includeDirectory) {
        return new GrantHistoryReader(actor(), access, store, independent, directory, filter, includeDirectory);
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
    static Receipt receipt(Entry entry) {
        Target target = entry.target();
        return new Receipt(PROTOCOL, entry.id(), target.action(),
                view(target),
                entry.state(), entry.result(), entry.created(), entry.expiry(), entry.claimed(), entry.closed());
    }

    /** 核对与查证均只回显原目标。 */
    private static TargetView view(Target target) {
        return new TargetView(decimal(target.subject()), decimal(target.role()), decimal(target.permission()));
    }

    /** 标识按十进制字符串编码，未涉及的维度保持为空。 */
    private static String decimal(Long value) {
        return value == null ? null : value.toString();
    }
}
