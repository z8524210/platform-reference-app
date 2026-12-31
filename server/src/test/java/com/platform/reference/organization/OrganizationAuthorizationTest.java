package com.platform.reference.organization;

import java.util.List;
import java.util.Map;

import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationScope;
import com.platform.capability.organization.api.enums.OrganizationAction;
import com.platform.capability.organization.api.spi.OrganizationAuthorizationExtService;
import com.platform.capability.organization.api.spi.OrganizationUnitNameAuthorizationExtService;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.core.context.OperatorContext;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.warehouse.WarehouseOrganizations;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.beans.factory.support.RootBeanDefinition;

import static com.platform.capability.organization.api.enums.OrganizationAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

/** 验证组织节点写入必须兼具系统资格与当前动作，组织角色不能覆盖仓库业务约束。 */
class OrganizationAuthorizationTest {
    private final OperatorContext operator = mock(OperatorContext.class);
    private final PermissionEligibilityService eligibility = mock(PermissionEligibilityService.class);
    private final ReferenceWarehouseMapper warehouses = mock(ReferenceWarehouseMapper.class);
    private OrganizationAuthorizationExtService policy;

    /** 仅考察组织写动作及未开放的接口，不进入仓库内部读取分支。 */
    @BeforeEach
    void configure() {
        when(operator.getTenantId()).thenReturn(null);
        when(operator.getUserId()).thenReturn(72L);
        when(operator.requireUserId()).thenReturn(72L);
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", eligibility);
        var authorization = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                null, null, null, null);
        beans.registerSingleton("warehouseMapper", warehouses);
        beans.registerBeanDefinition("warehouseOrganizations",
                new RootBeanDefinition(WarehouseOrganizations.class, RootBeanDefinition.AUTOWIRE_CONSTRUCTOR, false));
        policy = new OrganizationConfiguration().organizationAuthorization(operator, authorization,
                beans.getBean(WarehouseOrganizations.class), warehouses);
    }

    /** 没有当前仓库页用途时，即使可以读组织树也不能单独批查名称。 */
    @Test
    void treeAuthorizationDoesNotPermitNameLookups() {
        when(eligibility.hasPermission(PermissionScope.GLOBAL, ORGANIZATION_READ)).thenReturn(true);
        assertThat(policy.authorize(request(TREE))).isTrue();
        assertThat(policy).isNotInstanceOf(OrganizationUnitNameAuthorizationExtService.class);
        assertThat(policy.authorize(request(READ_UNIT))).isFalse();
        assertThat(policy.authorize(request(ANCESTORS))).isFalse();
    }

    /** 普通查询、管理动作和系统角色互不替代，组织 SPI 在每次回调都重查实际资格。 */
    @Test
    void requiresBothCurrentActionAndSystemQualification() {
        var change = request(UPDATE_UNIT);
        when(eligibility.hasPermission(PermissionScope.GLOBAL, ORGANIZATION_READ)).thenReturn(true);
        assertThat(policy.authorize(change)).isFalse();
        when(eligibility.hasPermission(PermissionScope.GLOBAL, ORGANIZATION_MANAGE)).thenReturn(true);
        assertThat(policy.authorize(change)).isFalse();
        grantSystemRole();
        assertThat(policy.authorize(change)).isTrue();
        when(operator.getUserId()).thenReturn(73L);
        assertThat(policy.authorize(change)).isFalse();
        when(operator.getUserId()).thenReturn(72L);
        when(operator.getTenantId()).thenReturn(1L);
        assertThat(policy.authorize(change)).isFalse();
    }

    /** 禁止停用仍有启用仓库的组织，并拒绝组织管理之外的任职和岗位入口。 */
    @Test
    void deniesInvalidOwnersAndUnopenedActions() {
        grantSystemRole();
        when(eligibility.hasPermission(PermissionScope.GLOBAL, ORGANIZATION_MANAGE)).thenReturn(true);
        var preliminary = new OrganizationAuthorizationRequest(72L, OrganizationScope.GLOBAL, DISABLE_UNIT,
                8L, null, null, null, null, null, List.of(), List.of(), Map.of(), false);
        assertThat(policy.authorize(preliminary)).isTrue();
        org.mockito.Mockito.verifyNoInteractions(warehouses);
        when(warehouses.hasEnabledWarehouse(8L)).thenReturn(true, false);
        assertThat(policy.authorize(request(DISABLE_UNIT))).isFalse();
        assertThat(policy.authorize(request(DISABLE_UNIT))).isTrue();
        for (var action : List.of(CREATE_ASSIGNMENT, EFFECTIVE_ASSIGNMENTS, CREATE_POSITION, LIST_POSITIONS)) {
            assertThat(policy.authorize(request(action))).isFalse();
        }
    }

    /** 只有有效的 GLOBAL 系统角色满足核心管理资格。 */
    private void grantSystemRole() {
        when(eligibility.effectiveRoles(PermissionScope.GLOBAL, 72L)).thenReturn(List.of(
                new PermissionRole(1L, PermissionScope.GLOBAL, SYSTEM_ADMIN, "系统管理员", null, true)));
    }

    /** 构造已解析的范围，不引用平台内部实现。 */
    private OrganizationAuthorizationRequest request(OrganizationAction action) {
        return new OrganizationAuthorizationRequest(72L, OrganizationScope.GLOBAL, action, 8L, null, null, null,
                null, null, List.of(8L), List.of(), Map.of(), true);
    }
}
