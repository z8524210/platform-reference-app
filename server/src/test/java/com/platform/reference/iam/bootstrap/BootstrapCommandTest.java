package com.platform.reference.iam.bootstrap;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.URLClassLoader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.exception.ErrorCode;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertThrows;

/** 核对部署命令的公开输出与管道输入，不读取本机批准文件、密码或数据库。 */
class BootstrapCommandTest {

    /** 启动真实非 Web 入口。测试只使用独占目录、合成输入和不存在的驱动，不连接任一数据库。 */
    @Test
    void reportsEarlyStagesWithoutForwardingSpringOutput(@TempDir Path work) throws Exception {
        var approval = Files.createDirectory(work.resolve("approval"));
        Files.setPosixFilePermissions(approval, PosixFilePermissions.fromString("rwx------"));
        var file = Files.writeString(approval.resolve("approval.properties"),
                "actorId=1\napprovalId=TEST\nusername=test.user\nnickname=test\n");
        Files.setPosixFilePermissions(file, PosixFilePermissions.fromString("r--------"));
        for (String stage : List.of("APPROVAL", "CONFIG", "MISSING_CONFIG", "START")) {
            var stdout = work.resolve(stage + ".out");
            var stderr = work.resolve(stage + ".err");
            var builder = new ProcessBuilder(Path.of(System.getProperty("java.home"), "bin", "java").toString(),
                    "-cp", System.getProperty("surefire.test.class.path", System.getProperty("java.class.path")),
                    "com.platform.reference.ReferenceApplication", "--bootstrap-admin")
                    .directory(work.toFile()).redirectOutput(stdout.toFile()).redirectError(stderr.toFile());
            var env = builder.environment();
            env.clear();
            env.put("LANG", System.getProperty("os.name").startsWith("Mac") ? "en_US.UTF-8" : "C.UTF-8");
            if (!stage.equals("APPROVAL")) env.put("REFERENCE_DEPLOYMENT_DIR", approval.toString());
            env.put("SPRING_CONFIG_LOCATION", "classpath:/");
            env.put("SPRING_DATASOURCE_URL", "jdbc:synthetic:invalid");
            env.put("SPRING_DATASOURCE_DRIVERCLASSNAME", "synthetic.privateMarker");
            env.put("LOGGING_CONFIG", "file:private-marker.xml");
            env.put("LOGGING_LEVEL_ROOT", "TRACE");
            env.put("LOGGING_LEVEL_ORG_SPRINGFRAMEWORK", "TRACE");
            if (stage.equals("CONFIG")) {
                env.put("SPRING_DATASOURCE_HIKARI_JDBCURL", "jdbc:synthetic:invalid");
                env.put("SPRING_PROFILES_ACTIVE", "qa,local");
            }
            if (stage.equals("MISSING_CONFIG")) {
                // 早于 Boot 日志监听器的失败分析器也不能将原始配置名写进 stdout。
                env.put("SPRING_CONFIG_LOCATION", "file:private-marker.properties");
            }
            var child = builder.start();
            try {
                try (var input = child.getOutputStream()) {
                    if (!stage.equals("APPROVAL")) input.write((UUID.randomUUID() + "\n").getBytes(StandardCharsets.UTF_8));
                }
                assertThat(child.waitFor(45, TimeUnit.SECONDS)).isTrue();
                assertThat(child.exitValue()).isEqualTo(1);
                String expected = stage.equals("MISSING_CONFIG") ? "START" : stage;
                assertThat(Files.readAllLines(stdout)).containsExactly("REFERENCE_BOOTSTRAP_STAGE=" + expected);
                assertThat(Files.readAllLines(stderr)).containsExactly(
                        "引导失败：请核对部署授权、密码输入和数据库就绪状态", "错误码：REFERENCE_BOOTSTRAP_FAILED");
            } finally {
                if (child.isAlive()) child.destroyForcibly().waitFor();
            }
        }
    }

