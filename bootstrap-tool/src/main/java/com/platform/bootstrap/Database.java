package com.platform.bootstrap;

import com.mysql.cj.exceptions.SSLParamsException;
import com.mysql.cj.exceptions.UnableToConnectException;
import com.mysql.cj.jdbc.JdbcConnection;

import javax.net.ssl.SSLException;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.Arrays;
import java.util.Locale;
import java.util.Properties;
import java.util.Set;

import static com.platform.bootstrap.Problem.require;

/** 预检、确认与子进程共用的不可变计划。仅字面 127.0.0.1 适用本机策略。 */
record Database(String profile, String host, String port, String name, String user, TrustStore trust) {
    static final String LOCAL = "127.0.0.1";
    static final String DEFAULT_PROFILE = "local";
    static final String DEFAULT_PORT = "3306";

    /** 保持默认本机调用。 */
    Database(String port, String name, String user) {
        this(DEFAULT_PROFILE, LOCAL, port, name, user, null);
    }

    /** 单个适用于配置文件名的 Profile，禁止表达式、路径、空白及属性占位符。 */
    static String validProfile(String profile) {
        require(profile.matches("[a-zA-Z0-9](?:[a-zA-Z0-9._-]*[a-zA-Z0-9])?"),
                "Spring Profile 须以字母或数字起止，中间仅可另用点、横线、下划线");
        return profile;
    }

    /** 先校验文本再交驱动解析，避免 DNS 解析结果、简写 IP 或多主机语法改变 TLS 策略。 */
    static String validHost(String host) {
        String message = "数据库地址须为标准 IPv4 或 ASCII DNS 主机名，不含端口、协议或参数";
        require(host.length() <= 253, message);
        String[] labels = host.split("[.]", -1);
        if (host.matches("[0-9.]+")) {
            require(labels.length == 4, message);
            for (String part : labels) {
                require(part.matches("0|[1-9][0-9]{0,2}") && Integer.parseInt(part) <= 255, message);
            }
        } else {
            for (String label : labels) {
                require(label.matches("[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"), message);
            }
        }
        return host;
    }

    /** 本机不接受会让操作者误以为已验证身份的信任参数。 */
    static Database plan(String profile, String host, String port, String name, String user, String store) {
        validHost(host);
        require(!LOCAL.equals(host) || store == null, "127.0.0.1 不校验身份，不能指定信任库");
        return new Database(profile, host, port, name, user, LOCAL.equals(host) ? null : TrustStore.inspect(store));
    }

    /** 输入端口后立即验证，避免无效端口仍然询问账号和密码。 */
    static String validPort(String port) {
        require(port.matches("[1-9][0-9]{0,4}") && Integer.parseInt(port) <= 65535,
                "端口范围 1–65535，无前导零");
        return port;
    }

    /** 限制 URL 组成部分，拒绝已知管理员及日常运行账号。 */
    Database {
        validProfile(profile);
        validHost(host);
        require(LOCAL.equals(host) == (trust == null), "TLS 信任配置与地址不一致");
        validPort(port);
        require(name.matches("[a-zA-Z0-9_]{1,64}"), "库名限 1–64 位 ASCII 字母、数字、下划线");
        require(user.matches("[a-zA-Z0-9_.-]{1,32}") && !Set.of("root", "runtime", "reference_runtime", "dba")
                .contains(user.toLowerCase(Locale.ROOT)), "请使用专用开户账号，禁止 DBA 及运行账号");
    }

    /** 域名即使解析到回环也必须验证服务端身份。 */
    String tlsMode() {
        return trust == null ? "REQUIRED" : "VERIFY_IDENTITY";
    }

    /** 确认和预检均明确说明信任边界。 */
    String security() {
        return "TLS " + tlsMode() + " · " + (trust == null
                ? "仅可信本机，不验证证书身份，勿用于远程转发" : trust.summary());
    }

    /** 禁止降级，限定连接和读取超时。 */
    String url() {
        return "jdbc:mysql://" + host + ":" + port + "/" + name + "?sslMode=" + tlsMode()
                + "&connectTimeout=5000&socketTimeout=10000&allowLoadLocalInfile=false"
                + (trust == null ? "" : trust.parameters());
    }

