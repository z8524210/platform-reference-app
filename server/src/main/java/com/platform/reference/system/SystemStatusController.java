package com.platform.reference.system;

import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 向已通过在线认证的浏览器提供当前服务的只读状态。
 */
@RestController
public class SystemStatusController {

    /**
     * 返回当前正在处理请求的应用标识和状态，仅表明 HTTP 入口可用。
     *
     * @return 非空的服务状态，控制器不额外查询数据库或改变应用状态
     */
    @GetMapping(path = "/api/system/status", produces = MediaType.APPLICATION_JSON_VALUE)
    public SystemStatus status() {
        return new SystemStatus("platform-reference-app", "UP");
    }

    /**
     * 受保护工程状态接口对当前用户展示的数据。
     *
     * @param application 固定的公开应用标识
     * @param status      当前 HTTP 入口的状态，成功响应时为 UP
     */
    public record SystemStatus(String application, String status) {
    }
}
