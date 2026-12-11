package com.platform.reference.iam.bootstrap;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.exception.ErrorCode;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertThrows;

/** 核对部署命令的公开输出与管道输入，不读取本机批准文件、密码或数据库。 */
class BootstrapCommandTest {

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
}
