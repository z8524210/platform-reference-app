package com.platform.reference.iam.auth;

import java.util.Locale;
import java.util.Optional;
import java.util.regex.Pattern;

import com.platform.capability.auth.api.spi.AuthAccountsAdapterService;
import com.platform.capability.user.api.dto.UserCredentials;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserAuthenticationService;

/** 将 User 公开的密码鉴别与实时资格适配给 Auth。两项读取的异常均交给 Auth 处理。 */
record UserAuthAccountsAdapterServiceImpl(UserAuthenticationService userAuthenticationService) implements AuthAccountsAdapterService {
    private static final Pattern USERNAME = Pattern.compile("[A-Za-z0-9][A-Za-z0-9_.-]{2,31}");

    /** 先按 User 契约剔除外围空白并验证 ASCII 字符，再合并大小写等价的登录计数。 */
    @Override
    public String canonicalLogin(String username) {
        String candidate = username.strip();
        return USERNAME.matcher(candidate).matches() ? candidate.toLowerCase(Locale.ROOT) : null;
    }

    /** 登录时从同一次密码鉴别取得主体和资格版本，保留 User 的统一拒绝语义。 */
    @Override
    public Optional<Eligibility> verify(String username, String password) {
        return userAuthenticationService.verify(new UserCredentials(username, password))
                .map(verified -> new Eligibility(verified.userId(), verified.eligibilityVersion(), true));
    }

    /** 在线认证及刷新各自重新读取已提交的账户状态。 */
    @Override
    public Optional<Eligibility> eligibility(long userId) {
        return userAuthenticationService.findEligibility(userId).map(account -> new Eligibility(account.userId(),
                account.eligibilityVersion(), account.status() == AccountStatus.NORMAL));
    }
}
