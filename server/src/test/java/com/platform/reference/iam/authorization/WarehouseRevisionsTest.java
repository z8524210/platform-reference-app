package com.platform.reference.iam.authorization;

import java.sql.SQLException;
import java.sql.Types;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.stream.LongStream;
import javax.sql.rowset.RowSetMetaDataImpl;
import javax.sql.rowset.RowSetProvider;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.WarehouseScopeStore.Revision;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.ResultSetExtractor;

import static com.platform.reference.iam.authorization.WarehouseScopeService.Mode.*;
import static org.assertj.core.api.Assertions.*;

/** 以断开连接的 JDBC 行集核对一次集合读取及主从完整性。实际 SQL 和事务另由 MySQL 验证。 */
class WarehouseRevisionsTest {
    /** 每个夹具按 SQL 返回顺序提供行，记录查询次数和绑定参数，禁止静默逐主体补查。 */
    private static final class Batch extends JdbcTemplate {
        private final List<Object[]> rows = new ArrayList<>();
        private int calls;
        private String subjects;

        @Override
        public <T> T query(String sql, ResultSetExtractor<T> extractor, Object... args) {
            calls++;
            assertThat(sql).contains("JSON_TABLE(", "LATERAL", "ORDER BY warehouse_id LIMIT ?");
            assertThat(args).hasSize(2);
            subjects = (String) args[0];
            assertThat(args[1]).isEqualTo(101);
            try (var data = RowSetProvider.newFactory().createCachedRowSet()) {
                var meta = new RowSetMetaDataImpl();
                String[] columns = {"requested", "subject_id", "read_mode", "write_mode", "version",
                        "warehouse_id", "can_write", "id"};
                meta.setColumnCount(columns.length);
                for (int i = 1; i <= columns.length; i++) {
                    meta.setColumnName(i, columns[i - 1]);
                    meta.setColumnType(i, switch (i) {
                        case 3, 4 -> Types.VARCHAR;
                        case 7 -> Types.INTEGER;
                        default -> Types.BIGINT;
                    });
                }
                data.setMetaData(meta);
                // 每次在首行前插入，反向遍历保留夹具指定的顺序，包括非法逆序。
                for (int i = rows.size() - 1; i >= 0; i--) {
                    data.beforeFirst();
                    data.moveToInsertRow();
                    Object[] row = rows.get(i);
                    for (int j = 0; j < columns.length; j++) {
                        if (row[j] == null) {
                            data.updateNull(j + 1);
                        } else {
                            data.updateObject(j + 1, row[j]);
                        }
                    }
                    data.insertRow();
                    data.moveToCurrentRow();
                }
                data.beforeFirst();
                return extractor.extractData(data);
            } catch (SQLException ex) {
                throw new AssertionError(ex);
            }
        }
    }

    /** 查无主行、显式撤销、全仓和两个指定维度须有各自的版本，保留 BIGINT 精度与排序。 */
    @Test
    void returnsEverySubjectExactlyOnce() {
        var batch = new Batch();
        batch.rows.add(new Object[]{1L, null, null, null, null, null, null, null});
        batch.rows.add(new Object[]{2L, 2L, "NONE", "NONE", 9L, null, null, null});
        batch.rows.add(new Object[]{3L, 3L, "ALL", "ALL", 4L, null, null, null});
        batch.rows.add(new Object[]{4L, 4L, "ALL", "SPECIFIED", 5L, 12L, 1, 12L});
        batch.rows.add(new Object[]{Long.MAX_VALUE, Long.MAX_VALUE, "SPECIFIED", "SPECIFIED", 6L, 2L, 0, 2L});
        batch.rows.add(new Object[]{Long.MAX_VALUE, Long.MAX_VALUE, "SPECIFIED", "SPECIFIED", 6L, 8L, 1, 8L});
        var result = new WarehouseScopeStore(batch).revisions(List.of(Long.MAX_VALUE, 3L, 1L, 4L, 2L));
        assertThat(batch.calls).isOne();
        assertThat(batch.subjects).isEqualTo("[1,2,3,4,9223372036854775807]");
        assertThat(result.keySet()).containsExactly(1L, 2L, 3L, 4L, Long.MAX_VALUE);
        assertThat(result.values()).containsExactly(new Revision(NONE, NONE, 0), new Revision(NONE, NONE, 9),
                new Revision(ALL, ALL, 4), new Revision(ALL, SPECIFIED, 5), new Revision(SPECIFIED, SPECIFIED, 6));
        assertThatThrownBy(result::clear).isInstanceOf(UnsupportedOperationException.class);
    }

