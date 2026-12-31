package com.platform.reference.administration;

import java.util.List;
import java.util.Set;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.query.UserSearchQuery;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.WarehouseScopeService.Mode;
import com.platform.reference.iam.authorization.WarehouseScopeService.Preview;
import com.platform.reference.iam.authorization.WarehouseScopeService.Range;
import com.platform.reference.iam.authorization.WarehouseScopeService.View;
import org.assertj.core.api.ThrowableAssert;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.transaction.PlatformTransactionManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.mock.web.MockHttpServletRequest;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 真实管理策略与控制器，模拟外部业务接口，核对目录和旧完整资料的独立协议。 */
class UserDirectoryTest {
    private static final String PATH = "/api/admin/user-directory";
    private static final Set<String> PAGE_ACTIONS = Set.of(USER_DIRECTORY_READ, USER_READ, USER_UPDATE,
            USER_DISABLE, USER_RESTORE, USER_RESET, USER_ROLES, WAREHOUSE_SCOPE_MANAGE, WAREHOUSE_READ);
    private static final Set<String> DIRECTORY = Set.of(USER_DIRECTORY_READ, USER_READ);
    private static final long ACTOR = 49;
    private static final long TARGET = 9007199254740993L;
    private final ObjectMapper mapper = new ObjectMapper();
    private final PageRequest page = new PageRequest(1, 20);
    private final PermissionEligibilityService permissions = mock(PermissionEligibilityService.class);
    private final UserManagementService users = mock(UserManagementService.class);
    private UserAdministrationController controller;

