package com.platform.reference.iam.authorization;

import java.util.List;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Component;

import static com.platform.reference.iam.authorization.WarehouseScopeService.*;

/** 仅维护 L3 自有范围表。与策略表一样用参数绑定的 JDBC 参加上层授权事务。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class WarehouseScopeStore {
    private final JdbcTemplate jdbc;
    private final NamedParameterJdbcTemplate namedJdbc;

    /** 复用应用唯一主库，手写 SQL 显式写入可信主体与部署会话时间。 */
    WarehouseScopeStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
        this.namedJdbc = new NamedParameterJdbcTemplate(jdbc);
    }

    /** 只保留模式和单调版本，供角色授予比较影响。无记录按 NONE、版本 0 处理。 */
    record Revision(Mode mode, long version) {}

    /** 指定范围的每次变化也递增主表版本，角色授予无需反查全部仓库资料。 */
    Revision revision(long subject) {
        return jdbc.query("SELECT mode,version FROM reference_warehouse_scope WHERE subject_id=?",
                rows -> rows.next() ? new Revision(Mode.valueOf(rows.getString(1)), rows.getLong(2))
                        : new Revision(Mode.NONE, 0), subject);
    }

    /** 仅供已授权的全仓管理者。损坏或超限的配置不可被当成空范围直接覆盖。 */
    View read(long subject) {
        var revision = revision(subject);
        var warehouses = jdbc.query("""
                SELECT w.id,w.code,w.name FROM reference_warehouse_scope_item i
                JOIN reference_warehouse w ON w.id=i.warehouse_id
                WHERE i.subject_id=? ORDER BY w.id LIMIT ?
                """, (row, index) -> new Choice(row.getString(1), row.getString(2), row.getString(3)),
                subject, MAX_SPECIFIED + 1);
        boolean hasItems = !warehouses.isEmpty();
        if (warehouses.size() > MAX_SPECIFIED || (revision.mode() == Mode.SPECIFIED) != hasItems) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        return new View(revision.mode(), warehouses.stream().map(Choice::id).toList(), revision.version(),
                List.copyOf(warehouses));
    }

    /** 操作者已具备全仓资格，检查每个指定标识真实存在。停用不影响仓库授权。 */
    void requireExisting(List<Long> ids) {
        if (ids.isEmpty()) {
            return;
        }
        var count = namedJdbc.queryForObject(
                "SELECT COUNT(*) FROM reference_warehouse WHERE id IN (:ids)", java.util.Map.of("ids", ids), Long.class);
        if (count == null || count != ids.size()) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
    }

    /** 首次插入由主键裁决。后续包括撤权均先按版本更新主表，取得写权后才替换明细。 */
    void replace(long actor, long subject, View before, Mode mode, List<Long> ids) {
        if (before.version() == 0) {
            try {
                requireOne(jdbc.update("""
                        INSERT INTO reference_warehouse_scope
                          (subject_id,mode,version,create_time,create_by,update_time,update_by)
                        VALUES (?,?,1,CURRENT_TIMESTAMP(6),?,CURRENT_TIMESTAMP(6),?)
                        """, subject, mode.name(), actor, actor));
            } catch (DuplicateKeyException concurrentGrant) {
                throw stale();
            }
        } else {
            int updated = jdbc.update("""
                    UPDATE reference_warehouse_scope
                    SET mode=?, version=version+1, update_time=CURRENT_TIMESTAMP(6), update_by=?
                    WHERE subject_id=? AND version=?
                    """, mode.name(), actor, subject, before.version());
            if (updated != 1) {
                throw stale();
            }
            int deleted = jdbc.update("DELETE FROM reference_warehouse_scope_item WHERE subject_id=?", subject);
            if (deleted != before.warehouseIds().size()) {
                throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
            }
        }
        if (!ids.isEmpty()) {
            // 一个有界的参数化 INSERT，避免逐仓往返，WHERE 和返回行数共同防止缺项。
            int written = namedJdbc.update("""
                    INSERT INTO reference_warehouse_scope_item (subject_id,warehouse_id)
                    SELECT :subject,id FROM reference_warehouse WHERE id IN (:ids)
                    """, java.util.Map.of("subject", subject, "ids", ids));
            if (written != ids.size()) {
                throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
            }
        }
    }

    /** 新主记录必须且只能写入一行。 */
    private static void requireOne(int count) {
        if (count != 1) {
            throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        }
    }

    /** 冲突须重新加载当前范围，不能用原确认覆盖新版本。 */
    static PolicyConflict stale() {
        return new PolicyConflict("仓库范围已被修改，请刷新后重新核对。");
    }
}
