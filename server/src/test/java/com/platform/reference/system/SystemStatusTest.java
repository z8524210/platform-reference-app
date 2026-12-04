package com.platform.reference.system;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 使用完整的 Servlet 装配验证状态协议，专用不可用数据库地址用于检验入口的独立性。 */
@SpringBootTest(properties = "spring.datasource.url=jdbc:mysql://127.0.0.1:1/status_http_test")
@AutoConfigureMockMvc
class SystemStatusTest {

    @Autowired
    private MockMvc mvc;

    /** 普通匿名 GET 只公开两项工程信息，响应外层和请求头携带同一个平台生成的标识。 */
    @Test
    void reportsPublicStatusWithPlatformEnvelopeAndTrace() throws Exception {
        var result = mvc.perform(get("/api/system/status").accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON));
        var traceId = result.andReturn().getResponse().getHeader("X-Request-Id");
        assertThat(traceId).matches("[0-9a-f]{32}");
        result.andExpect(content().json("""
                {"code":"0","message":"success","data":{"application":"platform-reference-app","status":"UP"},"traceId":"%s"}
                """.formatted(traceId), JsonCompareMode.STRICT));
    }

    /** POST 被 MVC 拒绝，返回平台公开的 405 错误、空 data 和匹配的请求标识。 */
    @Test
    void rejectsPostWithPlatformError() throws Exception {
        var result = mvc.perform(post("/api/system/status").accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isMethodNotAllowed())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON));
        var traceId = result.andReturn().getResponse().getHeader("X-Request-Id");
        assertThat(traceId).matches("[0-9a-f]{32}");
        result.andExpect(content().json("""
                {"code":"HTTP_405","message":"Method Not Allowed","data":null,"traceId":"%s"}
                """.formatted(traceId), JsonCompareMode.STRICT));
    }
}
