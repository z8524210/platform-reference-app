package com.platform.bootstrap;

import org.jline.reader.Candidate;
import org.jline.reader.LineReader;
import org.jline.reader.Reference;
import org.jline.reader.LineReaderBuilder;
import org.jline.reader.UserInterruptException;
import org.jline.reader.impl.DefaultParser;
import org.jline.terminal.Terminal;
import org.jline.terminal.TerminalBuilder;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

import static com.platform.bootstrap.Problem.require;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 单次五步向导。只保存非秘密字段作为回填值，返回前置步骤必须重新预检和确认。 */
final class Wizard {
    private final Map<String, String> defaults = new HashMap<>();
    private final Secrets secrets = new Secrets();
    private Terminal terminal;
    private ApplicationJar app;
    private Database database;
    private KeyTool keys;
    private Approval approval;
    private int attempts;

    /** 命令行只提供初值，最终计划以操作者实际确认的字段为准。 */
    Wizard(String profile, String host, String store) {
        defaults.put("Spring Profile", profile);
        defaults.put("数据库地址", host);
        if (store != null) defaults.put("信任库", store);
    }

    /** 普通字段的返回指令只中断当前步骤，密码区不解释文本指令。 */
    private static final class Back extends RuntimeException {}

    /** 只接受 JNI 支持的系统终端。终端恢复失败不得丢失已取得的开户结果。 */
    Outcome run(String jar) throws IOException {
        require(System.console() != null && !"dumb".equals(System.getenv("TERM")), "需要支持安全输入的 UTF-8 交互终端");
        // JLine 4.7.1 自动探测字素簇时会发送三条含 $p 的扩展模式查询，部分宿主会显示美元符。
        // 只关闭可选扩展，保留 JNI、终端能力检查和密码回显校验。
        terminal = TerminalBuilder.builder().graphemeCluster(false).system(true).provider("jni").dumb(false)
                .systemOutput(TerminalBuilder.SystemOutput.SysErr).encoding(UTF_8).build();
        try (secrets) {
            require(!terminal.getType().startsWith("dumb"), "终端不支持安全输入");
            say("首次账户初始化   :b 返回上一步   :h 帮助   :q 取消   密码区仅 Ctrl+C 取消");
            if (jar != null) defaults.put("应用 JAR 路径", jar);
            int step = 1;
            while (true) {
                if (step <= 2) {
                    secrets.close();
                    database = null;
                }
                if (step <= 4) Arrays.fill(secrets.account, '\0');
                try {
                    switch (step) {
                        case 1 -> selectApplication(jar);
                        case 2 -> {
                            if (!connect()) continue;
                        }
                        case 3 -> prepareKeys();
                        case 4 -> authorize();
                        case 5 -> {
                            Outcome outcome = confirm();
                            if (!outcome.retryPassword()) return outcome;
                            say(outcome.message());
                            if (!yes("确认授权仍有效并重设密码")) return outcome;
                            Arrays.fill(secrets.account, '\0');
                            setPassword();
                            continue;
                        }
                        default -> throw new IllegalStateException();
                    }
                    step++;
                } catch (Back e) {
                    step = Math.max(1, step - 1);
                } catch (Problem e) {
                    if (Thread.currentThread().isInterrupted()) return Outcome.CANCEL;
                    if (step == 5 || step == 2 && attempts >= 5) throw e;
                    say("[未通过] " + e.getMessage());
                } finally {
                    jar = null;
                }
            }
        } finally {
            try {
                terminal.close();
            } catch (IOException e) {
                say("终端恢复异常，请检查回显状态");
            }
        }
    }

    /** 仅首次使用显式参数，返回修改时允许重新选择。 */
    private void selectApplication(String jar) {
        title(1, "选择应用 JAR");
        app = ApplicationJar.inspect(jar != null ? jar : ask("应用 JAR 路径", "", "输入受信制品路径，可用 Tab 补全。"));
        say("  " + app.path() + "\n  SHA-256 " + app.digest());
        say("请核对制品来源、版本和摘要。协议 1 仅为应用声明。");
    }

