package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.TreeSet;

import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantOperations.CountedHistory;
import com.platform.reference.iam.authorization.GrantOperations.HistoryItem;
import com.platform.reference.iam.authorization.GrantOperations.HistoryPage;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.GrantOperationConflict.changed;
import static com.platform.reference.iam.authorization.GrantOperationStore.PAGE_SIZE;
import static com.platform.reference.iam.authorization.GrantResource.invalid;

/**
 * 一次同步请求中的本人流水读取。仅在管理请求读锁与在线身份建立后使用。
 * 分段结束主库事务，再核目标。只保留当前段与至多一页明细，不跨请求保留资格或计数。
 */
final class GrantHistoryReader {
    private static final int SEGMENT = 1024;
    private final long actor;
    private final GrantOperationAccess access;
    private final GrantOperationStore store;
    private final TransactionTemplate independent;
    private final GrantHistoryDirectory directory;
    private final GrantHistoryFilter filter;
    private final boolean includeDirectory;

    /** 短事务沿用办理服务的主库和隔离级别；调用者不得复用上一次读出的授权。 */
    GrantHistoryReader(long actor, GrantOperationAccess access, GrantOperationStore store,
                       TransactionTemplate independent, GrantHistoryDirectory directory,
                       GrantHistoryFilter filter, boolean includeDirectory) {
        this.actor = actor;
        this.access = access;
        this.store = store;
        this.independent = independent;
        this.directory = directory;
        this.filter = Objects.requireNonNull(filter);
        this.includeDirectory = includeDirectory;
    }

    /** 快速查阅和原恢复首读共用 21 项探测，未决优先。 */
    HistoryPage fast(String after) {
        return page(GrantHistoryWindow.ALL, after);
    }

    /** 专查未决，不能用已结定位续页。 */
    HistoryPage pending(String after) {
        return page(GrantHistoryWindow.PENDING, after);
    }

    /** 只在当前范围内续查。物理位置靠后可能是前方有隐藏项，必须复核筛选后的可见顺位。 */
    private HistoryPage page(GrantHistoryWindow window, String after) {
        if (after != null && (!after.matches("[AC][0-9a-f]{32}")
                || window == GrantHistoryWindow.PENDING && after.charAt(0) != 'A')) {
            throw invalid();
        }
        var current = access.history(actor);
        if (after != null && filter.allowed(current).isEmpty()) {
            throw changed();
        }
        Entry anchor = after == null ? null : anchor(current, after);
        String unresolved = anchor == null && after != null ? after.substring(1) : null;
        Entry cursor = anchor;
        var rows = new ArrayList<Entry>(PAGE_SIZE);
        var included = new HashSet<String>();
        if (after != null) {
            included.add(after.substring(1));
        }
        int rank = 0;
        int limit = unresolved == null ? PAGE_SIZE + 1 : SEGMENT;
        while (!filter.allowed(current).isEmpty()) {
            var batch = segment(current, window, cursor, limit);
            for (var row : current.visibleAfter(anchor, batch)) {
                if (unresolved != null) {
                    if (++rank > GrantHistoryWindow.LAST_ANCHOR) {
                        throw changed();
                    }
                    if (unresolved.equals(row.id())) {
                        unresolved = null;
                    }
                    continue;
                }
                if (!included.add(row.id())) {
                    continue;
                }
                if (rows.size() == PAGE_SIZE) {
                    return project(rows, current, true);
                }
                rows.add(row);
            }
            if (batch.size() < limit) {
                break;
            }
            limit = Math.min(limit * 4, SEGMENT);
            anchor = null;
            cursor = batch.get(batch.size() - 1);
        }
        if (unresolved != null) {
            throw changed();
        }
        return project(rows, current, false);
    }

    /** 同一短读验证原位置。返回空表示需从头数可见项，不能直接按该键跳过前缀。 */
    private Entry anchor(GrantHistoryAccess current, String after) {
        String id = GrantProofs.id(after.substring(1));
        return independent.execute(status -> {
            var row = store.find(actor, id, false);
            if (row == null || (row.closed() == null) != (after.charAt(0) == 'A')
                    || !current.actions().contains(row.target().action()) || !filter.matches(row)) {
                throw changed();
            }
            return store.withinPrefix(actor, row) ? row : null;
        });
    }

    /** 先排除无权范围再滚动核对真实目标。计数与本页共用同一可见流，不能用未授权流水的偏移。 */
    CountedHistory exact(long page, GrantSearchTimeout timeout) {
        if (page < 1 || page > (Long.MAX_VALUE - 1) / PAGE_SIZE + 1) {
            throw invalid();
        }
        timeout.check();
        var current = access.history(actor);
        boolean accessible = page <= GrantHistoryWindow.PAGES;
        long skip = (page - 1) * PAGE_SIZE;
        var rows = new ArrayList<Entry>(PAGE_SIZE);
        long total = 0;
        Entry cursor = null;
        while (!filter.allowed(current).isEmpty()) {
            timeout.check();
            var batch = segment(current, GrantHistoryWindow.ALL, cursor, SEGMENT);
            timeout.check();
            for (var row : current.visible(batch, timeout::check)) {
                if (accessible && total >= skip && rows.size() < PAGE_SIZE) {
                    rows.add(row);
                }
                total = Math.incrementExact(total);
            }
            if (batch.size() < SEGMENT) {
                break;
            }
            cursor = batch.get(batch.size() - 1);
        }
        timeout.check();
        var selected = project(rows, current, accessible && total > skip && total - skip > PAGE_SIZE);
        timeout.check();
        // 数量本身也披露本人可见性。空页、无人员、越界时同样要重核整个查询涉及的动作。
        var confirmed = access.history(actor);
        if (current.systemRole() != confirmed.systemRole()
                || !filter.allowed(current).equals(filter.allowed(confirmed))) {
            throw changed();
        }
        if (!confirmed.directoryReadable() && selected.currentUsers() != null) {
            selected = new HistoryPage(selected.items(), selected.hasNext(), List.of());
        }
        timeout.check();
        return new CountedHistory(selected, total);
    }

    /** 不能持有流水的短事务调用目录或 Permission，避免挤占第二个连接。 */
    private List<Entry> segment(GrantHistoryAccess current, GrantHistoryWindow window, Entry cursor, int limit) {
        return Objects.requireNonNull(independent.execute(status ->
                store.history(actor, current, cursor, filter, window, limit)));
    }

    /** 仅最终入页人员按已知键批读一次。保留历史登记名称与当前人员资料的独立时点。 */
    private HistoryPage project(List<Entry> rows, GrantHistoryAccess current, boolean hasNext) {
        var items = new ArrayList<HistoryItem>(rows.size());
        var subjects = new TreeSet<Long>();
        var pageActions = EnumSet.noneOf(PermissionAction.class);
        for (var row : rows) {
            if (includeDirectory && current.directoryReadable()) {
                pageActions.add(row.target().action());
                if (row.target().subject() != null) {
                    subjects.add(row.target().subject());
                }
            }
            var names = row.snapshot();
            items.add(new HistoryItem(GrantOperations.receipt(row), names.roleName(), names.roleCode(),
                    names.permissionName(), names.permissionCode()));
        }
        var users = includeDirectory ? directory.read(actor, List.copyOf(subjects), pageActions) : null;
        return new HistoryPage(List.copyOf(items), hasNext, users);
    }
}
