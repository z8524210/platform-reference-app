package com.platform.reference.iam.authorization;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationAccess.Snapshot;
import com.platform.reference.iam.authorization.GrantService.Kind;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** 单主库登记表访问。仅固定查询片段可拼接，所有外部值独立绑定。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class GrantOperationStore {
    static final int PAGE_SIZE = 20;
    private final JdbcTemplate jdbc;
    private static final String RESOURCE = "scope_id=0 AND family=? AND key1=? AND key2=?";
    private static final String SELECT = """
            SELECT LOWER(HEX(r.operation_id)), r.family, r.key1, r.key2, r.actor_id, r.action, r.confirmation_type,
                   LOWER(HEX(r.parameter_hash)),LOWER(HEX(r.confirmation_hash)),LOWER(HEX(r.predecessor)),
                   r.created_at,r.expires_at,r.claimed_at,r.closed_at,t.result,
                   t.actor_id=r.actor_id AND t.scope_id=r.scope_id AND t.family=r.family AND t.key1=r.key1
                      AND t.key2=r.key2 AND t.action=r.action AND t.predecessor IS NULL,
                   r.row_seq,r.role_name,r.role_code,r.permission_name,r.permission_code
            FROM reference_grant_operation r
            LEFT JOIN reference_grant_operation t ON t.operation_id=r.operation_id AND t.slot='T'
            WHERE r.slot='R' AND r.scope_id=0 AND r.actor_id=?
            """;

    /** 与授权业务及确认使用同一个应用主库。 */
    GrantOperationStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 登记和唯一终态的联合事实。原始参数、答案、会话和签名均不写入表。 */
    record Entry(String id, Target target, long actor, Kind kind, String parameters, String fingerprint, String previous,
                 LocalDateTime created, LocalDateTime expiry, LocalDateTime claimed, LocalDateTime closed, String result,
                 long sequence, Snapshot snapshot) {
        /** 已受理不能重新变为待执行，过期也不会自动结案。 */
        String state() {
            return closed != null ? "CLOSED" : claimed != null ? "CLAIMED" : "PENDING";
        }

        /** 防止误打出操作号或敏感摘要。 */
        @Override public String toString() {
            return state();
        }
    }

    /** 在同一快照核验登记和终态一致性，拒绝残缺、错配或不可能的组合。 */
    private static Entry entry(ResultSet rs, int row) throws SQLException {
        var key = new GrantResource(rs.getString(2), rs.getLong(3), rs.getLong(4));
        var target = key.target(PermissionAction.valueOf(rs.getString(6)));
        var item = new Entry(rs.getString(1), target, rs.getLong(5), Kind.valueOf(rs.getString(7)),
                rs.getString(8), rs.getString(9), rs.getString(10), rs.getObject(11, LocalDateTime.class),
                rs.getObject(12, LocalDateTime.class), rs.getObject(13, LocalDateTime.class),
                rs.getObject(14, LocalDateTime.class), rs.getString(15), rs.getLong(17),
                new Snapshot(rs.getLong(5), rs.getString(18), rs.getString(19), rs.getString(20), rs.getString(21)));
        if (!GrantResource.of(target).equals(key) || (item.result == null) != (item.closed == null)
                || (item.closed != null && !rs.getBoolean(16))
                || (item.claimed == null && item.closed != null && !"NOT_EXECUTED".equals(item.result))) {
            throw storage();
        }
        return item;
    }

    /** 按本人查询登记关联键，重复请求不能据此再次取得发送资格。 */
    Entry registered(long actor, String registrationKey) {
        return single(SELECT + "AND r.registration_key=UNHEX(?) FOR UPDATE", actor, registrationKey);
    }

    /** 查证本人的操作。锁读仅在独立短事务或已核对的业务事务中使用。 */
    Entry find(long actor, String id, boolean lock) {
        return single(SELECT + "AND r.operation_id=UNHEX(?)" + lock(lock), actor, id);
    }

    /** 仅用于快速续页的保守顺位证明，不能代替目标核权。 */
    boolean withinPrefix(long actor, Entry anchor) {
        return GrantHistoryWindow.withinPrefix(jdbc, actor, anchor);
    }

    /** 每次只查当前身份的一页，先列未决，再按时间和局部序号倒序。目标方向不限制同资源另一方向。 */
    List<Entry> recent(long actor, GrantResource key, int page) {
        if (page > GrantHistoryWindow.PAGES) {
            return List.of();
        }
        String order = " ORDER BY r.active DESC,r.created_at DESC,r.row_seq DESC LIMIT 20 OFFSET ?";
        long offset = (page - 1L) * PAGE_SIZE;
        if (key == null) {
            return jdbc.query(SELECT + order, GrantOperationStore::entry, actor, offset);
        }
        return jdbc.query(SELECT + "AND r.family=? AND r.key1=? AND r.key2=?" + order,
                GrantOperationStore::entry, actor, key.family(), key.first(), key.second(), offset);
    }

    /** 先过滤本人、现权动作、本人目标和系统角色。active 的已关闭值为 NULL，不能用普通元组比较。 */
    List<Entry> history(long actor, GrantHistoryAccess access, Entry after, GrantHistoryFilter filter,
                        GrantHistoryWindow window, int limit) {
        var actions = filter.allowed(access);
        if (actions.isEmpty()) {
            return List.of();
        }
        var sql = new StringBuilder(SELECT);
        var args = new ArrayList<Object>();
        args.add(actor);
        if (window == GrantHistoryWindow.PENDING) {
            sql.append("AND r.active=1 ");
        }
        sql.append("AND r.action IN (")
                .append(String.join(",", Collections.nCopies(actions.size(), "?"))).append(") ");
        actions.forEach(action -> args.add(action.name()));
        if (filter.from() != null) {
            sql.append("AND r.created_at>=? ");
            args.add(filter.from().atStartOfDay());
        }
        // 最大日期无需再计算数据库范围之外的次日。比较原列，保留索引和微秒边界。
        if (filter.to() != null && !filter.to().equals(java.time.LocalDate.of(9999, 12, 31))) {
            sql.append("AND r.created_at<? ");
            args.add(filter.to().plusDays(1).atStartOfDay());
        }
        sql.append("""
                AND (r.family<>'SUBJECT_ROLE' OR (r.key1<>? AND r.key2<>?))
                AND (r.family NOT IN ('ROLE_STATUS','ROLE_PERMISSION') OR r.key1<>?)
                """);
        args.add(actor);
        args.add(access.systemRole());
        args.add(access.systemRole());
        var excluded = access.excludedSubjects();
        if (!excluded.isEmpty()) {
            sql.append("AND (r.family<>'SUBJECT_ROLE' OR r.key1 NOT IN (")
                    .append(String.join(",", Collections.nCopies(excluded.size(), "?"))).append(")) ");
            args.addAll(excluded);
        }
        boolean closedOnly = after != null && after.closed() != null;
        if (after != null) {
            String older = "(r.created_at<? OR (r.created_at=? AND r.row_seq<?))";
            sql.append(closedOnly
                    ? "AND r.active IS NULL AND " + older
                    : "AND (r.active IS NULL OR (r.active=1 AND " + older + "))");
            args.add(after.created());
            args.add(after.created());
            args.add(after.sequence());
        }
        // 已结续查的 active 恒为 NULL。省略常量排序，避免 MySQL 对剩余记录额外排序。
        sql.append(closedOnly
                ? " ORDER BY r.created_at DESC,r.row_seq DESC LIMIT ?"
                : " ORDER BY r.active DESC,r.created_at DESC,r.row_seq DESC LIMIT ?");
        args.add(limit);
        return jdbc.query(sql.toString(), GrantOperationStore::entry, args.toArray());
    }

    /** 登记键、操作号或指定资源的单行查证，不能从歧义行挑选成功记录。 */
    private Entry single(String query, Object... args) {
        var entries = jdbc.query(query, GrantOperationStore::entry, args);
        if (entries.size() > 1) {
            throw storage();
        }
        return entries.isEmpty() ? null : entries.get(0);
    }

    /** GET 查证关联键不申请行锁。 */
    Entry lookup(long actor, String registrationKey) {
        return single(SELECT + "AND r.registration_key=UNHEX(?)", actor, registrationKey);
    }

    /** 先锁资源活动键，未命中时仍需前序唯一键防止并发首次占用。仅内部比较该标识。 */
    String active(GrantResource key, boolean lock) {
        var rows = jdbc.queryForList("SELECT LOWER(HEX(operation_id)) FROM reference_grant_operation "
                + "FORCE INDEX (uk_grant_active) WHERE " + RESOURCE + " AND active=1" + lock(lock),
                String.class, key.family(), key.first(), key.second());
        if (rows.size() > 1) {
            throw storage();
        }
        return rows.isEmpty() ? null : rows.get(0);
    }

    /** 在同一事务读最新终态。无前序时仅使用协议保留值，不能接受客户端自报初值。 */
    String latest(GrantResource key, boolean lock) {
        var rows = jdbc.queryForList("SELECT LOWER(HEX(operation_id)) FROM reference_grant_operation "
                + "FORCE INDEX (idx_grant_latest) WHERE " + RESOURCE + " AND slot='T' ORDER BY row_seq DESC LIMIT 1"
                + lock(lock), String.class, key.family(), key.first(), key.second());
        return rows.isEmpty() ? GrantProofs.INITIAL : rows.get(0);
    }

    /** 当前读只允许在真实事务中调用，避免自动提交使锁提前释放。 */
    private static String lock(boolean lock) {
        if (lock && !TransactionSynchronizationManager.isActualTransactionActive()) {
            throw storage();
        }
        return lock ? " FOR UPDATE" : "";
    }

    /** 待执行和已受理均占用配额。反向收权从不调用此限额。 */
    void requireCapacity(long actor) {
        var rows = jdbc.queryForList("""
                SELECT row_seq FROM reference_grant_operation FORCE INDEX (idx_grant_recent)
                WHERE scope_id=0 AND actor_id=? AND slot='R' AND active=1 AND expected=1 LIMIT 10 FOR UPDATE
                """, Long.class, actor);
        if (rows.size() >= 10) {
            throw new GrantOperationConflict("REFERENCE_GRANT_LIMIT", "待核对的授权已达十项，请先处理未决办理。");
        }
    }

    /** 以原前序和唯一活动键竞争资源。创建与到期时间完全由主库决定。 */
    Entry register(String id, Target target, Snapshot snapshot, String registration, Kind kind,
                   String parameters, String fingerprint, String previous) {
        GrantResource key = GrantResource.of(target);
        long actor = snapshot.actor();
        one(jdbc.update("""
                INSERT INTO reference_grant_operation
                  (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,protocol,action,expected,
                   confirmation_type,parameter_hash,confirmation_hash,predecessor,
                   role_name,role_code,permission_name,permission_code)
                VALUES (UNHEX(?),'R',0,?,?,?,?,UNHEX(?),?,?,?,?,UNHEX(?),UNHEX(?),UNHEX(?),?,?,?,?)
                """, id, key.family(), key.first(), key.second(), actor, registration, GrantOperations.PROTOCOL,
                target.action().name(), GrantResource.expected(target.action()), kind.name(), parameters, fingerprint, previous,
                snapshot.roleName(), snapshot.roleCode(), snapshot.permissionName(), snapshot.permissionCode()));
        Entry entry = find(actor, id, true);
        if (entry == null || !"PENDING".equals(entry.state()) || !snapshot.equals(entry.snapshot())) {
            throw storage();
        }
        return entry;
    }

    /** T2 在主库时钟的半开区间内唯一受理，期限不限制已受理业务。 */
    Entry claim(Entry entry) {
        int count = jdbc.update("""
                UPDATE reference_grant_operation SET claimed_at=CURRENT_TIMESTAMP(6)
                WHERE operation_id=UNHEX(?) AND slot='R' AND scope_id=0 AND actor_id=?
                  AND closed_at IS NULL AND claimed_at IS NULL
                  AND CURRENT_TIMESTAMP(6)>=created_at AND CURRENT_TIMESTAMP(6)<expires_at
                """, entry.id, entry.actor);
        if (count == 0) {
            throw GrantOperationConflict.expired();
        }
        one(count);
        Entry current = find(entry.actor, entry.id, true);
        if (current == null || !"CLAIMED".equals(current.state())) {
            throw storage();
        }
        return current;
    }

    /** 锁定本人未决记录，复核登记仍为活动项且前序未变化，防止授权范围或持久化状态错配。 */
    void requireCurrent(Entry entry) {
        GrantResource key = GrantResource.of(entry.target);
        if (!entry.id.equals(active(key, true)) || !entry.previous.equals(latest(key, true))) {
            throw GrantOperationConflict.changed();
        }
    }

    /** R 条件关闭与唯一 T 必须一同生效。任何不一致抛错交由当前事务回滚。 */
    Entry finish(Entry entry, String result, String reason, String basis) {
        one(jdbc.update("""
                UPDATE reference_grant_operation SET closed_at=CURRENT_TIMESTAMP(6)
                WHERE operation_id=UNHEX(?) AND slot='R' AND scope_id=0 AND actor_id=?
                  AND closed_at IS NULL AND claimed_at <=> ?
                """, entry.id, entry.actor, entry.claimed));
        GrantResource key = GrantResource.of(entry.target);
        one(jdbc.update("""
                INSERT INTO reference_grant_operation
                    (operation_id,slot,scope_id,family,key1,key2,actor_id,protocol,action,expected,result,reason,basis_hash)
                VALUES (UNHEX(?),'T',0,?,?,?,?,?,?,?,?,?,UNHEX(?))
                """, entry.id, key.family(), key.first(), key.second(), entry.actor, GrantOperations.PROTOCOL,
                entry.target.action().name(), GrantResource.expected(entry.target.action()), result, reason, basis));
        Entry closed = find(entry.actor, entry.id, true);
        if (closed == null || !result.equals(closed.result)) {
            throw storage();
        }
        return closed;
    }

    /** 条件写只能恰好更新或插入一行。 */
    private static void one(int count) {
        if (count != 1) {
            throw storage();
        }
    }

    /** 存储完整性故障不得解释为查空或已成功。 */
    static CoreException storage() {
        return new CoreException(PermissionErrorCode.STORAGE_FAILURE);
    }
}
