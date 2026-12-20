package com.platform.reference.administration;

import java.util.List;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperations.CurrentUser;
import com.platform.reference.iam.authorization.GrantOperations.HistoryPage;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 本人列表新旧协议共用路由，目录协商不得扩大请求参数或更改旧响应。 */
class GrantHistoryProtocolTest {
    private static final String OPERATIONS = "/api/admin/grants/v1/operations";
    private static final String HISTORY = OPERATIONS + "/history";
    private static final String DIRECTORY = "X-Reference-Grant-Directory";
    private final AdministrationWebAdvice advice = new AdministrationWebAdvice();

    /** 首页、续页均可独立选择目录，旧请求不要求新增头。 */
    @Test
    void acceptsOneExplicitDirectoryHeaderOnlyOnHistoryGet() {
        var request = new MockHttpServletRequest("GET", HISTORY);
        advice.checkParameters(request);
        request.addHeader("x-reference-grant-directory", "current");
        advice.checkParameters(request);
        request.addHeader("X-Grant-After", "A" + "1".repeat(32));
        advice.checkParameters(request);
        request.addHeader(DIRECTORY, "current");
        reject(request);
        var undeclared = new MockHttpServletRequest("GET", HISTORY);
        undeclared.addHeader("X-Grant-Directory", "current");
        reject(undeclared);
        for (String value : List.of("", "CURRENT", " current", "current ", "current,current", "17")) {
            var invalid = new MockHttpServletRequest("GET", HISTORY);
            invalid.addHeader(DIRECTORY, value);
            reject(invalid);
        }
        for (String other : List.of("recent", "result", "active", "seal")) {
            var invalid = new MockHttpServletRequest("GET", OPERATIONS + "/" + other);
            invalid.addHeader(DIRECTORY, "current");
            reject(invalid);
        }
        for (String method : List.of("HEAD", "POST", "PUT", "DELETE")) {
            var invalid = new MockHttpServletRequest(method, HISTORY);
            invalid.addHeader(DIRECTORY, "current");
            reject(invalid);
        }
        var register = new MockHttpServletRequest("POST", OPERATIONS);
        register.addHeader(DIRECTORY, "current");
        reject(register);
        var save = new MockHttpServletRequest("PUT", "/api/admin/grants/v1/users/17/roles/5");
        save.addHeader(DIRECTORY, "current");
        reject(save);
        var filter = new MockHttpServletRequest("GET", HISTORY);
        filter.addHeader(DIRECTORY, "current");
        filter.addParameter("subjectId", "17");
        reject(filter);
    }

    /** 未协商时完全省略。协商后即使无人可展示也必须是数组。 */
    @Test
    void preservesExactLegacyFieldsAndDistinguishesEmptyDirectory() throws Exception {
        var mapper = new ObjectMapper();
        var original = new HistoryPage(List.of(), false, null);
        var requested = new HistoryPage(List.of(), false, List.of());
        assertThat(mapper.readTree(mapper.writeValueAsBytes(original)))
                .isEqualTo(mapper.readTree("{\"items\":[],\"hasNext\":false}"));
        assertThat(mapper.readTree(mapper.writeValueAsBytes(requested)))
                .isEqualTo(mapper.readTree("{\"items\":[],\"hasNext\":false,\"currentUsers\":[]}"));
        var user = new CurrentUser("9007199254740993", "night_043", "值班人员");
        assertThat(mapper.readTree(mapper.writeValueAsBytes(user))).isEqualTo(mapper.readTree("""
                {"userId":"9007199254740993","username":"night_043","nickname":"值班人员"}
                """));
        assertThat(user.toString()).doesNotContain(user.userId(), user.username(), user.nickname());
    }

    private void reject(MockHttpServletRequest request) {
        assertThatThrownBy(() -> advice.checkParameters(request)).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isEqualTo(CoreErrorCode.INVALID_ARGUMENT));
    }
}
