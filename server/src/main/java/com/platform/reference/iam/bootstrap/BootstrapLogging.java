package com.platform.reference.iam.bootstrap;

import java.util.Map;

import org.springframework.boot.context.event.ApplicationEnvironmentPreparedEvent;
import org.springframework.boot.env.EnvironmentPostProcessorApplicationListener;
import org.springframework.context.ApplicationListener;
import org.springframework.core.Ordered;
import org.springframework.core.env.MapPropertySource;

/** 仅注册在独立非 Web 开户作业。保护标准流，不把日常日志配置、启动分析或 SQL 参数带入机器协议。 */
final class BootstrapLogging implements ApplicationListener<ApplicationEnvironmentPreparedEvent>, Ordered {

    private static final String CONFIGURATION = "com/platform/reference/iam/bootstrap/logback-bootstrap.xml";

    /** 在创建 SpringApplication 前保护首次日志初始化。配置文件加载中断时，Boot 的日志监听器尚未接管。 */
    static void prepareStandaloneProcess() {
        // 仅 --bootstrap-admin 独占 JVM 入口调用，该进程完成后直接退出，不在日常 Web 路径注册。
        System.setProperty("logback.configurationFile", CONFIGURATION);
    }

    /** 在配置加载前加入专用属性，使 Boot 初始化日志系统前已有受控配置。 */
    @Override
    public int getOrder() {
        return EnvironmentPostProcessorApplicationListener.DEFAULT_ORDER - 1;
    }

    /** 不替换数据源及授权设置。无控制台和文件追加器，两个框架的启动图案也不占用回执预算。 */
    @Override
    public void onApplicationEvent(ApplicationEnvironmentPreparedEvent event) {
        event.getEnvironment().getPropertySources().addFirst(new MapPropertySource("bootstrapProtocol", Map.of(
                "logging.config", "classpath:" + CONFIGURATION,
                "logging.level.root", "OFF",
                "spring.main.banner-mode", "off",
                "spring.main.log-startup-info", false,
                "mybatis-plus.global-config.banner", false)));
    }
}
