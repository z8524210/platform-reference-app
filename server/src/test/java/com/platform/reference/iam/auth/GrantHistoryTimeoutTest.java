package com.platform.reference.iam.auth;

import java.sql.Connection;
import java.util.List;
import javax.sql.DataSource;

import com.platform.reference.iam.authorization.GrantSearchTimeout;
import org.junit.jupiter.api.Test;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.jdbc.datasource.ConnectionHolder;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 主库 JDBC 启动接线、独立事务限时及同线程清理。持锁和真实借还另由实库验证。 */
class GrantHistoryTimeoutTest {
    private static final String SEARCH = "/api/admin/grants/v1/operations/search";
    private final DataSource source = mock(DataSource.class);
    private final GrantSearchTimeout budget = new GrantSearchTimeout(source);
    private final DataSourceTransactionManager manager = new DataSourceTransactionManager(source);
    private final ManagementRequestFilter filter = new ManagementRequestFilter(budget, CatalogRequestTest.routes());

    @Test
    void requiresTheListenerOnTheSamePrimary() {
        assertThatThrownBy(() -> budget.verify(manager)).isInstanceOf(IllegalStateException.class);
        manager.addListener(budget);
        assertThatCode(() -> budget.verify(manager)).doesNotThrowAnyException();
        var unrelated = new GrantSearchTimeout(mock(DataSource.class));
        manager.addListener(unrelated);
        assertThatThrownBy(() -> unrelated.verify(manager)).isInstanceOf(IllegalStateException.class);
    }

    /** 不延长更短的限时，也不在事务已绑定、尚未进入用户回调时抛出故障。 */
    @Test
    void tightensLongTimeoutButNeverReplacesAnEarlierDeadline() {
        var holder = new ConnectionHolder(mock(Connection.class));
        TransactionSynchronizationManager.bindResource(source, holder);
        budget.start();
        try {
            holder.setTimeoutInSeconds(60);
            budget.afterBegin(null, new IllegalStateException());
            assertThat(holder.getDeadline().getTime()).isGreaterThan(System.currentTimeMillis() + 1000);
            budget.afterBegin(null, null);
            assertThat(holder.getDeadline().getTime()).isLessThanOrEqualTo(System.currentTimeMillis() + 1000);
            holder.setTimeoutInMillis(0);
            var expired = holder.getDeadline();
            budget.afterBegin(null, null);
            assertThat(holder.getDeadline()).isSameAs(expired);
        } finally {
            budget.clear();
            TransactionSynchronizationManager.unbindResource(source);
        }
    }

    /** 模拟认证和业务的独立短读。内层中断前拒绝借用，原事务恢复，异常后下一次请求不受影响。 */
    @Test
    void restoresOuterAndClearsTheSameThreadAfterFailure() throws Exception {
        var first = mock(Connection.class);
        var second = mock(Connection.class);
        when(source.getConnection()).thenReturn(first, second);
        manager.addListener(budget);
        var tx = new TransactionTemplate(manager);
        tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        var fault = new IllegalStateException("查询失败");
        assertThatThrownBy(() -> filter.doFilter(request("GET", SEARCH), new MockHttpServletResponse(), (req, res) ->
                tx.executeWithoutResult(outer -> {
                    var holder = current();
                    assertThat(holder.hasTimeout()).isTrue();
                    tx.executeWithoutResult(inner -> {
                        assertThat(current()).isNotSameAs(holder);
                        assertThat(current().hasTimeout()).isTrue();
                    });
                    assertThat(current()).isSameAs(holder);
                    Thread.currentThread().interrupt();
                    try {
                        assertThatThrownBy(() -> tx.executeWithoutResult(inner -> fail("不应继续读取")))
                                .isInstanceOf(QueryTimeoutException.class);
                        assertThat(current()).isSameAs(holder);
                    } finally {
                        Thread.interrupted();
                    }
                    throw fault;
                }))).isSameAs(fault);
        verify(source, times(2)).getConnection();
        verify(first).rollback();
        verify(first).close();
        verify(second).close();
        assertThat(current()).isNull();
        assertThat(TransactionSynchronizationManager.isSynchronizationActive()).isFalse();

        for (String path : List.of(SEARCH.replace("/search", "/active"), SEARCH)) {
            filter.doFilter(request(path.equals(SEARCH) ? "POST" : "GET", path), new MockHttpServletResponse(),
                    (req, res) -> tx.executeWithoutResult(status -> assertThat(current().hasTimeout()).isFalse()));
        }
        assertThat(current()).isNull();
    }

    /** 所有历史读取从认证前开始受保护。原查号和同线程后续请求不受影响。 */
    @Test
    void limitsAllHistoryThroughAuthenticationAndClearsTheDeadline() throws Exception {
        when(source.getConnection()).thenAnswer(call -> mock(Connection.class));
        manager.addListener(budget);
        var tx = new TransactionTemplate(manager);
        for (String method : List.of("GET", "HEAD")) {
            for (String view : List.of("retained", "pending", "")) {
                var request = request(method, SEARCH.replace("/search", "/history"));
                if (!view.isEmpty()) {
                    request.addHeader("X-Grant-View", view);
                }
                filter.doFilter(request, new MockHttpServletResponse(), (req, res) ->
                        tx.executeWithoutResult(status -> assertThat(current().hasTimeout()).isTrue()));
                assertThat(current()).isNull();
                tx.executeWithoutResult(status -> assertThat(current().hasTimeout()).isFalse());
            }
        }
        var result = request("GET", SEARCH.replace("/search", "/result"));
        filter.doFilter(result, new MockHttpServletResponse(), (req, res) ->
                tx.executeWithoutResult(status -> assertThat(current().hasTimeout()).isFalse()));
    }

    private ConnectionHolder current() {
        return (ConnectionHolder) TransactionSynchronizationManager.getResource(source);
    }

    private static MockHttpServletRequest request(String method, String path) {
        var request = new MockHttpServletRequest(method, path);
        request.setServletPath(path);
        request.addHeader("Authorization", "test");
        return request;
    }
}
