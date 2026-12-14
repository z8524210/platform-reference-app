package com.platform.reference.iam.authorization;

import java.util.LinkedHashMap;
import java.util.Map;

import com.platform.capability.audit.api.command.AuditEventCommand;
import com.platform.capability.audit.api.dto.AuditAuthorizationRequest;
import com.platform.capability.audit.api.dto.AuditScope;
import com.platform.capability.audit.api.enums.AuditAction;
import com.platform.capability.audit.api.enums.AuditResult;
import com.platform.capability.audit.api.error.AuditErrorCode;
import com.platform.capability.audit.api.service.AuditRecorderService;
import com.platform.capability.audit.api.spi.AuditAuthorizationExtService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_SCOPE_MANAGE;
import static com.platform.reference.iam.authorization.WarehouseScopeService.Change;

/** 只准许在已鉴权的范围变更事务内追加本次成功事实。所有独立追加、详情和列表请求均拒绝。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class WarehouseAuditAuthorizationExtServiceImpl implements AuditAuthorizationExtService {
    private final OperatorContext operator;
    private final ManagementAuthorization authorization;
    private final ThreadLocal<Pending> pending = new ThreadLocal<>();

    /** 可信身份由 L1 提供，管理动作和系统资格取自当前 Permission。 */
    WarehouseAuditAuthorizationExtServiceImpl(OperatorContext operator, ManagementAuthorization authorization) {
        this.operator = operator;
        this.authorization = authorization;
    }

    /** 限定一次同步调用的完整命令，不能仅凭业务编码复用追加权限。 */
    private record Pending(long actor, AuditEventCommand command) {}

    /** 主表已按版本写入且操作者的全仓行仍被锁住。任何失败向外传播，使范围和明细回滚。 */
    void append(AuditRecorderService recorder, Change change) {
        if (pending.get() != null || !change.preview().changed() || change.actor() == change.subject()
                || !TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new CoreException(AuditErrorCode.ACCESS_DENIED);
        }
        var command = new AuditEventCommand(AuditScope.GLOBAL, "warehouse", "scope.change", "user",
                Long.toString(change.subject()), AuditResult.SUCCESS, "变更用户仓库范围", details(change), null);
        pending.set(new Pending(change.actor(), command));
        try {
            if (recorder.record(command) <= 0) {
                throw new CoreException(AuditErrorCode.STORAGE_FAILURE);
            }
        } finally {
            pending.remove();
        }
    }

    /** 逐项匹配可信 JWT、GLOBAL、动作以及服务端构造的实际目标和详情，不向查询开放。 */
    @Override
    public boolean authorize(AuditAuthorizationRequest request) {
        var expected = pending.get();
        return expected != null && request != null && request.action() == AuditAction.APPEND
                && TransactionSynchronizationManager.isActualTransactionActive()
                && request.subjectId() == expected.actor() && operator.requireUserId() == expected.actor()
                && "JWT".equals(request.operatorType()) && request.operatorType().equals(operator.getOperatorType())
                && operator.getTenantId() == null && AuditScope.GLOBAL.equals(request.scope())
                && request.event() == null && request.query() == null && request.pageRequest() == null
                && expected.command().equals(request.command()) && authorization.canManage(WAREHOUSE_SCOPE_MANAGE);
    }

    /** 格式 2 保留两个时点的完整授权。无 format 的历史事件继续按单范围解释。 */
    static Map<String, String> details(Change change) {
        var fields = new LinkedHashMap<String, String>();
        fields.put("format", "2");
        snapshot(fields, "before", change.before().ranges(), change.before().version());
        snapshot(fields, "after", change.after(), Math.addExact(change.before().version(), 1));
        fields.put("confirmation", change.preview().requiresCheck() ? "CHECK" : "NORMAL");
        fields.put("fingerprint", change.preview().fingerprint());
        fields.put("sensitive", String.join(",", change.preview().sensitive()));
        return fields;
    }

    /** Q 仅查看，W 也可维护。查看 ALL 时只记录指定维护项。每组 24 个最长 ID 连同标记和分隔符至多 503 字符。 */
    private static void snapshot(Map<String, String> fields, String prefix, WarehouseScopeService.Ranges ranges,
                                 long version) {
        fields.put(prefix + "ReadMode", ranges.read().mode().name());
        fields.put(prefix + "WriteMode", ranges.write().mode().name());
        fields.put(prefix + "Version", Long.toString(version));
        var ids = ranges.physicalIds().stream()
                .map(id -> (ranges.write().warehouseIds().contains(id) ? "W" : "Q") + id).toList();
        for (int from = 0; from < ids.size(); from += 24) {
            fields.put(prefix + "Items" + (from / 24 + 1), String.join(",", ids.subList(from, Math.min(from + 24, ids.size()))));
        }
    }
}
