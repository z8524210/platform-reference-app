package com.platform.reference.iam.bootstrap;

import com.platform.capability.auth.api.service.AuthAuthenticationService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.zaxxer.hikari.HikariDataSource;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationListener;
import org.springframework.web.context.WebApplicationContext;

import java.util.Arrays;

/** 仅注入隔离验收包。在 User 调用之前检查已刷新上下文和真实连接池，不记录任何属性值。 */
public final class ProfileFixture implements ApplicationListener<ApplicationReadyEvent> {
    @Override
    public void onApplicationEvent(ApplicationReadyEvent event) {
        var context = event.getApplicationContext();
        var env = context.getEnvironment();
        var pool = context.getBean(HikariDataSource.class);
        String url = System.getenv("SPRING_DATASOURCE_URL");
        if (!Arrays.equals(env.getActiveProfiles(), new String[]{"customer-a"})
                || !"selected".equals(env.getProperty("reference.fixture"))
                || context instanceof WebApplicationContext
                || !context.getBeansOfType(AuthAuthenticationService.class).isEmpty()
                || !context.getBeansOfType(PermissionManagementService.class).isEmpty()
                || !"never".equals(env.getProperty("spring.sql.init.mode"))
                || !"false".equals(env.getProperty("spring.flyway.enabled"))
                || !"false".equals(env.getProperty("spring.liquibase.enabled"))
                || !url.equals(env.getProperty("spring.datasource.url"))
                || !url.equals(pool.getJdbcUrl()) || !url.contains("sslMode=VERIFY_IDENTITY")
                || !pool.getUsername().equals(System.getenv("SPRING_DATASOURCE_USERNAME"))
                || !pool.getPassword().equals(System.getenv("SPRING_DATASOURCE_PASSWORD"))
                || !System.getenv("REFERENCE_BOOTSTRAP_TRUST_PASSWORD").equals(
                        pool.getDataSourceProperties().getProperty("trustCertificateKeyStorePassword"))
                || pool.getConnectionInitSql() != null
                || pool.getDataSourceProperties().containsKey("sslMode")) {
            throw new IllegalStateException("隔离 Profile 上下文不符");
        }
        // 由外部断言文件存在，防止探针未加载产生假阳性。
        try {
            java.nio.file.Files.createFile(java.nio.file.Path.of("/tmp/profile-ready"));
        } catch (java.io.IOException e) {
            throw new IllegalStateException(e);
        }
    }
}