    /** 仅预检成功才进入密钥步骤，返回 false 表示操作者要求重填连接。 */
    private boolean connect() {
        title(2, "应用环境与数据库配置");
        String profile = Database.validProfile(ask("Spring Profile", Database.DEFAULT_PROFILE, "单个环境名，如 customer-a。"));
        String host = Database.validHost(ask("数据库地址", Database.LOCAL, "IPv4 或 DNS 主机名，不含端口或协议。"));
        String port = Database.validPort(ask("数据库端口", Database.DEFAULT_PORT, "范围 1–65535。"));
        String name = ask("数据库名", "", "仅 ASCII 字母、数字和下划线。");
        String user = ask("开户专用账号", "", "禁止 DBA 或运行账号，请核对来源 Host。");
        String store = null;
        if (!Database.LOCAL.equals(host)) {
            String choice = ask("信任库", "JVM", "VERIFY_IDENTITY 验证服务端身份。输入 JVM 或独立 JKS 绝对路径。");
            if (!choice.equals("JVM")) store = choice;
        }
        var target = Database.plan(profile, host, port, name, user, store);
        say(target.security());
        while (true) {
            require(attempts < 5, "已到达五次连接上限，请核实后再运行");
            if (store != null) secrets.store = secret("信任库密码");
            secrets.database = secret("数据库密码");
            attempts++;
            try {
                target.preflight(secrets);
                database = target;
                say("[PASS] DB_CHECK_OK · TLS、认证、选库和 SELECT 1 通过。尚未验证写权限、结构及授权。");
                return true;
            } catch (Problem e) {
                secrets.close();
                say(e.code + " " + e.getMessage());
                require(attempts < 5, "已到达五次连接上限，请核实后再运行");
                switch (ask("1 重输密码  2 改账号  3 改端口  4 改库名  5 重填连接", "", "选 5 修改环境、地址或信任库，再预检。")) {
                    case "1" -> { }
                    case "2" -> user = ask("开户专用账号", "", "核对部署账号。");
                    case "3" -> port = ask("数据库端口", "", "核对端口映射。");
                    case "4" -> name = ask("数据库名", "", "核对批准库名。");
                    case "5" -> { return false; }
                    default -> throw new Problem("请选择 1–5");
                }
                target = new Database(profile, host, port, name, user, target.trust());
            }
        }
    }

    /** 密钥安装先单独确认，安装完成后与开户结果相互独立。 */
    private void prepareKeys() {
        title(3, "Auth 密钥准备");
        String choice = ask("1 初始化或复用  2 校验已有  3 跳过", "", "仅 init 写入。取消或开户失败保留已安装密钥。");
        if ("3".equals(choice)) {
            say("跳过不影响本次开户。使用 Auth 的应用正常启动前须准备有效密钥。");
            require(yes("确认跳过"), "请重新选择");
            keys = new KeyTool("skip", null);
        } else {
            require("1".equals(choice) || "2".equals(choice), "请选择 1–3");
            Path path = Path.of(ask("密钥目录", "", "填写源码外可信绝对路径。"));
            keys = new KeyTool(choice.equals("1") ? "init" : "check", path);
            say("  " + path);
            require(yes("确认调用 " + keys.action()), "未调用脚本");
        }
        keys.prepare();
    }

    /** 本机协助只记录既有批准；外部文件始终只读。 */
    private void authorize() {
        title(4, "部署授权与首账户");
        say("填写身份和编号不会取得授权。请按实际批准记录填写。");
        String mode = ask("1 本机已有实际授权  2 外部批准目录", "", "自动化只接受外部批准。");
        if ("1".equals(mode)) {
            require(yes("确认已获得真实部署及首次开户授权"), "须先取得真实授权");
            String actor = ask("部署主体 ID", "", "实际部署人员或系统的正整数审计标识，与新账户 ID 无关。");
            String id = ask("审批编号", "", "实际获批记录编号，本机开发可用已登记的测试变更编号。");
            String login = ask("登录名", "", "获准创建的首账户登录名。");
            String nickname = ask("显示名", "", "首账户在系统中的显示名称。");
            approval = Approval.local(actor, id, login, nickname);
        } else {
            require("2".equals(mode), "请选择 1 或 2");
            approval = Approval.external(Path.of(ask("批准目录", "", "本人 700/500 绝对目录，approval.properties 400。")));
            say("  已读取批准文件，请在执行前核对主体、审批编号和账户。");
        }
        setPassword();
    }

    /** 密码确认失败只重收这一对输入，不重新创建授权材料。 */
    private void setPassword() {
        say("密码规则由目标应用 User 裁定。保留首尾空格，Ctrl+C 取消。");
        while (true) {
            secrets.account = secret("首次账户密码");
            char[] repeat = secret("再次输入密码");
            boolean equal = Arrays.equals(secrets.account, repeat);
            Arrays.fill(repeat, '\0');
            if (equal) return;
            Arrays.fill(secrets.account, '\0');
            say("两次密码不一致，请重新输入");
        }
    }

