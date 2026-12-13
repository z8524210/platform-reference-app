package com.platform.bootstrap;

import java.io.File;
import java.io.IOException;
import java.nio.file.Path;
import java.time.ZoneId;
import java.util.Arrays;

import static com.platform.bootstrap.Problem.require;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 已确认的非秘密计划。工具不持有写库逻辑，只有目标应用能提交开户事务。 */
record BootstrapJob(ApplicationJar app, Database database, KeyTool keys, Approval approval) {
    /** 中断等待后仍由当前线程回收应用和临时授权。 */
    Outcome submit(Secrets secrets) {
        try (var signals = new JobSignals()) {
            return execute(secrets.database, secrets.account, secrets.store);
        }
    }

    /** 确认后复核全部外部输入，临时材料限当前一次调用。 */
    Outcome execute(char[] dbPassword, char[] password, char[] storePassword) {
        keys.recheck();
        require(app.equals(ApplicationJar.inspect(app.path().toString())), "应用或 Java 已变化，请重新选择并确认");
        Path directory = approval.directory();
        if (directory != null) {
            require(approval.equals(Approval.external(directory)), "批准信息已变更，请重新核对并确认");
        }
        if (database.trust() != null) database.trust().validate(storePassword);
        PrivateFile temporary = null;
        Outcome outcome = Outcome.UNKNOWN;
        try {
            if (directory == null) {
                temporary = new PrivateFile("reference-bootstrap-", Approval.FILE);
                temporary.write(approval.encode());
                directory = temporary.directory;
                var read = Approval.external(directory);
                require(Arrays.equals(approval.encode(), read.encode()), "临时批准文件回读不一致");
            }
            var builder = command(directory, dbPassword, storePassword);
            byte[] payload = (new String(password) + "\n").getBytes(UTF_8);
            try {
                if (Thread.currentThread().isInterrupted()) {
                    outcome = Outcome.CANCEL;
                } else {
                    System.err.println("正在调用应用，请等待开户回执…");
                    outcome = Outcome.classify(ChildProcess.run(builder, payload, 120), approval.id());
                }
            } finally {
                Arrays.fill(payload, (byte) 0);
                builder.environment().clear();
            }
        } catch (Problem e) {
            outcome = new Outcome(2, e.getMessage(), false);
        } catch (IOException e) {
            outcome = new Outcome(2, "准备批准文件或启动 Java 失败，请检查临时目录及 JVM 权限", false);
        } finally {
            if (temporary != null) {
                try {
                    temporary.close();
                    System.err.println("[PASS] 本轮临时授权已清理");
                } catch (IOException | Problem e) {
                    String warning = "\n临时授权清理未完成，请人工核验 /tmp/" + temporary.directory.getFileName();
                    outcome = new Outcome(outcome.code() == 0 ? 6 : 5,
                            (outcome.code() == 0 ? outcome.message() : Outcome.UNKNOWN.message()) + warning, false);
                }
            }
        }
        return outcome;
    }

    /** 从空环境构造非 Web 调用，锁定配置来源和两组数据源属性。 */
    private ProcessBuilder command(Path directory, char[] dbPassword, char[] storePassword) {
        // 清空环境会丢失 TZ。仅传递父 JVM 已解析的时区，保留子进程的环境隔离。
        var builder = new ProcessBuilder(app.java().toString(), "-Duser.timezone=" + ZoneId.systemDefault().getId(),
                "-jar", app.path().toString(), "--bootstrap-admin");
        builder.directory(new File("/"));
        var env = builder.environment();
        env.clear();
        env.put("PATH", "/usr/bin:/bin");
        env.put("LANG", System.getProperty("os.name").startsWith("Mac") ? "en_US.UTF-8" : "C.UTF-8");
        env.put("SPRING_CONFIG_LOCATION", "classpath:/");
        env.put("SPRING_PROFILES_ACTIVE", database.profile());
        env.put("SPRING_MAIN_WEBAPPLICATIONTYPE", "none");
        env.put("SPRING_FLYWAY_ENABLED", "false");
        env.put("SPRING_LIQUIBASE_ENABLED", "false");
        env.put("SPRING_SQL_INIT_MODE", "never");
        env.put("REFERENCE_DEPLOYMENT_DIR", directory.toString());
        String secret = new String(dbPassword);
        env.put("SPRING_DATASOURCE_URL", database.url());
        env.put("SPRING_DATASOURCE_USERNAME", database.user());
        env.put("SPRING_DATASOURCE_PASSWORD", secret);
        env.put("SPRING_DATASOURCE_HIKARI_JDBCURL", database.url());
        env.put("SPRING_DATASOURCE_HIKARI_USERNAME", database.user());
        env.put("SPRING_DATASOURCE_HIKARI_PASSWORD", secret);
        if (database.trust() != null && database.trust().custom()) {
            // Spring 的环境变量 Map 绑定会将键转成小写，应用端须保留 Connector/J 的属性原名。
            env.put("REFERENCE_BOOTSTRAP_TRUST_PASSWORD", new String(storePassword));
        }
        return builder;
    }
}
