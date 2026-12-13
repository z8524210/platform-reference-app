package com.platform.bootstrap;

import com.mysql.cj.exceptions.SSLParamsException;
import com.mysql.cj.exceptions.UnableToConnectException;
import com.mysql.cj.jdbc.JdbcConnection;

import javax.net.ssl.SSLException;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.Locale;
import java.util.Set;

import static com.platform.bootstrap.Problem.require;

/** 预检和子进程共享不可追加参数的本机连接目标，秘密另行短时提供。 */
record Database(String port, String name, String user) {
    /** 输入端口后立即验证，避免无效端口仍然询问账号和密码。 */
    static String validPort(String port) {
        require(port.matches("[1-9][0-9]{0,4}") && Integer.parseInt(port) <= 65535,
                "端口范围 1–65535，无前导零");
        return port;
    }

    /** 限制 URL 组成部分，拒绝已知管理员及日常运行账号。 */
    Database {
        validPort(port);
        require(name.matches("[a-zA-Z0-9_]{1,64}"), "库名限 1–64 位 ASCII 字母、数字、下划线");
        require(user.matches("[a-zA-Z0-9_.-]{1,32}") && !Set.of("root", "runtime", "reference_runtime", "dba")
                .contains(user.toLowerCase(Locale.ROOT)), "请使用专用开户账号，禁止 DBA 及运行账号");
    }

    /** 禁止降级，限定连接和读取超时。 */
    String url() {
        return "jdbc:mysql://127.0.0.1:" + port + "/" + name
                + "?sslMode=REQUIRED&connectTimeout=5000&socketTimeout=10000&allowLoadLocalInfile=false";
    }

    /** 只验证访问及查询，禁止 Spring 二次解释密码中的占位符。 */
    void preflight(char[] password) {
        String secret = new String(password);
        require(!secret.isEmpty() && !secret.contains("${"), "数据库密码不能为空或含属性占位符");
        DeadlineTools.await(() -> {
            probe(secret);
            return true;
        }, 15, new Problem("DB_CONNECTION_TIMEOUT", "预检超过 15 秒，请核对服务端"),
                new Problem("DB_CHECK_FAILED", "请核对 JDBC 驱动和数据库"));
    }

    /** 检查实际 TLS 状态，不执行业务 SQL 或权限探测。 */
    private void probe(String password) {
        boolean querying = false;
        try (var connection = DriverManager.getConnection(url(), user, password)) {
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
        for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
            if (cause instanceof SSLException || cause instanceof SSLParamsException)
                return new Problem("DB_TLS_FAILED", "请检查服务端 TLS 配置");
            // 26.10 在 MySQL 8 服务未声明 SSL 能力时以 08001 拒绝 REQUIRED，
            // 不同于网络通讯失败的 08S01。非兼容服务也可能缺少其它必需握手能力。
            if (cause instanceof UnableToConnectException && "08001".equals(failure.getSQLState()))
                return new Problem("DB_TLS_FAILED", "无法完成 REQUIRED 握手，请核对服务端 TLS 和 MySQL 版本");
            if (cause instanceof SocketTimeoutException || cause instanceof java.sql.SQLTimeoutException)
                return new Problem("DB_CONNECTION_TIMEOUT", "网络或数据库响应超时");
            if (cause instanceof ConnectException) return new Problem("DB_CONNECTION_FAILED", "请核对本机端口和服务状态");
        }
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
