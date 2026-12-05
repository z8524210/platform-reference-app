package com.platform.reference;

import com.platform.reference.iam.bootstrap.BootstrapCommand;
import org.springframework.boot.SpringApplication;
import java.util.Arrays;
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
        if (Arrays.asList(args).contains("--bootstrap-admin")) {
            if (args.length != 1) {
                System.err.println("首次账户命令仅接受 --bootstrap-admin，密码通过控制台或标准输入提供");
                System.exit(2);
            }
            System.exit(BootstrapCommand.execute());
        }
        SpringApplication.run(ReferenceApplication.class, args);
    }
}
