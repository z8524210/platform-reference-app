package com.platform.bootstrap;

import org.jline.reader.EndOfFileException;
import org.jline.reader.UserInterruptException;

import java.io.IOException;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;

import static com.platform.bootstrap.Problem.require;

/** 首次开户单次作业。标准输入只收秘密，诊断走 stderr，独立预检提供 JSON。 */
public final class BootstrapCli {
    private static final String HELP = """
            首次账户初始化
              仅供已获批准的部署作业调用应用的非 Web 开户入口（协议 1）。
              Java 17/21 · macOS 或 Linux · UTF-8 · 交互需支持无回显的终端

            快速开始
              java -jar bootstrap-tool.jar
              java -jar bootstrap-tool.jar --jar 应用.jar
              java -jar bootstrap-tool.jar --jar 应用.jar \\
                --profile prod --host mysql.example.internal

            命令参数
              --help             单独使用，显示帮助
              --jar 文件         受信应用 JAR，自动开户必填

              向导可预填以下三项，自动化也可使用
              --profile 名称     单个 Spring Profile，默认 local
              --host 地址        IPv4 或 DNS 主机名，默认 127.0.0.1
              --trust-store 路径  远程私有 CA 的独立 JKS 绝对路径，默认 JVM 信任库

              自动化连接参数
              --port 端口        默认 3306，范围 1–65535
              --database 库名    必填，1–64 位字母、数字或下划线
              --user 账号        必填，开户专用数据库账号

              作业模式
              --check-db         仅运行 JDBC 预检，输出 JSON
              --non-interactive  自动开户，需 --confirm 及以下批准、密钥选项
              --confirm          已独立核对目标和授权，确认本次开户
              --approval-dir 目录  本人 700/500 绝对目录，approval.properties 为 400
              --keys check|skip  校验已有密钥或明确跳过，不自动生成
              --key-dir 目录     check 时必填绝对路径，skip 时不可用

            独立数据库预检
              provide_db_secret | java -jar bootstrap-tool.jar --check-db \\
                --host mysql.example.internal --port 3306 --database app --user app_bootstrap
              仅检查连接、TLS、认证、选库和 SELECT 1，不证明写权限或授权。
              不启动 Spring，--profile 只校验名称，未验证应用配置。

            非交互开户
              provide_bootstrap_secrets | java -jar bootstrap-tool.jar \\
                --non-interactive --confirm --jar 应用.jar --profile prod \\
                --host mysql.example.internal --database app --user app_bootstrap \\
                --approval-dir /deployment/approval --keys check --key-dir /deployment/keys
              provide_* 代表部署方的可信秘密提供器。预检输入一行数据库密码，
              开户再追加一行首账户密码。指定 --trust-store 时，紧随数据库密码
              插入一行 JKS 密码。每行 UTF-8，最多 4096 字节，以 LF 结束。
              禁止 CR、NUL、多余行、普通文件或终端输入，10 秒内关闭管道送达 EOF。

            向导操作
              :h       查看当前帮助
              :b       返回上一步，修改连接后重新预检
              :q       取消
              Ctrl+C   取消或中断，提交期间中断按结果未知处理
              看到无回显提示后再输入密码，密码区保留空格，冒号指令按原文处理。

            退出状态
              0  成功
              2  参数或环境异常
              3  取消
              4  明确业务拒绝
              5  结果未知，禁止盲目重试，请 DBA 核对账户、凭据和门闩
              6  已提交但临时资源清理异常，仅核查本轮残留

            安全注意事项
              仅 127.0.0.1 使用 TLS REQUIRED，仅加密，不验证身份，勿用于远程转发。
              其余地址强制 VERIFY_IDENTITY。证书须可信并匹配主机名或 IP，不降级。
              数据库及 JKS 密码不得为空或含属性占位符。
              请核对制品摘要和真实部署批准，禁止 DBA、运行账号和命令行传密。
              成功后一次性门闩永久关闭，核对回执并撤回开户权限和批准挂载。
            """;
    private static final Set<String> SWITCHES = Set.of("--non-interactive", "--confirm", "--check-db");
    private static final Set<String> VALUES = Set.of("--jar", "--approval-dir", "--keys", "--key-dir",
            "--profile", "--host", "--trust-store", "--port", "--database", "--user");

    private BootstrapCli() {}

