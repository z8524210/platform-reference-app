package com.platform.reference.iam.authorization;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;
import java.util.stream.Collectors;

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
public final class WarehouseScopeStore {
    private static final int MAX_SUBJECTS = 100;
    private final JdbcTemplate jdbc;
    private final NamedParameterJdbcTemplate namedJdbc;

    /** 复用应用唯一主库，手写 SQL 显式写入可信主体与部署会话时间。 */
    WarehouseScopeStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
        this.namedJdbc = new NamedParameterJdbcTemplate(jdbc);
    }

    /** 授权预览只保存模式和单调版本，不把目标仓库名给角色管理人员。 */
    record Revision(Mode read, Mode write, long version) {}

    /** 仅校验当前主体，缺记录时返回零。写入前持有主行共享锁，实际 SQL 仍按版本和范围限制。 */
    public long checkedVersion(long subject, boolean lock) {
        return load(subject, lock, false).version();
    }

    /** 集中建档及治理只要求显式全仓查看。不能用整个目录碰巧被勾选代替。 */
    public boolean hasAll(long subject, boolean lock) {
        return load(subject, lock, false).read().mode() == Mode.ALL;
    }

    /** 任一维改变均使原有敏感授权确认失效。 */
    Revision revision(long subject) {
        View view = load(subject, false, false);
        return new Revision(view.read().mode(), view.write().mode(), view.version());
    }

    /**
     * 授权影响计算一次核对 1 至 100 个不同的正主体标识，含停用成员。仅返回每人的模式和版本。
     * 从请求集合分别关联主行和明细，避免漏掉孤儿。每人独立多取一条判超限，异常时拒绝整批。
     */
    Map<Long, Revision> revisions(List<Long> subjects) {
        if (subjects == null || subjects.isEmpty() || subjects.size() > MAX_SUBJECTS) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        var ordered = new TreeSet<Long>();
        for (Long subject : subjects) {
            if (subject == null || subject <= 0 || !ordered.add(subject)) {
                throw new CoreException(PermissionErrorCode.INVALID_INPUT);
            }
        }
        // 仅绑定已校验的十进制整数，MySQL 直接按 BIGINT 展开，不经浮点转换。
        String ids = ordered.stream().map(String::valueOf).collect(Collectors.joining(",", "[", "]"));
        return jdbc.query("""
                SELECT u.subject_id,s.subject_id,s.read_mode,s.write_mode,s.version,i.warehouse_id,i.can_write,w.id
                FROM JSON_TABLE(?, '$[*]' COLUMNS(subject_id BIGINT PATH '$' ERROR ON ERROR)) u
                LEFT JOIN reference_warehouse_scope s ON s.subject_id=u.subject_id
                LEFT JOIN LATERAL (
                    SELECT warehouse_id,can_write FROM reference_warehouse_scope_item
                    WHERE subject_id=u.subject_id ORDER BY warehouse_id LIMIT ?
                ) i ON TRUE
                LEFT JOIN reference_warehouse w ON w.id=i.warehouse_id AND w.deleted=0
                ORDER BY u.subject_id,i.warehouse_id
                """, rows -> {
            return extractRevisions(rows, ordered);
        }, ids, MAX_SPECIFIED + 1);
    }

    /** 按请求顺序逐组完整核验，不物化仓库列表。无主行且无明细才具有缺省语义。 */
    private static Map<Long, Revision> extractRevisions(ResultSet rows, TreeSet<Long> subjects) throws SQLException {
        var result = new LinkedHashMap<Long, Revision>();
        boolean more = rows.next();
        for (long subject : subjects) {
            if (!more || rows.getLong(1) != subject) {
                throw invalidConfiguration();
            }
            if (rows.getObject(2) == null) {
                if (rows.getObject(6) != null || rows.getObject(7) != null || rows.getObject(8) != null) {
                    throw invalidConfiguration();
                }
                result.put(subject, new Revision(Mode.NONE, Mode.NONE, 0));
                more = rows.next();
                continue;
            }
            Mode read = storedMode(rows.getString(3));
            Mode write = storedMode(rows.getString(4));
            long version = rows.getLong(5);
            int viewed = 0;
            int maintained = 0;
            long previous = 0;
            do {
                if (rows.getLong(2) != subject || !read.name().equals(rows.getString(3))
                        || !write.name().equals(rows.getString(4)) || version != rows.getLong(5)) {
                    throw invalidConfiguration();
                }
                if (rows.getObject(6) == null) {
                    if (previous != 0 || rows.getObject(7) != null || rows.getObject(8) != null) {
                        throw invalidConfiguration();
                    }
                    more = rows.next();
                    break;
                }
                long id = rows.getLong(6);
                if (canWrite(rows, id, previous, read, write)) {
                    maintained++;
                }
                if (read == Mode.SPECIFIED) {
                    viewed++;
                }
                previous = id;
                more = rows.next();
            } while (more && rows.getLong(1) == subject);
            checkRanges(read, write, version, viewed, maintained);
            result.put(subject, new Revision(read, write, version));
        }
        if (more) {
            throw invalidConfiguration();
        }
        return Collections.unmodifiableMap(result);
    }

    /** 仅资源管理入口需要取得完整指定仓库的名称。 */
    View read(long subject) {
        return load(subject, false, true);
    }

    /** 单个有界快照。即使主行缺失也检查孤立明细，损坏资料不得回落为无授权。 */
    private View load(long subject, boolean lock, boolean names) {
        if (lock) {
            jdbc.queryForList("SELECT subject_id FROM reference_warehouse_scope WHERE subject_id=? FOR SHARE",
                    Long.class, subject);
        }
        return jdbc.query("""
                SELECT s.subject_id,s.read_mode,s.write_mode,s.version,i.warehouse_id,i.can_write,w.id,
                       IF(?,w.code,NULL),IF(?,w.name,NULL)
                FROM (SELECT ? AS subject_id) u
                LEFT JOIN reference_warehouse_scope s ON s.subject_id=u.subject_id
                LEFT JOIN reference_warehouse_scope_item i ON i.subject_id=u.subject_id
                LEFT JOIN reference_warehouse w ON w.id=i.warehouse_id AND w.deleted=0
                ORDER BY i.warehouse_id LIMIT ?
                """, rows -> {
            if (!rows.next()) {
                throw invalidConfiguration();
            }
            if (rows.getObject(1) == null) {
                if (rows.getObject(5) != null) {
                    throw invalidConfiguration();
                }
                var none = new Range(Mode.NONE, List.of());
                return new View(none, none, 0, List.of());
            }
            var read = storedMode(rows.getString(2));
            var write = storedMode(rows.getString(3));
            long version = rows.getLong(4);
            var viewed = new ArrayList<String>();
            var maintained = new ArrayList<String>();
            var choices = new ArrayList<Choice>();
            long previous = 0;
            do {
                if (rows.getObject(5) == null) {
                    continue;
                }
                long id = rows.getLong(5);
                boolean writable = canWrite(rows, id, previous, read, write);
                previous = id;
                String key = Long.toString(id);
                if (read == Mode.SPECIFIED) {
                    viewed.add(key);
                }
                if (writable) {
                    maintained.add(key);
                }
                if (names) {
                    choices.add(new Choice(key, rows.getString(8), rows.getString(9)));
                }
            } while (rows.next());
            checkRanges(read, write, version, viewed.size(), maintained.size());
            return new View(new Range(read, List.copyOf(viewed)), new Range(write, List.copyOf(maintained)),
                    version, List.copyOf(choices));
        }, names, names, subject, MAX_SPECIFIED + 1);
    }

    /** 单读与批读共用明细规则。保留范围明细，停用仓库仍可核对。仓库已删除时关联缺失，按无效配置拒绝，禁止扩大授权。 */
    private static boolean canWrite(ResultSet rows, long id, long previous, Mode read, Mode write) throws SQLException {
        int flag = rows.getInt("can_write");
        if (rows.wasNull() || (flag != 0 && flag != 1) || id <= previous || rows.getLong("id") != id
                || read == Mode.NONE || (read == Mode.ALL && flag != 1)
                || (flag == 1 && write != Mode.SPECIFIED)) {
            throw invalidConfiguration();
        }
        return flag == 1;
    }

    /** 已有主行的版本必须为正，两种指定模式都需有界且非空，维护不得超出查看。 */
    private static void checkRanges(Mode read, Mode write, long version, int viewed, int maintained) {
        if (version <= 0 || viewed > MAX_SPECIFIED || maintained > MAX_SPECIFIED
                || (read == Mode.SPECIFIED) != (viewed > 0) || (write == Mode.SPECIFIED) != (maintained > 0)
                || (write == Mode.ALL && read != Mode.ALL)) {
            throw invalidConfiguration();
        }
    }

    /** 历史异常值不能用枚举默认值或宽松大小写解释。 */
    private static Mode storedMode(String value) {
        for (Mode mode : Mode.values()) {
            if (mode.name().equals(value)) {
                return mode;
            }
        }
        throw invalidConfiguration();
    }

    /** 权威数据有误时终止查询或交易，区别于没有资格。 */
    private static CoreException invalidConfiguration() {
        return new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
    }

    /** 操作者已具备全仓资格，检查每个指定标识真实存在。停用不影响仓库授权。 */
    void requireExisting(List<Long> ids) {
        if (ids.isEmpty()) {
            return;
        }
        var count = namedJdbc.queryForObject(
                "SELECT COUNT(*) FROM reference_warehouse WHERE deleted=0 AND id IN (:ids)", Map.of("ids", ids), Long.class);
        if (count == null || count != ids.size()) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
    }

    /** 首次插入由主键裁决。后续包括撤权均先按版本更新主表，取得写权后才替换明细。 */
    void replace(Change change) {
        var before = change.before();
        long actor = change.actor();
        long subject = change.subject();
        var after = change.after();
        var ids = after.physicalIds().stream().map(Long::valueOf).toList();
        String read = after.read().mode().name();
        String write = after.write().mode().name();
        if (before.version() == 0) {
            try {
                requireOne(jdbc.update("""
                        INSERT INTO reference_warehouse_scope
                          (subject_id,read_mode,write_mode,version,create_time,create_by,update_time,update_by)
                        VALUES (?,?,?,1,CURRENT_TIMESTAMP(6),?,CURRENT_TIMESTAMP(6),?)
                        """, subject, read, write, actor, actor));
            } catch (DuplicateKeyException concurrentGrant) {
                throw stale();
            }
        } else {
            int updated = jdbc.update("""
                    UPDATE reference_warehouse_scope
                    SET read_mode=?, write_mode=?, version=version+1, update_time=CURRENT_TIMESTAMP(6), update_by=?
                    WHERE subject_id=? AND version=?
                    """, read, write, actor, subject, before.version());
            if (updated != 1) {
                throw stale();
            }
            int deleted = jdbc.update("DELETE FROM reference_warehouse_scope_item WHERE subject_id=?", subject);
            if (deleted != before.ranges().physicalIds().size()) {
                throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
            }
        }
        if (!ids.isEmpty()) {
            // 一个有界的参数化 INSERT，避免逐仓往返，WHERE 和返回行数共同防止缺项。
            var writeIds = after.write().warehouseIds().stream().map(Long::valueOf).toList();
            int written = namedJdbc.update("""
                    INSERT INTO reference_warehouse_scope_item (subject_id,warehouse_id,can_write)
                    SELECT :subject,id,IF(id IN (:writeIds),1,0) FROM reference_warehouse WHERE deleted=0 AND id IN (:ids)
                    """, Map.of("subject", subject, "ids", ids,
                            "writeIds", writeIds.isEmpty() ? List.of(0L) : writeIds));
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
