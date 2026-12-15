package com.platform.bootstrap;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import static com.platform.bootstrap.Problem.require;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 只暴露原脚本的 init 和 check。跳过时不查找 Bash、OpenSSL 或密钥目录。 */
record KeyTool(String action, Path directory) {
    /** 约束目录和操作组合，拒绝任何其它密钥管理动作。 */
    KeyTool {
        require("skip".equals(action) && directory == null
                || List.of("init", "check").contains(action) && directory != null && directory.isAbsolute()
                && directory.getNameCount() > 0 && Problem.printable(directory.toString()), "请核对密钥操作及绝对目录");
    }

    /** 使用固定系统 Bash 和可信工具目录，由原脚本执行 OpenSSL 3 及全部环境检查。 */
    void prepare() {
        if ("skip".equals(action)) {
            System.err.println("[SKIP] 跳过 Auth 密钥。使用 Auth 的应用正常启动前仍须准备有效密钥。");
            return;
        }
        try (var signals = new JobSignals(); var script = new PrivateFile("bootstrap-key-", "auth-key.sh")) {
            try (var source = KeyTool.class.getResourceAsStream("/auth-key.sh");
                 var checksum = KeyTool.class.getResourceAsStream("/auth-key.sha256")) {
                require(source != null && checksum != null, "缺少内置脚本，请核验工具包");
                script.write(source.readAllBytes());
                require(ApplicationJar.digest(Files.newInputStream(script.file)).equals(new String(checksum.readAllBytes(), UTF_8)),
                        "内置脚本摘要不符，请核验工具包");
            }
            var builder = new ProcessBuilder("/bin/bash", script.file.toString(), action, "--directory",
                    directory.toString(), "--non-interactive", "--print-path").directory(new File("/"));
            if ("init".equals(action)) builder.command().add("--yes");
            builder.environment().clear();
            builder.environment().putAll(Map.of("PATH", "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                    "HOME", System.getProperty("user.home")));
            var result = ChildProcess.run(builder, new byte[0], 120);
            checkExit(result);
            String canonical = directory.toRealPath().toString();
            require(result.out().equals(canonical + "\n"), "密钥路径回执异常，请核对安装状态");
            System.err.println("[PASS] auth-key.sh " + action + " 退出 0，目录已核对");
        } catch (IOException e) {
            throw new Problem("无法执行或清理内置脚本，请核对 /tmp、/bin/bash 和密钥目录，已安装密钥保留");
        }
    }

    /** 仅识别内置脚本在 init 失败时发出的固定提交声明。其他输出既不转发，也不用于推断安装结果。 */
    void checkExit(ChildProcess result) {
        require(result != null, "密钥作业未取得完整回执，请先用 check 核实安装状态，勿盲目重试");
        if (result.code() == 0) return;
        String committed = "清单已提交，后续步骤失败。先 check 核实状态，不得盲目重试或恢复旧信任。\n";
        if ("init".equals(action) && (result.err().equals(committed) || result.err().endsWith("\n" + committed))) {
            throw new Problem("密钥脚本报告清单已提交，后续步骤失败。请保留已安装密钥，先用 check 核实，勿重复初始化");
        }
        throw new Problem("auth-key.sh 退出 " + result.code()
                + "，请核对 Bash、OpenSSL 3、目录权限及密钥完整性，先用 check 核实安装状态");
    }

    /** 最终确认后只做只读复核，禁止重复初始化。 */
    void recheck() {
        if (directory != null) new KeyTool("check", directory).prepare();
    }
}
