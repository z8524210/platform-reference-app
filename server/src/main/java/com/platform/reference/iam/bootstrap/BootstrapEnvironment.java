package com.platform.reference.iam.bootstrap;

import org.springframework.boot.context.event.ApplicationEnvironmentPreparedEvent;
import org.springframework.boot.env.EnvironmentPostProcessorApplicationListener;
import org.springframework.boot.env.OriginTrackedMapPropertySource;
import org.springframework.boot.env.PropertiesPropertySourceLoader;
import org.springframework.boot.env.PropertySourceLoader;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.context.ApplicationListener;
import org.springframework.core.Ordered;
import org.springframework.core.env.EnumerablePropertySource;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.io.ClassPathResource;

import java.io.IOException;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** 工具子进程专用。保留 Boot 的 Profile 选择与应用标识，隔离日常运行的装配、连接池和日志配置。 */
final class BootstrapEnvironment implements ApplicationListener<ApplicationEnvironmentPreparedEvent>, Ordered {
    private final String profile;

    /** 在 Boot 解析导入之前，按同一类路径位置、文件格式核对基础和所选 Profile 的所有文档。 */
    BootstrapEnvironment(String profile) throws IOException {
        if (profile == null || !profile.matches("[a-zA-Z0-9](?:[a-zA-Z0-9._-]*[a-zA-Z0-9])?")) {
            throw new IllegalArgumentException("开户仅允许单个部署环境");
        }
        this.profile = profile;
        for (PropertySourceLoader loader : List.of(new PropertiesPropertySourceLoader(), new YamlPropertySourceLoader())) {
            for (String extension : loader.getFileExtensions()) {
                checkResource(loader, "application." + extension);
                checkResource(loader, "application-" + profile + "." + extension);
            }
        }
    }

    /** 不让 import、include 或分组在初始化器执行前加载其他配置。拒绝列表及宽松绑定拼写。 */
    private static void checkResource(PropertySourceLoader loader, String name) throws IOException {
        var resource = new ClassPathResource(name);
        if (!resource.exists()) return;
        for (var document : loader.load(name, resource)) {
            if (!(document instanceof EnumerablePropertySource<?> source)) throw new IllegalStateException();
            for (String key : source.getPropertyNames()) {
                String normalized = key.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", "");
                if (normalized.startsWith("springconfigimport") || normalized.startsWith("springprofiles")) {
                    throw new IllegalArgumentException("开户禁止导入配置或扩展 Profile");
                }
            }
        }
    }

    /** 在 ConfigData 完成选择后、日志初始化及 SpringApplication 属性绑定前收敛配置。 */
    @Override
    public int getOrder() {
        return EnvironmentPostProcessorApplicationListener.DEFAULT_ORDER + 1;
    }

    /** 不合并日常配置里的 Hikari Map。数据源（含 JDBC 属性）仅来自工具从空环境设置的固定字段。 */
    @Override
    public void onApplicationEvent(ApplicationEnvironmentPreparedEvent event) {
        var environment = event.getEnvironment();
        if (!Arrays.equals(environment.getActiveProfiles(), new String[]{profile})) {
            throw new IllegalStateException("实际环境与确认不符");
        }
        var sources = environment.getPropertySources();
        for (var source : sources) {
            if (!(source instanceof OriginTrackedMapPropertySource fields)) continue;
            Map<String, Object> selected = new HashMap<>();
            for (String key : fields.getPropertyNames()) {
                if (key.startsWith("reference.")) selected.put(key, fields.getProperty(key));
                if (key.equals("spring.application.name") && fields.getProperty(key) instanceof String name
                        && name.matches("[a-zA-Z0-9_.-]+")) {
                    selected.put(key, name);
                }
            }
            sources.replace(source.getName(), new MapPropertySource(source.getName(), selected));
        }
        // Map 键须保留驱动要求的大小写，不能直接依赖环境变量的宽松绑定。
        String password = System.getenv("REFERENCE_BOOTSTRAP_TRUST_PASSWORD");
        if (password != null) {
            sources.addFirst(new MapPropertySource("deploymentTrust", Map.of(
                    "spring.datasource.hikari.data-source-properties[trustCertificateKeyStorePassword]", password)));
        }
    }
}