    /**
     * 运行向导或自动化作业。退出状态见帮助，禁止将任何密码放在参数中。
     * @param args 不含秘密的命令参数
     */
    public static void main(String[] args) {
        if (args.length == 1 && args[0].equals("--help")) {
            System.out.print(HELP);
            return;
        }
        boolean probe = java.util.Arrays.asList(args).contains("--check-db");
        Outcome outcome;
        String probeCode = "DB_CHECK_FAILED";
        try {
            String os = System.getProperty("os.name");
            require(os.startsWith("Mac") || os.equals("Linux"), "需要 macOS 或 Linux POSIX 环境");
            require(java.nio.charset.Charset.defaultCharset().equals(java.nio.charset.StandardCharsets.UTF_8),
                    "请在 UTF-8 环境运行");
            var options = parse(args);
            String profile = Database.validProfile(options.getOrDefault("--profile", Database.DEFAULT_PROFILE));
            String host = Database.validHost(options.getOrDefault("--host", Database.LOCAL));
            String store = options.get("--trust-store");
            require(store == null || !host.equals(Database.LOCAL), "127.0.0.1 不校验身份，不能指定信任库");
            if (!probe) warnResidue();
            if (probe || options.containsKey("--non-interactive")) {
                // Linux 容器的 docker exec -i 可使用已连接的 Unix socket；两者均须由部署方控制。
                int kind = (int) java.nio.file.Files.getAttribute(Path.of("/dev/fd/0"), "unix:mode") & 0170000;
                require(kind == 0010000 || kind == 0140000, "自动化仅接受受信标准输入管道");
                outcome = batch(options, probe, profile, host, store);
            } else {
                require(Set.of("--jar", "--profile", "--host", "--trust-store").containsAll(options.keySet()),
                        "向导参数错误，参见 --help");
                outcome = new Wizard(profile, host, store).run(options.get("--jar"));
            }
        } catch (Problem e) {
            probeCode = e.code;
            String message = !probe && !"DB_CONFIG_INVALID".equals(e.code)
                    ? e.code + " " + e.getMessage() : e.getMessage();
            outcome = new Outcome(2, message, false);
        } catch (EndOfFileException | UserInterruptException e) {
            outcome = Outcome.CANCEL;
        } catch (IOException | RuntimeException | LinkageError e) {
            outcome = new Outcome(2, "环境异常，请检查 JDK、UTF-8 终端、JNI 和文件权限", false);
        }
        if (probe) {
            String code = outcome.code() == 0 ? "DB_CHECK_OK" : probeCode;
            System.out.printf("{\"success\":%s,\"code\":\"%s\",\"message\":\"%s\"}%n",
                    outcome.code() == 0, code, outcome.message());
        } else {
            System.err.println(outcome.message());
        }
        System.exit(outcome.code());
    }

    /** 仅提醒同一用户的历史批准目录，绝不读取内容或清理旧作业。 */
    private static void warnResidue() throws IOException {
        try (var entries = java.nio.file.Files.newDirectoryStream(Path.of("/tmp"), "reference-bootstrap-*")) {
            for (var path : entries) {
                if (java.nio.file.Files.getOwner(path, java.nio.file.LinkOption.NOFOLLOW_LINKS)
                        .getName().equals(System.getProperty("user.name"))) {
                    System.err.println("发现同用户历史批准目录，请核对既往作业与门闩，勿盲目重跑。");
                    break;
                }
            }
        }
    }

    /** 不回显未知选项及其内容。 */
    static Map<String, String> parse(String[] args) {
        Map<String, String> options = new HashMap<>();
        for (int i = 0; i < args.length; i++) {
            String key = args[i];
            require(!options.containsKey(key), "参数重复，参见 --help");
            String value = "";
            if (!SWITCHES.contains(key)) {
                require(VALUES.contains(key) && ++i < args.length && !args[i].startsWith("--")
                        && Problem.printable(args[i]), "参数未知或缺值，参见 --help");
                value = args[i];
            }
            options.put(key, value);
        }
        return options;
    }

    /** 预检只检查 Profile 名称，不启动客户应用。自动开户复用已验证的配置对象。 */
    private static Outcome batch(Map<String, String> options, boolean probe, String profile, String host, String store) {
        var target = Database.plan(profile, host, options.getOrDefault("--port", Database.DEFAULT_PORT),
                options.getOrDefault("--database", ""), options.getOrDefault("--user", ""), store);
        if (probe) {
            require(Set.of("--check-db", "--port", "--database", "--user", "--host", "--profile", "--trust-store")
                    .containsAll(options.keySet()), "独立预检参数错误");
            try (var secrets = Secrets.pipe(System.in, true, store != null)) {
                target.preflight(secrets);
                return new Outcome(0, "TLS、认证、目标库访问和 SELECT 1 通过，未验证应用 Profile", false);
            }
        }
        require(options.keySet().containsAll(Set.of("--confirm", "--jar", "--approval-dir", "--keys"))
                && Set.of("check", "skip").contains(options.get("--keys")), "需明确制品、外部批准、密钥策略和 --confirm");
        var app = ApplicationJar.inspect(options.get("--jar"));
        var approval = Approval.external(Path.of(options.get("--approval-dir")));
        var keys = new KeyTool(options.get("--keys"), options.containsKey("--key-dir") ? Path.of(options.get("--key-dir")) : null);
        try (var secrets = Secrets.pipe(System.in, false, store != null)) {
            target.preflight(secrets);
            keys.prepare();
            System.err.println("应用 SHA-256 " + app.digest() + " · 审批 " + approval.id());
            return new BootstrapJob(app, target, keys, approval).submit(secrets);
        }
    }

}
