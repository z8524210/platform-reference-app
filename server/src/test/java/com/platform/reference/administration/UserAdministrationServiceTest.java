package com.platform.reference.administration;

import java.time.Instant;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.AdministrationDtos.EditProfileInput;
import com.platform.reference.administration.AdministrationDtos.ProfileInput;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.PolicyConflict;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.transaction.PlatformTransactionManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 从管理服务入口观察操作次序。以同线程变更资格检验本人分支、旧端兼容及失败后的隔离。 */
class UserAdministrationServiceTest {
    private static final long ACTOR = 73;
    private static final ProfileInput ORIGINAL = new ProfileInput("原昵称", "retained.png", null, null);
    private static final EditProfileInput EDIT = new EditProfileInput("新昵称", null, null, null, ORIGINAL);
    private static final EditProfileInput LEGACY = new EditProfileInput("新昵称", null, null, null, null);
    private final Set<String> granted = new HashSet<>();
    private final UserManagementService users = mock(UserManagementService.class);
    private ManagementAuthorization policy;
    private UserAdministrationService service;

    @BeforeEach
    void configure() {
        var operator = mock(OperatorContext.class);
        when(operator.requireUserId()).thenReturn(ACTOR);
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        var eligibility = mock(PermissionEligibilityService.class);
        when(eligibility.hasPermission(eq(GLOBAL), anyString())).thenAnswer(call -> granted.contains(call.getArgument(1)));
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        // 缺权应先拒绝，合法本人编辑无需目标关系。非本人目标保护由管理 SPI 用例和实库另验。
        policy = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                null, null, null, null);
        service = new UserAdministrationService(users, policy, mock(PlatformTransactionManager.class));
    }

    /** 任一前提缺失，含仅修改及目录加修改，无论有无原值均不得取资料或写入。 */
    @Test
    void rejectsBeforeReadingOrWritingProfiles() {
        for (var rights : List.of(Set.of(USER_UPDATE), Set.of(USER_DIRECTORY_READ, USER_UPDATE), Set.of(USER_READ))) {
            granted.clear();
            granted.addAll(rights);
            for (long target : List.of(ACTOR, ACTOR + 1)) {
                for (var input : List.of(EDIT, LEGACY)) {
                    assertThatThrownBy(() -> service.updateProfile(target, input))
                            .isInstanceOfSatisfying(CoreException.class,
                                    failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
                }
            }
        }
        verifyNoInteractions(users);
    }

    /** 成功、并发冲突与依赖故障都不向同线程的下一次读取传递权限。 */
    @Test
    void normalReadIsRequiredEvenForLegacyEditsAndAfterFailure() {
        var changed = new UserProfile(EDIT.nickname(), ORIGINAL.avatar(), null, null);
        when(users.findById(ACTOR)).thenReturn(Optional.of(account(ORIGINAL.profile())))
                .thenReturn(Optional.of(account(ORIGINAL.profile())))
                .thenReturn(Optional.of(account(changed)))
                .thenThrow(new IllegalStateException("读取失败"));
        when(users.updateProfile(ACTOR, changed)).thenReturn(account(changed));
        granted.add(USER_UPDATE);
        for (var input : List.of(EDIT, LEGACY)) {
            granted.add(USER_READ);
            var receipt = service.updateProfile(ACTOR, input);
            assertThat(receipt.id()).isEqualTo(Long.toString(ACTOR));
            assertThat(receipt.profile()).isEqualTo(changed);
            assertThat(receipt.actions()).isEmpty();
            assertThat(receipt.protectedAccount()).isNull();
            revokeAndCheckRead();
        }
        granted.add(USER_READ);
        assertThatThrownBy(() -> service.updateProfile(ACTOR, EDIT)).isInstanceOf(PolicyConflict.class);
        revokeAndCheckRead();
        granted.add(USER_READ);
        assertThatIllegalStateException().isThrownBy(() -> service.updateProfile(ACTOR, EDIT));
        revokeAndCheckRead();
        verify(users, times(4)).findById(ACTOR);
        verify(users, times(2)).updateProfile(ACTOR, changed);
        verifyNoMoreInteractions(users);
    }

    private void revokeAndCheckRead() {
        granted.remove(USER_READ);
        assertThat(policy.userAllowed(ACTOR, UserAction.READ, ACTOR)).isFalse();
        assertThatThrownBy(() -> service.account(ACTOR)).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
    }

    private static UserAccount account(UserProfile profile) {
        return new UserAccount(ACTOR, "employee", profile, AccountStatus.NORMAL, 1,
                Instant.EPOCH, ACTOR, Instant.EPOCH, ACTOR);
    }
}