    @BeforeEach
    void configure() {
        var operator = mock(OperatorContext.class);
        when(operator.getUserId()).thenReturn(ACTOR);
        when(operator.requireUserId()).thenReturn(ACTOR);
        when(operator.getTenantId()).thenReturn(null);
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", permissions);
        var policy = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                null, null, null, null);
        controller = new UserAdministrationController(
                new UserAdministrationService(users, policy, mock(PlatformTransactionManager.class)));
    }

    /** 保留原始关键词交 User 统一校验，同一页只调用一次摘要服务，目录动作不由修改权单独产生。 */
    @Test
    void forwardsOnlyDirectoryCriteriaAndReturnsExactlySixFields() throws Exception {
        var rights = Set.of(USER_DIRECTORY_READ, USER_UPDATE, USER_ROLES, WAREHOUSE_SCOPE_MANAGE);
        when(permissions.matchedPermissions(GLOBAL, DIRECTORY)).thenReturn(Set.of(USER_DIRECTORY_READ));
        when(permissions.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(rights);
        var query = new UserSearchQuery("　%_  ", TARGET, AccountStatus.DISABLED);
        var user = new UserSummary(TARGET, "night", "同名", AccountStatus.DISABLED);
        when(users.searchUsers(query, page)).thenReturn(new PageResult<>(page, 1, List.of(user)));
        var result = controller.directory(page, query.keyword(), Long.toString(TARGET), "DISABLED");
        assertThat(result.request()).isEqualTo(page);
        assertThat(result.totalItems()).isOne();
        assertThat(mapper.valueToTree(result.items()).get(0)).isEqualTo(mapper.readTree("""
                {"id":"9007199254740993","username":"night","nickname":"同名",
                 "status":"DISABLED","actions":[],"protectedAccount":null}
                """));
        verify(users).searchUsers(query, page);
        verifyNoMoreInteractions(users);
    }

    /** 即使查询本人，失权也不得调用查询，依赖故障不折算为空页。查询期间失权不交付原结果。 */
    @Test
    void checksBeforeLookupAndRechecksBeforePublishingThePage() {
        var query = new UserSearchQuery(null, ACTOR, null);
        when(permissions.matchedPermissions(GLOBAL, DIRECTORY)).thenReturn(Set.of());
        // 只有修改权时目录无匹配。无权读取时不应再读取页面上的其他按钮。
        when(permissions.matchedPermissions(GLOBAL, PAGE_ACTIONS)).thenReturn(Set.of(USER_UPDATE));
        var call = (ThrowableAssert.ThrowingCallable) () -> controller.directory(page, null, Long.toString(ACTOR), null);
        assertThatThrownBy(call).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
        var dependency = new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        when(permissions.matchedPermissions(GLOBAL, DIRECTORY)).thenThrow(dependency);
        assertThatThrownBy(call).isSameAs(dependency);
        verifyNoInteractions(users);
        verify(permissions, never()).matchedPermissions(GLOBAL, PAGE_ACTIONS);
        doReturn(Set.of(USER_READ)).when(permissions).matchedPermissions(GLOBAL, DIRECTORY);
        doReturn(Set.of()).when(permissions).matchedPermissions(GLOBAL, PAGE_ACTIONS);
        when(users.searchUsers(query, page)).thenReturn(new PageResult<>(page, 0, List.of()));
        assertThatThrownBy(call).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isEqualTo(PermissionErrorCode.ACCESS_DENIED));
        verify(users).searchUsers(query, page);
        verifyNoMoreInteractions(users);
    }

    /** 不能让空值、溢出、符号及错误大小写丢失后扩大结果。 */
    @Test
    void rejectsNonCanonicalIdentifiersAndStatusesBeforeAnyLookup() {
        for (String value : List.of("", " ", "+1", "-1", "01", "0", "1.0", "1e2", "１", "9223372036854775808")) {
            assertThatThrownBy(() -> controller.directory(page, null, value, null)).isInstanceOfSatisfying(
                    CoreException.class, failure -> assertThat(failure.errorCode()).isEqualTo(CoreErrorCode.INVALID_ARGUMENT));
        }
        for (String value : List.of("", "normal", "DISABLED ", "0", "all")) {
            assertThatThrownBy(() -> controller.directory(page, null, null, value)).isInstanceOfSatisfying(
                    CoreException.class, failure -> assertThat(failure.errorCode()).isEqualTo(CoreErrorCode.INVALID_ARGUMENT));
        }
        verifyNoInteractions(users, permissions);
    }

    /** 单值白名单只针对目录 GET，不能扩大旧列表、写入或详情的许可范围。 */
    @Test
    void onlyExactDirectoryGetAcceptsSingleValuedFilters() {
        var advice = new AdministrationWebAdvice();
        for (String field : List.of("keyword", "status", "userId", "pageNumber", "pageSize")) {
            var request = new MockHttpServletRequest("GET", PATH);
            request.addParameter(field, "1");
            advice.checkParameters(request);
            request.addParameter(field, "1");
            assertThatThrownBy(() -> advice.checkParameters(request)).isInstanceOf(CoreException.class);
        }
        for (String method : List.of("POST", "PUT", "DELETE", "HEAD")) {
            var request = new MockHttpServletRequest(method, PATH);
            request.addParameter("keyword", "x");
            assertThatThrownBy(() -> advice.checkParameters(request)).isInstanceOf(CoreException.class);
        }
        for (String path : List.of("/api/admin/users", "/api/admin/users/1", PATH + "/")) {
            var request = new MockHttpServletRequest("GET", path);
            request.addParameter("userId", "1");
            assertThatThrownBy(() -> advice.checkParameters(request)).isInstanceOf(CoreException.class);
        }
    }

    /** 仓库办理只追加目标和已核对的双范围，保留原顶层属性和长 ID、版本的字符串语义。 */
    @Test
    void warehouseResponsesIdentifySubjectAndProposalWithoutNestingLegacyFields() throws Exception {
        String id = Long.toString(TARGET);
        var read = new Range(Mode.SPECIFIED, List.of(id));
        var write = new Range(Mode.NONE, List.of());
        var view = new View(read, write, TARGET, List.of());
        var current = new WarehouseScopeController.CurrentScope(id, view);
        assertThat(mapper.valueToTree(current).size()).isEqualTo(5);
        assertThat(mapper.valueToTree(current).path("subjectId").textValue()).isEqualTo(id);
        assertThat(mapper.valueToTree(current).path("version").textValue()).isEqualTo(id);
        var preview = new Preview(true, false, List.of(), "fingerprint", null, null);
        var proposal = new WarehouseScopeController.ReviewedScope(read, write, id);
        var impact = new WarehouseScopeController.ScopeImpact(id, proposal, preview);
        JsonNode result = mapper.valueToTree(impact);
        assertThat(result).isEqualTo(mapper.readTree("""
                {"subjectId":"9007199254740993","proposal":{
                 "read":{"mode":"SPECIFIED","warehouseIds":["9007199254740993"]},
                 "write":{"mode":"NONE","warehouseIds":[]},"version":"9007199254740993"},
                 "changed":true,"requiresCheck":false,"sensitive":[],"fingerprint":"fingerprint",
                 "creationBefore":null,"creationAfter":null}
                """));
    }
}
