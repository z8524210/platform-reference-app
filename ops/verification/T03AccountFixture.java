package verification.t03;

import com.platform.capability.user.api.command.ChangePassword;
import com.platform.capability.user.api.command.CreateUser;
import com.platform.capability.user.api.command.ResetPassword;
import com.platform.capability.user.api.dto.UserCredentials;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.service.UserAuthenticationService;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.capability.user.api.spi.UserAuthorizationExtService;
import com.platform.core.context.ScopedOperatorContext;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Objects;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.annotation.Bean;

/** 独立验收进程。只操作夹具私有回环库的第二账户，生产包和 Web 服务均不加载此类。 */
@EnableAutoConfiguration
public class T03AccountFixture {
    private static final String FIRST = "qa.first";
    private static final String SECOND = "qa.second";

    /** 从候选包提取的依赖启动真实 User；原样密码仅通过标准输入传递。 */
    public static void main(String[] args) throws Exception {
        var url = System.getenv("SPRING_DATASOURCE_URL");
        if (args.length != 2 || url == null || !url.matches(
                "jdbc:mysql://127\\.0\\.0\\.1:[0-9]+/t03(browser|run)\\?sslMode=DISABLED&allowPublicKeyRetrieval=true")
                || !"fixture".equals(System.getenv("SPRING_DATASOURCE_USERNAME"))) {
            throw new IllegalArgumentException("需要夹具创建的独立验收库");
        }
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        try (var app = new SpringApplicationBuilder(T03AccountFixture.class).web(WebApplicationType.NONE)
                .run("--platform.auth.enabled=false", "--platform.user.bootstrap-enabled=false")) {
            var userAuthenticationService = app.getBean(UserAuthenticationService.class);
            var actor = app.getBean(ScopedOperatorContext.class);
            var userManagementService = app.getBean(UserManagementService.class);
            var permission = app.getBean(SingleActionUserAuthorizationExtServiceImpl.class);
            String command = args[0];
            long target = Long.parseLong(args[1]);
            String login = command.equals("change") ? SECOND : FIRST;
            var password = reader.readLine();
            long subject = userAuthenticationService.verify(new UserCredentials(login, password)).orElseThrow().userId();
            var replacement = reader.readLine();
            long result = actor.callAs(subject, null, "TEST_OPERATOR", () -> switch (command) {
                case "create" -> {
                    permission.allow(subject, UserAction.CREATE, null);
                    yield userManagementService.create(new CreateUser(SECOND, new UserProfile("第二账户", null, null, null), replacement)).userId();
                }
                case "change" -> {
                    if (target != subject) throw new IllegalArgumentException();
                    yield userManagementService.changePassword(new ChangePassword(password, replacement)).eligibilityVersion();
                }
                case "disable", "restore", "reset" -> {
                    permission.allow(subject, UserAction.READ, target);
                    if (userManagementService.findByUsername(SECOND).orElseThrow().userId() != target) throw new IllegalArgumentException();
                    yield switch (command) {
                        case "disable" -> {
                            permission.allow(subject, UserAction.DISABLE, target);
                            yield userManagementService.disable(target).eligibilityVersion();
                        }
                        case "restore" -> {
                            permission.allow(subject, UserAction.RESTORE, target);
                            yield userManagementService.restore(target).eligibilityVersion();
                        }
                        default -> {
                            permission.allow(subject, UserAction.RESET_PASSWORD, target);
                            yield userManagementService.resetPassword(new ResetPassword(target, replacement)).eligibilityVersion();
                        }
                    };
                }
                default -> throw new IllegalArgumentException("未知验收动作");
            });
            System.out.println("FIXTURE_RESULT=" + result);
        }
    }

    /** 操作者来自真密码认证，身份范围仅限同步调用。 */
    @Bean
    ScopedOperatorContext actor() {
        return new ScopedOperatorContext();
    }

    /** 每个一次性进程仅在明确设定的主体、动作和目标组合上允许调用。 */
    @Bean
    SingleActionUserAuthorizationExtServiceImpl permission() {
        return new SingleActionUserAuthorizationExtServiceImpl();
    }

    /** 测试管理授权与 Web 环境隔离；进程启动时拒绝所有操作。 */
    static final class SingleActionUserAuthorizationExtServiceImpl implements UserAuthorizationExtService {
        private long operator;
        private UserAction action;
        private Long target;

        /** 限定下一次服务调用的精确授权。 */
        void allow(long subject, UserAction next, Long id) {
            operator = subject;
            action = next;
            target = id;
        }

        @Override
        public boolean isAllowed(long subject, UserAction requested, Long id) {
            return operator == subject && action == requested && Objects.equals(target, id);
        }
    }
}
