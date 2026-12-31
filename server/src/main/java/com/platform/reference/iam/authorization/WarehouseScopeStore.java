package com.platform.reference.iam.authorization;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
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

    /** 普通业务的只读授权结果。全仓不展开目录，指定标识用 Long 绑定，避免大整数丢失精度。 */
    public record Access(boolean readAll, boolean writeAll, Set<Long> readIds, Set<Long> writeIds) {
        /** 指定仓只认本次获得的精确标识。 */
        public boolean readable(long id) {
            return readAll || readIds.contains(id);
        }

        /** 维护范围在读取时已验证为查看范围的子集。 */
        public boolean writable(long id) {
            return writeAll || writeIds.contains(id);
        }
    }

    /** 与身份、动作同一短事务只锁本人的配置，不把无关仓库行带入授权竞争。 */
    Access atDecision(long subject) {
        var view = load(subject, false);
        return new Access(view.read().mode() == Mode.ALL, view.write().mode() == Mode.ALL,
                view.read().warehouseIds().stream().map(Long::valueOf).collect(Collectors.toUnmodifiableSet()),
                view.write().warehouseIds().stream().map(Long::valueOf).collect(Collectors.toUnmodifiableSet()));
    }

    /** 出授权事务后只核对这批指定仓库是否真实存在，不读取新授权，也不因重配而否定旧决定。 */
    void requireValid(Access access) {
        if (!allExist(access.readAll() ? access.writeIds() : access.readIds())) {
            throw invalidConfiguration();
        }
    }

    /** 治理资格要求整份配置有效且显式全仓查看。 */
    public boolean hasAll(long subject) {
        return revision(subject).read() == Mode.ALL;
    }

    /** 委派生效时保护授权人的全仓上限。只锁这一条配置，不锁仓库资料和普通请求。 */
    void lockDelegation(long actor) {
        var current = jdbc.queryForList("""
                SELECT subject_id FROM reference_warehouse_scope
                WHERE subject_id=? AND read_mode='ALL' FOR SHARE
                """, Long.class, actor);
        if (current.isEmpty()) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /**
     * 主键保证一人一仓只有一条。库内多看一行判超限，同时核仓库是否存在、标志是否合法。
     * 从汇总行关联主表，确保没有主行也能发现孤立明细。返回一份版本，不取整张仓库名单。
     */
    Revision revision(long subject) {
        return jdbc.queryForObject("""
                SELECT s.subject_id,s.read_mode,s.write_mode,s.version,d.items,d.valid_items,d.writable
                FROM (
                    SELECT COUNT(*) AS items,COUNT(w.id) AS valid_items,COUNT(IF(i.can_write=1,1,NULL)) AS writable
                    FROM (SELECT warehouse_id,can_write FROM reference_warehouse_scope_item
                          WHERE subject_id=? ORDER BY warehouse_id LIMIT ?) i
                    LEFT JOIN reference_warehouse w ON w.id=i.warehouse_id AND w.deleted=0
                        AND i.warehouse_id>0 AND i.can_write IN (0,1)
                ) d LEFT JOIN reference_warehouse_scope s ON s.subject_id=?
                """, (rows, index) -> {
            int count = rows.getInt("items");
            if (rows.getObject("subject_id") == null && count == 0) {
                return new Revision(Mode.NONE, Mode.NONE, 0);
            }
            var read = storedMode(rows.getString("read_mode"));
            var write = storedMode(rows.getString("write_mode"));
            int maintained = rows.getInt("writable");
            if (count != rows.getInt("valid_items") || (read == Mode.NONE && count != 0)
                    || (read == Mode.ALL && count != maintained)) {
                throw invalidConfiguration();
            }
            long version = rows.getLong("version");
            checkRanges(read, write, version, read == Mode.SPECIFIED ? count : 0, maintained);
            return new Revision(read, write, version);
        }, subject, MAX_SPECIFIED + 1, subject);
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
                if (rows.getLong("id") != id) {
                    throw invalidConfiguration();
                }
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
        return load(subject, true);
    }

    /** 两种读取共用缺主行、模式、明细、上限及版本检查。治理回显才联查仓库资料。 */
    private View load(long subject, boolean display) {
        String sql = """
                SELECT s.subject_id,s.read_mode,s.write_mode,s.version,i.warehouse_id,i.can_write%s
                FROM (SELECT ? AS subject_id) u
                LEFT JOIN reference_warehouse_scope s ON s.subject_id=u.subject_id
                LEFT JOIN reference_warehouse_scope_item i ON i.subject_id=u.subject_id
                %s
                LIMIT ?
                """.formatted(display ? ",w.id,w.code,w.name" : "",
                display ? "LEFT JOIN reference_warehouse w ON w.id=i.warehouse_id AND w.deleted=0 ORDER BY i.warehouse_id" : "");
        return jdbc.query(sql, rows -> {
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
                // 主键保证一仓只有一项。治理按标识排序参与摘要，普通授权不要求数据库排序。
                boolean writable = canWrite(rows, id, display ? previous : 0, read, write);
                previous = id;
                String key = Long.toString(id);
                if (read == Mode.SPECIFIED) {
                    viewed.add(key);
                }
                if (writable) {
                    maintained.add(key);
                }
                if (display) {
                    if (rows.getLong("id") != id) {
                        throw invalidConfiguration();
                    }
                    choices.add(new Choice(key, rows.getString(8), rows.getString(9)));
                }
            } while (rows.next());
            checkRanges(read, write, version, viewed.size(), maintained.size());
            return new View(new Range(read, List.copyOf(viewed)), new Range(write, List.copyOf(maintained)),
                    version, List.copyOf(choices));
        }, subject, MAX_SPECIFIED + 1);
    }

    /** 每条物理明细必须对应合法的查看、维护组合，仓库是否存在分别在相应读取边界核对。 */
    private static boolean canWrite(ResultSet rows, long id, long previous, Mode read, Mode write) throws SQLException {
        int flag = rows.getInt("can_write");
        if (rows.wasNull() || (flag != 0 && flag != 1) || id <= previous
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
        if (!allExist(ids)) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
    }

    /** 按指定的主键校验，停用仓库仍可核对，已删除仓库不算有效。 */
    private boolean allExist(Collection<Long> ids) {
        if (ids.isEmpty()) {
            return true;
        }
        var count = namedJdbc.queryForObject(
                "SELECT COUNT(*) FROM reference_warehouse WHERE deleted=0 AND id IN (:ids)", Map.of("ids", ids), Long.class);
        return count != null && count == ids.size();
    }

    /** 首次插入由主键裁决。后续包括撤权均先按版本更新主表，取得写权后才替换明细。 */
    void replace(Change change) {
        var before = change.before();
        long actor = change.actor();
        long subject = change.subject();
        var after = change.after();
        var prior = before.ranges();
        var ids = changedItems(after, prior);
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
            // 不重建仍有效的关系。插入明细时的外键检查会共享锁定对应仓库，不应碰到未变的仓库。
            var removed = changedItems(prior, after);
            if (!removed.isEmpty() && namedJdbc.update("""
                    DELETE FROM reference_warehouse_scope_item
                    WHERE subject_id=:subject AND warehouse_id IN (:removed)
                    """, Map.of("subject", subject, "removed", removed)) != removed.size()) {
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

    /** 只处理单侧特有或维护标志有变的明细。查看与维护同仓时始终只对应一条物理记录。 */
    private static List<Long> changedItems(Ranges side, Ranges other) {
        return side.physicalIds().stream()
                .filter(id -> !other.physicalIds().contains(id)
                        || side.write().warehouseIds().contains(id) != other.write().warehouseIds().contains(id))
                .map(Long::valueOf).toList();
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