    /** 主体数和每人明细数分别受限。末人第 101 条必须使整批失败。 */
    @Test
    void enforcesPerSubjectLimitEvenAtEndOfFullBatch() {
        var batch = new Batch();
        var subjects = LongStream.rangeClosed(1, 100).boxed().toList();
        for (long id : subjects) {
            int count = id == 100 ? 100 : 1;
            for (long warehouse = 1; warehouse <= count; warehouse++) {
                batch.rows.add(new Object[]{id, id, "SPECIFIED", "NONE", 1L, warehouse, 0, warehouse});
            }
        }
        var store = new WarehouseScopeStore(batch);
        assertThat(store.revisions(subjects)).hasSize(100).containsEntry(100L, new Revision(SPECIFIED, NONE, 1));
        assertThat(batch.calls).isOne();
        batch.rows.add(new Object[]{100L, 100L, "SPECIFIED", "NONE", 1L, 101L, 0, 101L});
        assertThatExceptionOfType(CoreException.class).isThrownBy(() -> store.revisions(subjects))
                .satisfies(failure -> assertThat(failure.errorCode()).isSameAs(PermissionErrorCode.AUTHORITY_FAILURE));
    }

    /** 缺组、错组、孤儿、损坏模式、版本、空指定、仓库缺失、重复或乱序均不能解释为无授权。 */
    @Test
    void neverReturnsPartialOrDamagedRevisions() {
        rejects();
        rejects(new Object[]{2L, null, null, null, null, null, null, null});
        rejects(new Object[]{1L, 2L, "ALL", "ALL", 1L, null, null, null});
        rejects(new Object[]{1L, null, null, null, null, 1L, 1, 1L});
        rejects(new Object[]{1L, 1L, "all", "ALL", 1L, null, null, null});
        rejects(new Object[]{1L, 1L, "ALL", "NONE", 0L, null, null, null});
        rejects(new Object[]{1L, 1L, "NONE", "ALL", 1L, null, null, null});
        rejects(new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, null, null, null});
        rejects(new Object[]{1L, 1L, "ALL", "SPECIFIED", 1L, 1L, 0, 1L});
        rejects(new Object[]{1L, 1L, "SPECIFIED", "SPECIFIED", 1L, 1L, 0, 1L});
        rejects(new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, 1L, 1, 1L});
        rejects(new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, 1L, 0, null});
        rejects(new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, 1L, null, 1L});
        rejects(new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, 1L, 2, 1L});
        var first = new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, 2L, 0, 2L};
        rejects(first, first);
        rejects(first, new Object[]{1L, 1L, "SPECIFIED", "NONE", 1L, 1L, 0, 1L});
        rejects(first, new Object[]{1L, 1L, "SPECIFIED", "NONE", 2L, 3L, 0, 3L});
        rejects(first, new Object[]{2L, null, null, null, null, null, null, null});
    }

    private static void rejects(Object[]... rows) {
        var batch = new Batch();
        batch.rows.addAll(Arrays.asList(rows));
        assertThatExceptionOfType(CoreException.class)
                .isThrownBy(() -> new WarehouseScopeStore(batch).revisions(List.of(1L)))
                .satisfies(failure -> assertThat(failure.errorCode()).isSameAs(PermissionErrorCode.AUTHORITY_FAILURE));
    }

    /** 业务层负责先去重、分批。错误输入不能变成无条件查询。 */
    @Test
    void rejectsInvalidBatchesBeforeQuery() {
        var batch = new Batch();
        var store = new WarehouseScopeStore(batch);
        for (List<Long> invalid : Arrays.<List<Long>>asList(null, List.of(), List.of(1L, 1L), List.of(0L),
                List.of(-1L), Arrays.asList(1L, null), LongStream.rangeClosed(1, 101).boxed().toList())) {
            assertThatExceptionOfType(CoreException.class).isThrownBy(() -> store.revisions(invalid))
                    .satisfies(failure -> assertThat(failure.errorCode()).isSameAs(PermissionErrorCode.INVALID_INPUT));
        }
        assertThat(batch.calls).isZero();
    }
}
