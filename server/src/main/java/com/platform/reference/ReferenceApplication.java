package com.platform.reference;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/** 启动单企业参考应用及其按需选装的平台 Starter。 */
@SpringBootApplication
public class ReferenceApplication {

    /**
     * 启动 HTTP 服务，配置绑定或组件装配失败时由 Spring 报告启动异常。
     *
     * @param args 非空的启动参数数组，允许为空数组
     */
    public static void main(String[] args) {
        SpringApplication.run(ReferenceApplication.class, args);
    }
}
