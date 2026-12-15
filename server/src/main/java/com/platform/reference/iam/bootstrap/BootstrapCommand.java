package com.platform.reference.iam.bootstrap;

import com.platform.capability.user.api.command.CreateUser;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.capability.user.api.spi.UserAuthorizationExtService;
import com.platform.core.context.ScopedOperatorContext;
import com.platform.core.exception.CoreException;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.core.env.MapPropertySource;
import org.springframework.web.context.WebApplicationContext;

import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Map;

/** 仅由命令入口显式注册，无组件扫描，无 HTTP 控制器；作业结束即销毁部署身份。 */
@EnableAutoConfiguration
public class BootstrapCommand {
    /** 最后进入的操作。阶段不是提交证明，终态仍取决于进程退出和完整回执。 */
    private enum Stage { APPROVAL, INPUT, CONFIG, START, USER, RECEIPT, CLOSE }

    /**
     * 从独立授权挂载读取目标，交给 User 在同一事务检查门闩并开户。
     * @return 成功返回 0，失败只显示受控提示并返回 1
     */
    public static int execute() {
        Stage stage = Stage.APPROVAL;
        try {
            String directory = System.getenv("REFERENCE_DEPLOYMENT_DIR");
            if (directory == null) throw new IllegalArgumentException();
            var approval = DeploymentApproval.read(Path.of(directory));
            var profile = new UserProfile(approval.nickname(), null, null, null);
            stage = Stage.INPUT;
            var command = new CreateUser(approval.username(), profile, readPassword());
            stage = Stage.CONFIG;
            BootstrapLogging.prepareStandaloneProcess();
            var builder = new SpringApplicationBuilder(BootstrapCommand.class).web(WebApplicationType.NONE)
                    .listeners(new BootstrapLogging())
                    .initializers(ctx -> {
                        if (ctx instanceof WebApplicationContext) throw new IllegalStateException("引导禁止 Web 模式");
                        ctx.getEnvironment().getPropertySources().addFirst(new MapPropertySource("deployment",
                                Map.of("platform.user.bootstrap-enabled", true, "platform.auth.enabled", false,
                                        "platform.permission.enabled", false, "platform.organization.enabled", false,
                                        "platform.capability.audit.enabled", false, "spring.sql.init.mode", "never",
                                        "spring.flyway.enabled", false, "spring.liquibase.enabled", false)));
                        ctx.getBeanFactory().registerSingleton("deploymentApproval", approval);
                    });
            // 工具按协议同时传递两组数据源和 classpath:/。原生控制面仍沿用自身配置入口。
            if ("classpath:/".equals(System.getenv("SPRING_CONFIG_LOCATION"))
                    && System.getenv("SPRING_DATASOURCE_HIKARI_JDBCURL") != null) {
                builder.listeners(new BootstrapEnvironment(System.getenv("SPRING_PROFILES_ACTIVE")));
            }
            stage = Stage.START;
            try (var app = builder.run()) {
                var userManagementService = app.getBean(UserManagementService.class);
                var identity = app.getBean(ScopedOperatorContext.class);
                stage = Stage.USER;
                var account = identity.callAs(approval.actorId(), null, "DEPLOYMENT",
                        () -> userManagementService.bootstrapFirstAccount(command));
                stage = Stage.RECEIPT;
                System.out.println("首次账户已创建 userId=" + account.userId() + " approvalId=" + approval.approvalId());
                stage = Stage.CLOSE;
                return 0;
            }
        } catch (IOException | RuntimeException failure) {
            System.err.println(failureMessage(failure));
            try {
                // 最多一行固定 ASCII 标记，仅供定位。不得改变两行错误协议、退出码或泄露异常消息。
                System.out.println("REFERENCE_BOOTSTRAP_STAGE=" + stage.name());
            } catch (RuntimeException ignored) {
                // 辅助诊断不可用时保留原始裁决。
            }
            return 1;
        }
    }

    /** 只认可 User 公开枚举本身，客户实现即便返回同名编码也不读取其文案或编码。 */
    static String failureMessage(Exception failure) {
        if (failure instanceof CoreException core && core.errorCode() instanceof UserErrorCode error) {
            return "引导失败：" + error.message() + System.lineSeparator() + "错误码：" + error.code();
        }
        return "引导失败：请核对部署授权、密码输入和数据库就绪状态"
                + System.lineSeparator() + "错误码：REFERENCE_BOOTSTRAP_FAILED";
    }

    /** 交互终端无回显；无控制台的部署作业仅从可信秘密管道接收一行。 */
    private static String readPassword() throws IOException {
        if (System.console() != null) {
            char[] chars = System.console().readPassword("首次账户密码 ");
            if (chars == null) throw new IOException();
            try {
                return new String(chars);
            } finally {
                Arrays.fill(chars, '\0');
            }
        }
        return readPasswordLine(System.in);
    }

    /** 严格解码一行，禁止静默替换无效字节。读取上限防止无界缓冲，实际 UTF-8 字节限制由 User 校验。 */
    static String readPasswordLine(InputStream source) throws IOException {
        var reader = new InputStreamReader(source, StandardCharsets.UTF_8.newDecoder());
        StringBuilder input = new StringBuilder();
        try {
            int value;
            while ((value = reader.read()) != -1 && value != '\n') {
                if (input.length() == 1024) {
                    throw new CoreException(UserErrorCode.PASSWORD_TOO_LONG);
                }
                input.append((char) value);
            }
        } catch (CharacterCodingException failure) {
            throw new CoreException(UserErrorCode.PASSWORD_INVALID_FORMAT);
        }
        return input.toString();
    }

    /** 平台的同步部署身份仅在本次开户调用栈内有效。 */
    @Bean
    ScopedOperatorContext deploymentIdentity() {
        return new ScopedOperatorContext();
    }

    /** 只授予本次部署主体无目标 ID 的引导动作，由批准文件绑定开户资料。 */
    @Bean
    UserAuthorizationExtService bootstrapAuthorization(DeploymentApproval approval) {
        return (operator, action, target) ->
                operator == approval.actorId() && action == UserAction.BOOTSTRAP && target == null;
    }
}
