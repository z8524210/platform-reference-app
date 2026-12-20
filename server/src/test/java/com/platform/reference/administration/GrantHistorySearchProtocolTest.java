package com.platform.reference.administration;

import java.util.List;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantHistoryFixture;
import com.platform.reference.iam.authorization.GrantOperations;
import com.platform.reference.iam.authorization.GrantOperations.CountedHistory;
import com.platform.reference.iam.authorization.GrantOperations.HistoryPage;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import static com.platform.reference.administration.GrantProtocol.*;
import static org.assertj.core.api.Assertions.*;

/** 按真实控制器和全局参数检查验证新增查询。旧入口的请求与响应另有固定断言。 */
class GrantHistorySearchProtocolTest {
    private final AdministrationWebAdvice advice = new AdministrationWebAdvice();
    private final GrantHistoryFixture fixture = new GrantHistoryFixture();
    private final GrantOperations operations = fixture.emptyHistory();
    private final ObjectMapper mapper = new ObjectMapper();
    private final GrantOperationController controller = new GrantOperationController(null, operations, null, mapper);

    /** 仅回显传入的合法条件。快速查询即使查空也不附加计数元数据。 */
    @Test
    void returnsOnlyTheFastPageWhenRequested() throws Exception {
        var request = search("fast", "position", "first");
        request.addHeader(DIRECTORY, "current");
        request.addParameter("from", "2024-02-29");
        request.addParameter("action", "REVOKE_ROLE");
        var response = execute(request);
        assertThat(mapper.readTree(mapper.writeValueAsBytes(response))).isEqualTo(mapper.readTree("""
                {"mode":"fast","from":"2024-02-29","action":"REVOKE_ROLE","position":"first",
                 "items":[],"hasNext":false,"currentUsers":[]}
                """));
        assertThat(response.toString()).doesNotContain("2024", "REVOKE");
    }

    /** 零条可查看首页，其他页显式报告失效。大整数永远按十进制字符串传送。 */
    @Test
    void distinguishesAnEmptyResultFromAnExpiredPage() throws Exception {
        var empty = new HistoryPage(List.of(), false, null);
        for (long number : List.of(1L, 2L, 461168601842738791L)) {
            var request = search("exact", "page", Long.toString(number));
            request.addParameter("to", "9999-12-31");
            var result = execute(request);
            assertThat(mapper.readTree(mapper.writeValueAsBytes(result))).isEqualTo(mapper.readTree("""
                    {"mode":"exact","page":"%d","to":"9999-12-31","items":[],"hasNext":false,
                     "total":"0","totalPages":"0","outOfRange":%s}
                    """.formatted(number, number > 1)));
        }
        assertThat(new CountedHistory(empty, 20).pages()).isEqualTo(1);
        assertThat(new CountedHistory(empty, 21).pages()).isEqualTo(2);
        assertThat(new CountedHistory(empty, Long.MAX_VALUE).pages()).isEqualTo(461168601842738791L);
    }

    /** 有超过五十页的合法匹配项仍需完整计数，不能以开放页数冒充总页数。 */
    @Test
    void distinguishesTotalPagesFromTheNavigationLimit() {
        var page = new HistoryPage(List.of(), false, null);
        var result = new CountedHistory(page, 1001);
        assertThat(result.pages()).isEqualTo(51);
        assertThat(result.outOfRange(50)).isFalse();
        assertThat(result.outOfRange(51)).isTrue();
        assertThat(new CountedHistory(page, 30).outOfRange(3)).isTrue();
    }

