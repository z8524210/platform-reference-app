package com.platform.reference.system;

import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 提供浏览器验证同源 HTTP 接线的只读入口。
 */
@RestController
public class SystemStatusController {

    /**
     * 返回当前正在处理请求的应用标识和状态，仅表明 HTTP 入口可用。
     *
     * @return 非空的公开状态，不访问数据库或改变应用状态
     */
    @GetMapping(path = "/api/system/status", produces = MediaType.APPLICATION_JSON_VALUE)
    public SystemStatus status() {
        return new SystemStatus("platform-reference-app", "UP");
    }

    /**
     * 工程状态接口的公开数据。
     *
     * @param application 固定的公开应用标识
     * @param status      当前 HTTP 入口的状态，成功响应时为 UP
     */
    public record SystemStatus(String application, String status) {
    }
}
