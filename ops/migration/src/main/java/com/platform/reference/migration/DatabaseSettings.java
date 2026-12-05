package com.platform.reference.migration;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Locale;
import java.util.Properties;
import java.util.Set;

/** 部署连接配置。仅在清单非空的数据库操作中读取，异常消息不包含属性值或驱动原文。 */
final class DatabaseSettings {
    final String schema;
    final String url;
    final String username;
    final String password;

    private DatabaseSettings(String schema, String url, String username, String password) {
        this.schema = schema;
        this.url = url;
        this.username = username;
        this.password = password;
    }

    /** 环境变量覆盖 JAR 同级或 MIGRATION_CONFIG 指定的 UTF-8 文件，显式文件缺失即拒绝。 */
    static DatabaseSettings read() throws Exception {
        String override = System.getenv("MIGRATION_CONFIG");
        Path jar = Path.of(MigrationJob.class.getProtectionDomain().getCodeSource().getLocation().toURI());
        Path file = override == null ? jar.resolveSibling("migration.properties") : Path.of(override);
        Properties properties = new Properties();
        if (override != null || !Files.notExists(file)) {
            try (var reader = Files.newBufferedReader(file, StandardCharsets.UTF_8)) {
                properties.load(reader);
            } catch (IOException | IllegalArgumentException e) {
                throw new MigrationJob.Rejected("无法读取数据库配置文件，请核对 MIGRATION_CONFIG 或 JAR 同级配置");
            }
        }
        MigrationJob.require(Set.of("migration.schema", "migration.url", "migration.username")
                .containsAll(properties.stringPropertyNames()), "数据库配置文件含不支持的键，只允许 schema、url、username");
        String schema = setting(properties, "schema");
        String url = setting(properties, "url");
        String username = setting(properties, "username");
        // 只接受明确的单主机连接，部署锁和 Flyway 的所有会话必须指向同一实例。
        MigrationJob.require(url.matches("jdbc:mysql://(?:[a-zA-Z0-9._-]+|\\[[0-9a-fA-F:]+\\])(?::[0-9]+)?/[^?/#]+(?:\\?[^#]*)?"),
                "需要单主机、指定数据库的 MySQL JDBC URL");
        // 拒绝 URL 内嵌凭据及改变会话身份、默认库、插件或语句的参数。常用 TLS/时区参数可以显式配置。
        Set<String> options = Set.of("sslmode", "allowpublickeyretrieval", "connectiontimezone",
                "forceconnectiontimezonetosession", "characterencoding", "connecttimeout", "sockettimeout",
                "enabledtlsprotocols", "tlsversions", "trustcertificatekeystoreurl", "trustcertificatekeystoretype");
        int query = url.indexOf('?');
        if (query >= 0) {
            for (String pair : url.substring(query + 1).split("&", -1)) {
                int equal = pair.indexOf('=');
                MigrationJob.require(equal > 0 && options.contains(pair.substring(0, equal).toLowerCase(Locale.ROOT)),
                        "JDBC URL 含未批准的连接参数");
            }
        }
        MigrationJob.require(!username.equalsIgnoreCase("root"), "请使用专用迁移账号");
        String password = System.getenv("MIGRATION_PASSWORD");
        if (password == null && System.console() != null) {
            char[] secret = System.console().readPassword("迁移账号密码：");
            if (secret != null) {
                try {
                    password = new String(secret);
                } finally {
                    Arrays.fill(secret, '\0');
                }
            }
        }
        MigrationJob.require(password != null && !password.isBlank(), "缺少 MIGRATION_PASSWORD；交互输入需要本地终端");
        return new DatabaseSettings(schema, url, username, password);
    }

    /** 已设置但为空的高优先级变量也视为配置错误，避免意外退回其他目标。 */
    private static String setting(Properties properties, String key) {
        String env = "MIGRATION_" + key.toUpperCase(Locale.ROOT);
        String value = System.getenv(env);
        if (value == null) {
            value = properties.getProperty("migration." + key);
        }
        MigrationJob.require(value != null && !value.isBlank(), "缺少 " + env + " 或 migration." + key);
        return value;
    }
}
