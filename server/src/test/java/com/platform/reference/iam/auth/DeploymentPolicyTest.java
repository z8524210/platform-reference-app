package com.platform.reference.iam.auth;

import java.util.Arrays;
import java.util.List;
import java.util.Optional;

import com.platform.capability.auth.api.service.AuthSessionService;
import com.platform.capability.permission.api.spi.PermissionAuthorizationExtService;
import com.platform.capability.permission.api.spi.PermissionWriteAuthorizationExtService;
import com.platform.capability.user.api.dto.AccountEligibility;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.service.UserAuthenticationService;
import com.platform.core.context.OperatorContext;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalStateException;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** 部署配置的纯 JVM 回归，不需要真实密钥或数据库。 */
class DeploymentPolicyTest {

    /** 旧方法引用和仅暴露父接口的代理都会隐藏写内事实能力，不允许以该装配启动。 */
    @Test
    void requiresTheActualRoleFactExtension() {
        var config = new AuthWebConfiguration();
        var authorization = new ManagementAuthorization(mock(OperatorContext.class), null, null, null, null, null);
        var actual = config.webPermissionAuthorization(authorization);
        config.permissionWritePolicyCheck(actual).afterSingletonsInstantiated();
        assertThat(actual.authorizeBatch(null).allowed()).isFalse();
        assertThat(actual.authorizeMemberships(null).allowed()).isFalse();
        assertThatIllegalStateException().isThrownBy(() -> config.permissionWritePolicyCheck(
                mock(PermissionWriteAuthorizationExtService.class)).afterSingletonsInstantiated())
                .withMessageContaining("候选成员");
        assertThatIllegalStateException().isThrownBy(
                () -> config.permissionWritePolicyCheck(authorization::authorize).afterSingletonsInstantiated());
        var proxy = java.lang.reflect.Proxy.newProxyInstance(getClass().getClassLoader(),
                new Class<?>[]{PermissionAuthorizationExtService.class},
                (instance, method, arguments) -> method.invoke(actual, arguments));
        assertThatIllegalStateException().isThrownBy(() -> config.permissionWritePolicyCheck(
                (PermissionAuthorizationExtService) proxy).afterSingletonsInstantiated());
    }

    /** HTTP Cookie 例外必须同时满足显式 local profile、回环监听和回环前端来源。 */
    @Test
    void cleartextRequiresExplicitLoopbackDevelopment() {
        var env = new MockEnvironment().withProperty("reference.auth.origin", "http://127.0.0.1:5173")
                .withProperty("server.address", "127.0.0.1");
        assertThatIllegalStateException().isThrownBy(() -> new BrowserPolicy(env));
        env.setActiveProfiles("local");
        assertThat(new BrowserPolicy(env).refreshCookie("fixture", 300))
                .contains("HttpOnly", "SameSite=Strict", "Path=/api/auth").doesNotContain("Secure", "Domain");
        env.setProperty("server.address", "0.0.0.0");
        assertThatIllegalStateException().isThrownBy(() -> new BrowserPolicy(env));
        env.setProperty("server.address", "127.0.0.1");
        env.setProperty("reference.auth.origin", "http://reference.example");
        assertThatIllegalStateException().isThrownBy(() -> new BrowserPolicy(env));
        env.setProperty("reference.auth.origin", "https://reference.example");
        assertThat(new BrowserPolicy(env).refreshCookie("", 0)).contains("Secure", "Max-Age=0", "HttpOnly", "SameSite=Strict");
    }

    /** 缺少可信身份时全部 Web 管理动作都拒绝；误开引导和租户开关在装配阶段被拒绝。 */
    @Test
    void webDeploymentCannotEnableBootstrapOrTenantScope() {
        var config = new AuthWebConfiguration();
        var env = new MockEnvironment();
        var authorization = new ManagementAuthorization(mock(OperatorContext.class), null, null, null, null, null);
        var policy = config.webUserAuthorization(env, authorization);
        assertThat(Arrays.stream(UserAction.values()).noneMatch(action -> policy.isAllowed(1L, action, null))).isTrue();
        assertThat(Arrays.stream(UserAction.values()).noneMatch(action -> policy.isAllowed(1L, action, 1L))).isTrue();
        env.setProperty("platform.user.bootstrap-enabled", "true");
        assertThatIllegalStateException().isThrownBy(() -> config.webUserAuthorization(env, authorization));
        env.setProperty("platform.user.bootstrap-enabled", "false");
        env.setProperty("platform.auth.tenant-mode", "true");
        assertThatIllegalStateException().isThrownBy(() -> config.webUserAuthorization(env, authorization));
    }

    /** 只认可匹配主体且状态正常的权威快照，依赖故障及格式异常保留故障语义。 */
    @Test
    void permissionDirectoryDistinguishesIneligibilityFromBrokenAuthority() {
        var users = mock(UserAuthenticationService.class);
        var directory = new AuthWebConfiguration().permissionSubjects(users);
        when(users.findEligibility(42)).thenReturn(Optional.empty(),
                Optional.of(new AccountEligibility(42, AccountStatus.DISABLED, 2)),
                Optional.of(new AccountEligibility(42, AccountStatus.NORMAL, 3)),
                Optional.of(new AccountEligibility(99, AccountStatus.NORMAL, 4)))
                .thenThrow(new IllegalStateException("账户目录不可用"));
        assertThat(directory.isEligible(42)).isFalse();
        assertThat(directory.isEligible(42)).isFalse();
        assertThat(directory.isEligible(42)).isTrue();
        assertThatIllegalStateException().isThrownBy(() -> directory.isEligible(42));
        assertThatIllegalStateException().isThrownBy(() -> directory.isEligible(42));
    }

    /** 非租户系统只接受与 Auth 固定声明一致的 L1 解释，避免其他已签名元数据被当作用户或租户。 */
    @Test
    void requiresAuthoritativeOperatorClaims() {
        var config = new AuthWebConfiguration();
        var sessions = mock(AuthSessionService.class);
        var env = new MockEnvironment().withProperty("platform.security.user-id-claim", "iss");
        assertThatIllegalStateException().isThrownBy(() -> config.onlineDecoder(sessions, env));
        env.setProperty("platform.security.user-id-claim", "user_id");
        env.setProperty("platform.security.tenant-id-claim", "sub");
        assertThatIllegalStateException().isThrownBy(() -> config.onlineDecoder(sessions, env));
    }

    /** 用户名规则与 User 一致，先校验 ASCII 再折叠大小写；权威读取异常不能被适配为有效账户。 */
    @Test
    void directoryUsesUserCanonicalNamesAndPropagatesOutage() {
        var users = mock(UserAuthenticationService.class);
        var directory = new UserAuthAccountsAdapterServiceImpl(users);
        for (String input : List.of("BUYER.X", " Buyer.X ", "buyer.x")) {
            assertThat(directory.canonicalLogin(input)).isEqualTo("buyer.x");
        }
        for (String input : List.of("Kevin", "_buyer", "ab", "a".repeat(33))) {
            assertThat(directory.canonicalLogin(input)).isNull();
        }
        when(users.findEligibility(42)).thenReturn(Optional.empty()).thenThrow(new IllegalStateException());
        assertThat(directory.eligibility(42)).isEmpty();
        assertThatIllegalStateException().isThrownBy(() -> directory.eligibility(42));
    }
}