    /** 正常拒绝和执行故障分别显示受信任的中文提示与稳定编码，不拼接异常原因。 */
    @Test
    void distinguishesPasswordRejectionFromDependencyFailure() {
        var cause = new IllegalStateException(UUID.randomUUID().toString());
        assertThat(BootstrapCommand.failureMessage(new CoreException(UserErrorCode.PASSWORD_TOO_SHORT, cause))
                .lines().toList()).containsExactly("引导失败：新密码长度不能少于15个字符", "错误码：USER_PASSWORD_TOO_SHORT");
        assertThat(BootstrapCommand.failureMessage(new CoreException(UserErrorCode.PASSWORD_POLICY_FAILURE, cause))
                .lines().toList()).containsExactly("引导失败：密码校验服务暂时不可用", "错误码：USER_PASSWORD_POLICY_FAILURE");
        assertThat(BootstrapCommand.failureMessage(new CoreException(UserErrorCode.CREDENTIAL_FAILURE, cause))
                .lines().toList()).containsExactly("引导失败：凭据服务暂时不可用", "错误码：USER_CREDENTIAL_FAILURE");
    }

    /** 客户代码即使冒用平台编码，也不能决定终端显示的消息、编码或诊断信息。 */
    @Test
    void suppressesUnapprovedCodesAndExceptionDetails() {
        String marker = UUID.randomUUID().toString();
        var internal = new IOException(marker);
        String fallback = BootstrapCommand.failureMessage(internal);
        assertThat(fallback.lines().toList()).containsExactly(
                "引导失败：请核对部署授权、密码输入和数据库就绪状态", "错误码：REFERENCE_BOOTSTRAP_FAILED");
        for (String code : new String[]{"USER_PASSWORD_TOO_SHORT", "CUSTOM_" + marker + "\n"}) {
            var custom = new ErrorCode() {
                @Override public String code() { return code; }
                @Override public String message() { return marker; }
                @Override public String description() { return marker; }
            };
            assertThat(fallback.equals(BootstrapCommand.failureMessage(new CoreException(custom, internal)))).isTrue();
        }
        assertThat(fallback.equals(BootstrapCommand.failureMessage(new IllegalStateException(marker)))).isTrue();
    }

    /** 非交互输入保留空格与大小写，拒绝非法字节，超长时有界结束并返回具体错误。 */
    @Test
    void readsOneLineWithoutNormalizingOrRepairingMalformedInput() throws IOException {
        String value = " Ab" + "码".repeat(340) + " ";
        var line = new ByteArrayInputStream((value + "\n").getBytes(StandardCharsets.UTF_8));
        assertThat(BootstrapCommand.readPasswordLine(line).equals(value)).isTrue();
        var invalid = new ByteArrayInputStream(new byte[]{(byte) 0xc3, 0x28});
        var malformed = assertThrows(CoreException.class, () -> BootstrapCommand.readPasswordLine(invalid));
        assertThat(malformed.errorCode()).isSameAs(UserErrorCode.PASSWORD_INVALID_FORMAT);
        var tooLong = new ByteArrayInputStream("a".repeat(1025).getBytes(StandardCharsets.UTF_8));
        var overflow = assertThrows(CoreException.class, () -> BootstrapCommand.readPasswordLine(tooLong));
        assertThat(overflow.errorCode()).isSameAs(UserErrorCode.PASSWORD_TOO_LONG);
    }

    /** 在加载外部资源之前拒绝导入和附加环境，兼容普通 Profile 及按环境激活的文档。 */
    @Test
    void rejectsConfigurationExpansionBeforeSpringStarts(@TempDir Path directory) throws IOException {
        var thread = Thread.currentThread();
        var previous = thread.getContextClassLoader();
        try (var loader = new URLClassLoader(new java.net.URL[]{directory.toUri().toURL()}, previous)) {
            thread.setContextClassLoader(loader);
            Files.writeString(directory.resolve("application-qa.yml"), "reference.fixture: active");
            new BootstrapEnvironment("qa");
            var properties = directory.resolve("application-qa.properties");
            for (String key : new String[]{"spring.config.import[0]", "spring.profiles.include", "spring.profiles.group.qa[0]"}) {
                Files.writeString(properties, key + "=other");
                assertThrows(IllegalArgumentException.class, () -> new BootstrapEnvironment("qa"));
            }
            assertThrows(IllegalArgumentException.class, () -> new BootstrapEnvironment("qa,local"));
        } finally {
            thread.setContextClassLoader(previous);
        }
    }
}
