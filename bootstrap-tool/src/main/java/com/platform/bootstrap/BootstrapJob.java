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
                    var child = ChildProcess.run(builder, payload, 120, BootstrapJob::transportFailure);
                    outcome = Outcome.classify(child, approval.id());
                    if (child != null && outcome.code() != 0) reportStage(child.out());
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

    /** 仅根据父进程实际观察到的采集事件解释为什么没有可信回执。 */
    private static void transportFailure(ChildProcess.Failure failure) {
        System.err.println(switch (failure) {
            case TIMEOUT -> "诊断提示：等待开户进程退出超时。";
            case INTERRUPTED -> "诊断提示：等待开户进程时收到中断。";
            case LIMIT -> "诊断提示：开户进程单路输出超过 1 MiB，整份输出不能作为回执。";
            case PIPE -> "诊断提示：开户进程管道传输或输出解码未完成。";
        });
    }

    /** 原始双流已经交给 Outcome。额外信息只用于排障，异常、缺失和重复标记均不授予重试。 */
    private static void reportStage(String output) {
        try {
            System.err.println("诊断提示：" + stageHint(output));
        } catch (RuntimeException ignored) {
            // 不让辅助解析和终端故障覆盖原结果。
        }
    }

    /** 只接受唯一且整行精确匹配的标记，旧客户无标记仍按原协议处理。 */
    static String stageHint(String output) {
        var markers = output.lines().filter(line -> line.startsWith("REFERENCE_BOOTSTRAP_STAGE="))
                .limit(2).toList();
        String unknown = "无法确认应用故障阶段，请核对进程退出状态和回执。";
        if (markers.size() != 1) return unknown;
        return switch (markers.get(0)) {
            case "REFERENCE_BOOTSTRAP_STAGE=APPROVAL" -> "请核对批准材料、挂载归属和权限。";
            case "REFERENCE_BOOTSTRAP_STAGE=INPUT" -> "请核对首账户密码输入通道及编码。";
            case "REFERENCE_BOOTSTRAP_STAGE=CONFIG" -> "请核对开户环境及配置来源。";
            case "REFERENCE_BOOTSTRAP_STAGE=START" -> "请核对应用初始化、开户库连接、表结构和权限。";
            case "REFERENCE_BOOTSTRAP_STAGE=USER" -> "已进入首次开户调用，请结合公开错误码核查。";
            case "REFERENCE_BOOTSTRAP_STAGE=RECEIPT" -> "生成开户回执时出现异常，请核查实际提交结果。";
            case "REFERENCE_BOOTSTRAP_STAGE=CLOSE" -> "应用关闭时出现异常，仅凭回执不能确认开户成功。";
            default -> unknown;
        };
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
