package com.platform.reference.iam.authorization;

import java.time.LocalDateTime;
import java.util.Objects;

import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import org.springframework.jdbc.core.JdbcTemplate;

/** 每个查询只公开前 50 页。总数、总页数和按原申请查证不受页码上限影响。 */
enum GrantHistoryWindow {
    /** 按本次条件查阅全部仍有权查看的留存记录。 */
    ALL,
    /** 仅查仍在办理的申请，不受查阅页筛选影响。 */
    PENDING;

    /** 每组条件允许访问的最高页码，独立于总页数。 */
    static final int PAGES = 50;
    /** 可作续页定位的最末可见记录的顺位，从 1 开始。 */
    static final int LAST_ANCHOR = (PAGES - 1) * GrantOperationStore.PAGE_SIZE;

    /**
     * 物理顺位是可见顺位的上界。索引内只取一个键，按待核、登记时间和行序与定位项比较。
     * 不能证明时必须回到当前条件及现权核实可见顺位，不能按物理顺位直接拒绝。
     */
    static boolean withinPrefix(JdbcTemplate jdbc, long actor, Entry anchor) {
        var matches = jdbc.query("""
                SELECT active,created_at,row_seq FROM reference_grant_operation
                WHERE scope_id=0 AND actor_id=? AND slot='R'
                ORDER BY active DESC,created_at DESC,row_seq DESC LIMIT 1 OFFSET ?
                """, (rs, n) -> {
            boolean pending = rs.getObject(1) != null;
            if (pending != (anchor.closed() == null)) {
                return anchor.closed() == null;
            }
            int order = anchor.created().compareTo(Objects.requireNonNull(rs.getObject(2, LocalDateTime.class)));
            return order > 0 || order == 0 && anchor.sequence() >= rs.getLong(3);
        }, actor, LAST_ANCHOR - 1);
        return matches.isEmpty() || matches.get(0);
    }
}