    /** 明确确认才提交，默认取消，长路径按需展开。 */
    private Outcome confirm() {
        title(5, "最终执行确认");
        say("  应用      " + app.path().getFileName() + " · 协议 1 · 非 Web");
        say("  SHA-256   " + app.digest());
        say("  Profile   " + database.profile());
        say("  数据库    " + database.host() + ":" + database.port() + "/" + database.name() + " · " + database.user());
        say("  安全      " + database.security());
        say("  密钥      " + keys.action() + (keys.directory() == null ? "" : " · " + keys.directory().getFileName()));
        say("  部署授权  " + (approval.directory() == null ? "本机已批准" : "外部 · " + approval.directory().getFileName())
                + " · 主体 " + approval.actor() + " · 审批 " + approval.id());
        say("  账户      登录名「" + approval.username() + "」 · 显示名「" + approval.nickname() + "」");
        say("成功后门闩永久关闭，不自动授予管理角色。输入 path 查看完整路径。");
        while (true) {
            String reply = ask("确认执行开户？输入 yes", "no", "回车取消。:b 返回授权步骤。");
            if ("path".equals(reply)) {
                say("应用  " + app.path());
                if (database.trust() != null && database.trust().custom()) say("信任库  " + database.trust().path());
                if (keys.directory() != null) say("密钥  " + keys.directory());
                if (approval.directory() != null) say("批准  " + approval.directory());
                continue;
            }
            if (!"yes".equals(reply)) return Outcome.CANCEL;
            return new BootstrapJob(app, database, keys, approval).submit(secrets);
        }
    }

    /** 禁止把上次确认、菜单选择和密码当作本轮默认值。 */
    private boolean yes(String label) {
        return "yes".equals(ask(label + "？输入 yes", "no", "仅小写 yes 确认。"));
    }

    /** 单行普通输入，提示语在编辑缓冲区之外，只有数据字段会回填。 */
    private String ask(String label, String fallback, String help) {
        boolean field = !label.startsWith("1 ") && !fallback.equals("no");
        String value = defaults.getOrDefault(label, fallback);
        if (field) say("  " + help);
        String prompt = label + (value.isEmpty() ? "" : " [" + value.replace("%", "%%") + "]") + " > ";
        while (true) {
            String line = reader(label.equals("应用 JAR 路径")).readLine(prompt);
            switch (line) {
                case ":h" -> say(help + " :b 返回上一步，:q 取消，:: 表示字面冒号。");
                case ":b" -> throw new Back();
                case ":q" -> throw new UserInterruptException("");
                default -> {
                    if (line.startsWith("::")) line = line.substring(1);
                    if (line.isEmpty()) line = value;
                    if (!Problem.printable(line)) {
                        say("请输入非空单行内容，禁止控制字符");
                        continue;
                    }
                    if (field) defaults.put(label, line);
                    return line;
                }
            }
        }
    }

    /** 独立无历史编辑器，密码及普通文本均不做事件、引号或反斜杠展开。 */
    private LineReader reader(boolean paths) {
        var parser = new DefaultParser() {
            @Override
            public boolean isDelimiterChar(CharSequence buffer, int pos) {
                return false;
            }
        };
        parser.escapeChars(new char[0]).quoteChars(new char[0]);
        var builder = LineReaderBuilder.builder().terminal(terminal).parser(parser)
                .option(LineReader.Option.DISABLE_EVENT_EXPANSION, true)
                .variable(LineReader.DISABLE_HISTORY, true).variable(LineReader.DISABLE_COMPLETION, !paths);
        if (paths) builder.completer((reader, line, candidates) -> {
            String word = line.line();
            String prefix = word.substring(0, word.lastIndexOf('/') + 1);
            try (var files = Files.list(Path.of(prefix))) {
                files.filter(path -> Files.isDirectory(path) || path.toString().endsWith(".jar"))
                        .map(path -> prefix + path.getFileName() + (Files.isDirectory(path) ? "/" : ""))
                        .filter(name -> name.startsWith(word) && Problem.printable(name)).limit(200)
                        .forEach(name -> candidates.add(new Candidate(name, name, null, null, null, null, false)));
            } catch (IOException e) {
                say("无法补全，请核对目录访问权限");
            }
        });
        var reader = builder.build();
        // 部分终端即使启用应用光标模式也继续发送 CSI，而非 terminfo 的 SS3。
        var bindings = reader.getKeyMaps().get(LineReader.MAIN);
        bindings.bind(new Reference(LineReader.BACKWARD_CHAR), "\033[D", "\033OD");
        bindings.bind(new Reference(LineReader.FORWARD_CHAR), "\033[C", "\033OC");
        return reader;
    }

    /** 提示出现前先关闭并验证回显。JLine 零掩码隐藏整行，读完即清除编辑缓冲区。 */
    private char[] secret(String label) {
        LineReader reader = reader(false);
        var original = terminal.enterRawMode();
        try {
            require(!terminal.echo(), "无法关闭终端回显，已停止");
            return Secrets.checked(reader.readLine(label + "（无回显）> ", Character.valueOf('\0')));
        } finally {
            try {
                reader.zeroOut();
            } finally {
                terminal.setAttributes(original);
            }
        }
    }

    /** 统一步骤标题，不依赖颜色。 */
    private void title(int step, String label) {
        say("\n────────  " + step + "/5  " + label + "  ────────");
    }

    /** 使用系统终端的 UTF-8 输出。 */
    private void say(String text) {
        terminal.writer().println(text);
        terminal.flush();
    }
}