    /** 缺头、互斥参数、重复或未知条件一律在读库前失败，不拼凑其他窗口的定位。 */
    @Test
    void rejectsAmbiguousModesAndParametersBeforeQuerying() {
        for (var value : List.of("", " ", "+1", "-1", "00", "01", "0", "1.0", "1,2", "9".repeat(19))) {
            reject(search("exact", "page", value));
        }
        for (var value : List.of("2023-02-29", "0999-12-31", "", "2026-1-1", "2024-01-01Z", "2025-13-01")) {
            var request = search("fast", "position", "first");
            request.addParameter("from", value);
            reject(request);
        }
        for (var value : List.of("READ_ROLE", "ALL", "", "revoke_role", "REVOKE_ROLE,ASSIGN_ROLE")) {
            var request = search("exact", "page", "1");
            request.addParameter("action", value);
            reject(request);
        }
        for (var name : List.of("page", "position", "actor", "pageSize", "subjectId", "mode")) {
            var request = search("exact", "page", "1");
            request.addParameter(name, "1");
            reject(request);
        }
        var reversed = search("fast", "position", "first");
        reversed.addParameter("from", "2026-11-01");
        reversed.addParameter("to", "2026-10-31");
        reject(reversed);
        for (var request : List.of(search("fast", "position", "first"), search("exact", "page", "1"))) {
            request.addHeader(AFTER, "C" + "a".repeat(32));
            reject(request);
        }
        for (var name : List.of(DIRECTORY, AFTER)) {
            var request = search("fast", "position", name.equals(AFTER) ? "after" : "first");
            var value = name.equals(AFTER) ? "C" + "a".repeat(32) : "current";
            request.addHeader(name, value);
            assertThatCode(() -> advice.checkParameters(request)).doesNotThrowAnyException();
            request.addHeader(name, value);
            assertThatThrownBy(() -> advice.checkParameters(request)).isInstanceOf(CoreException.class);
            reject(request);
        }
        var body = search("exact", "page", "1");
        body.setContent(new byte[]{1});
        reject(body);
        reject(search("fast", "position", "after"));
        reject(search("fast", "page", "1"));
        reject(search("exact", "position", "first"));
        reject(search("FAST", "position", "first"));
        fixture.verifyNotRead();
    }

    /** 仅显式协商后回显当前列表及实际位置。 */
    @Test
    void echoesOnlyTheNegotiatedViewAndSeparatesRecovery() throws Exception {
        var history = new MockHttpServletRequest("GET", ROOT + "/operations/history");
        advice.checkParameters(history);
        assertThat(mapper.readTree(mapper.writeValueAsBytes(controller.history(history))))
                .isEqualTo(mapper.readTree("{\"items\":[],\"hasNext\":false}"));
        history.addHeader(VIEW, "retained");
        advice.checkParameters(history);
        var first = mapper.readTree(mapper.writeValueAsBytes(controller.history(history)));
        assertThat(first).isEqualTo(mapper.readTree("""
                {"items":[],"hasNext":false,"view":"retained","position":"first"}
                """));
        var pending = new MockHttpServletRequest("GET", ROOT + "/operations/history");
        pending.addHeader(VIEW, "pending");
        pending.addHeader(DIRECTORY, "current");
        advice.checkParameters(pending);
        assertThat(mapper.readTree(mapper.writeValueAsBytes(controller.history(pending)))).isEqualTo(mapper.readTree("""
                {"items":[],"hasNext":false,"view":"pending","position":"first","currentUsers":[]}
                """));
        var request = search("exact", "page", "1");
        request.addHeader(VIEW, "retained");
        var counted = mapper.readTree(mapper.writeValueAsBytes(execute(request)));
        assertThat(counted.path("view").textValue()).isEqualTo("retained");
        assertThat(counted.has("earlierPending")).isFalse();
    }

    /** 不能把专用待核视图混入日期与动作查询，重复头和其他入口一律拒绝。 */
    @Test
    void rejectsInvalidNegotiationBeforeCallingTheDirectory() {
        for (String value : List.of("pending", "", "recent", "Retained", "retained,retained", "all")) {
            var query = search("fast", "position", "first");
            query.addHeader(VIEW, value);
            reject(query);
        }
        for (String name : List.of("recent", "active", "result", "history")) {
            var request = new MockHttpServletRequest("GET", ROOT + "/operations/" + name);
            request.addHeader(VIEW, "retained");
            if (name.equals("history")) {
                request.addHeader(VIEW, "retained");
            }
            assertThatThrownBy(() -> advice.checkParameters(request)).isInstanceOf(CoreException.class);
        }
        fixture.verifyNotRead();
    }

    private static MockHttpServletRequest search(String mode, String name, String value) {
        var request = new MockHttpServletRequest("GET", ROOT + "/operations/search");
        request.addParameter("mode", mode);
        request.addParameter(name, value);
        return request;
    }

    private GrantHistoryResponse execute(MockHttpServletRequest request) {
        advice.checkParameters(request);
        return controller.search(request);
    }

    private void reject(MockHttpServletRequest request) {
        assertThatThrownBy(() -> execute(request)).isInstanceOf(CoreException.class);
    }
}
