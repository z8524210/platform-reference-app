package com.platform.bootstrap;

import org.jline.reader.EndOfFileException;
import org.jline.reader.UserInterruptException;

import java.io.IOException;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;

import static com.platform.bootstrap.Problem.require;

/** 本机首次开户单次作业。标准输入只收秘密，诊断走 stderr，独立预检提供 JSON。 */
public final class BootstrapCli {
    private static final String HELP = """
            首次账户初始化 · 仅限已批准的可信本机部署，Java 17/21、UTF-8、POSIX
              java -jar bootstrap-tool.jar [--jar 应用.jar]
              java -jar bootstrap-tool.jar --check-db --port 3306 --database 库名 --user 开户专用账号
              java -jar bootstrap-tool.jar --non-interactive --confirm --jar 应用.jar
                --port 3306 --database 库名 --user 开户专用账号 --approval-dir /批准目录 --keys skip
              校验密钥可替换为 --keys check --key-dir /密钥目录。自动化不生成密钥或审批。
            固定 local、127.0.0.1、TLS REQUIRED，不验证证书身份。禁止 DBA 或运行账号。
            预检管道输入数据库密码一行，开户再加首账户密码一行，每行 UTF-8 + LF，10 秒内关闭。
            向导 :h 帮助，:b 返回，:q 取消。成功后门闩永久关闭，按部署指南核对并撤权。
            退出 0 成功，2 参数或环境，3 取消，4 业务拒绝，5 结果未知勿重试，6 已提交但清理异常。
            """;
    private static final Set<String> SWITCHES = Set.of("--non-interactive", "--confirm", "--check-db");
    private static final Set<String> VALUES = Set.of("--jar", "--approval-dir", "--keys", "--key-dir",
            "--profile", "--host", "--port", "--database", "--user");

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
            if (!probe) warnResidue();
            if (probe || options.containsKey("--non-interactive")) {
                // Linux 容器的 docker exec -i 可使用已连接的 Unix socket；两者均须由部署方控制。
                int kind = (int) java.nio.file.Files.getAttribute(Path.of("/dev/fd/0"), "unix:mode") & 0170000;
                require(kind == 0010000 || kind == 0140000, "自动化仅接受受信标准输入管道");
                outcome = batch(options, probe);
            } else {
                require(Set.of("--jar").containsAll(options.keySet()), "向导需要真实终端，仅接受 --jar，参见 --help");
                outcome = new Wizard().run(options.get("--jar"));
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

    /** 兼容原调用方显式指定的 local 和回环值，不允许覆盖边界。 */
    private static Outcome batch(Map<String, String> options, boolean probe) {
        require("local".equals(options.getOrDefault("--profile", "local"))
                && "127.0.0.1".equals(options.getOrDefault("--host", "127.0.0.1")), "仅支持 local 回环");
        var target = new Database(options.getOrDefault("--port", ""), options.getOrDefault("--database", ""),
                options.getOrDefault("--user", ""));
        if (probe) {
            require(Set.of("--check-db", "--port", "--database", "--user", "--host", "--profile")
                    .containsAll(options.keySet()), "独立预检参数错误");
            try (var secrets = Secrets.pipe(System.in, true)) {
                target.preflight(secrets.database);
                return new Outcome(0, "TLS、认证、目标库访问和 SELECT 1 通过", false);
            }
        }
        require(options.keySet().containsAll(Set.of("--confirm", "--jar", "--approval-dir", "--keys"))
                && Set.of("check", "skip").contains(options.get("--keys")), "需明确制品、外部批准、密钥策略和 --confirm");
        var app = ApplicationJar.inspect(options.get("--jar"));
        var approval = Approval.external(Path.of(options.get("--approval-dir")));
        var keys = new KeyTool(options.get("--keys"), options.containsKey("--key-dir") ? Path.of(options.get("--key-dir")) : null);
        try (var secrets = Secrets.pipe(System.in, false)) {
            target.preflight(secrets.database);
            keys.prepare();
            System.err.println("应用 SHA-256 " + app.digest() + " · 审批 " + approval.id());
            return new BootstrapJob(app, target, keys, approval).submit(secrets);
        }
    }

}