    /** 只验证访问及查询，禁止 Spring 二次解释密码中的占位符。 */
    void preflight(Secrets secrets) {
        String secret = new String(secrets.database);
        require(!secret.isEmpty() && !secret.contains("${"), "数据库密码不能为空或含属性占位符");
        if (trust != null) trust.validate(secrets.store);
        var properties = new Properties();
        properties.setProperty("user", user);
        properties.setProperty("password", secret);
        if (trust != null && trust.custom()) {
            String password = new String(secrets.store);
            require(!password.contains("${"), "信任库密码不能含属性占位符");
            properties.setProperty("trustCertificateKeyStorePassword", password);
        }
        DeadlineTools.await(() -> {
            probe(properties);
            return true;
        }, 15, new Problem("DB_CONNECTION_TIMEOUT", "预检超过 15 秒，请核对服务端"),
                new Problem("DB_CHECK_FAILED", "请核对 JDBC 驱动和数据库"));
        if (trust != null) trust.recheck();
    }

    /** 检查实际 TLS 状态，不执行业务 SQL 或权限探测。 */
    private void probe(Properties properties) {
        boolean querying = false;
        try (var connection = DriverManager.getConnection(url(), properties)) {
            if (!connection.unwrap(JdbcConnection.class).getSession().isSSLEstablished()) {
                throw new Problem("DB_TLS_FAILED", "未建立加密连接");
            }
            querying = true;
            try (var statement = connection.createStatement(); var results = statement.executeQuery("SELECT 1")) {
                if (!results.next() || results.getInt(1) != 1 || results.next()) {
                    throw new Problem("DB_QUERY_FAILED", "查询结果不符");
                }
            }
        } catch (SQLException e) {
            throw diagnose(e, querying);
        }
    }

    /** 依据驱动错误号及异常类型分类，未知故障不猜测密码或权限。 */
    static Problem diagnose(SQLException failure, boolean querying) {
        boolean tls = false;
        for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
            if (cause instanceof SSLException || cause instanceof SSLParamsException)
                tls = true;
            if (cause instanceof java.security.cert.CertificateException
                    && Arrays.stream(cause.getStackTrace()).anyMatch(frame -> frame.getClassName()
                    .equals("com.mysql.cj.protocol.ExportControlled$HostnameChecker") && frame.getMethodName().equals("match"))) {
                return new Problem("DB_IDENTITY_FAILED", "证书身份校验失败，请用匹配域名或请 DBA 配置匹配 IP 的证书");
            }
            if (cause instanceof java.security.cert.CertPathBuilderException
                    || cause instanceof java.security.cert.CertPathValidatorException) {
                return new Problem("DB_CERT_UNTRUSTED", "证书链验证失败，请核对 CA、有效期和信任库");
            }
            if (cause instanceof java.net.UnknownHostException)
                return new Problem("DB_CONNECTION_FAILED", "数据库地址无法解析，请核对主机名和 DNS");
            // 26.10 在 MySQL 8 服务未声明 SSL 能力时以 08001 拒绝 REQUIRED，
            // 不同于网络通讯失败的 08S01。非兼容服务也可能缺少其它必需握手能力。
            if (cause instanceof UnableToConnectException && "08001".equals(failure.getSQLState()))
                return new Problem("DB_TLS_FAILED", "无法完成加密握手，请核对服务端 TLS 和 MySQL 版本");
            if (cause instanceof SocketTimeoutException || cause instanceof java.sql.SQLTimeoutException)
                return new Problem("DB_CONNECTION_TIMEOUT", "网络或数据库响应超时");
            if (cause instanceof ConnectException || cause instanceof java.net.NoRouteToHostException)
                return new Problem("DB_CONNECTION_FAILED", "请核对网络路由、端口和服务状态");
        }
        if (tls) return new Problem("DB_TLS_FAILED", "TLS 握手失败，请核对服务端 TLS、证书和信任配置");
        return switch (failure.getErrorCode()) {
            case 1044 -> new Problem("DB_ACCESS_DENIED", "请联系 DBA 核对目标库授权");
            case 1045, 1130, 3118 -> new Problem("DB_AUTH_FAILED", "请核对专用账号、密码、锁定状态及 Docker 来源 Host");
            case 1049 -> new Problem("DB_NOT_FOUND", "请核对库名和部署记录");
            case 2026, 3159 -> new Problem("DB_TLS_FAILED", "请核对服务端 TLS 配置");
            case 2002, 2003 -> new Problem("DB_CONNECTION_FAILED", "请核对端口和网络");
            default -> querying ? new Problem("DB_QUERY_FAILED", "SELECT 1 或连接关闭失败")
                    : new Problem("DB_CHECK_FAILED", "请核对驱动和服务状态");
        };
    }
}
