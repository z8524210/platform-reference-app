package com.platform.reference.organization;

import java.util.Objects;

import com.platform.capability.organization.api.spi.OrganizationAuthorizationExtService;
import com.platform.capability.organization.api.spi.OrganizationSubjectDirectoryAdapterService;
import com.platform.capability.permission.api.spi.PermissionSubjectDirectoryAdapterService;
import com.platform.core.context.OperatorContext;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.warehouse.WarehouseOrganizations;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** GLOBAL 组织中心的客户侧接线。组织管理覆盖全企业，不向仓库查询者隐式开放组织树。 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class OrganizationConfiguration {
    /** 与 Permission 复用同一个 User.findEligibility 权威适配，停用、缺失和来源故障保留原语义。 */
    @Bean
    OrganizationSubjectDirectoryAdapterService organizationSubjects(PermissionSubjectDirectoryAdapterService subjects) {
        return subjects::isEligible;
    }

    /**
     * 平台在解析前、组织锁内及提交前分别核对。仅节点管理可写，停用还须满足应用的全域仓库约束。
     * 移动由 Organization 核对目标祖先链、整棵子树深度与环，不能移入失效节点。
     */
    @Bean
    OrganizationAuthorizationExtService organizationAuthorization(OperatorContext operator,
            ManagementAuthorization authorization, WarehouseOrganizations warehouseOrganizations,
            ReferenceWarehouseMapper warehouseMapper) {
        return request -> {
            if (request == null || request.action() == null || !GLOBAL.equals(request.scope())
                    || request.operatorId() <= 0 || !Objects.equals(operator.getUserId(), request.operatorId())
                    || operator.getTenantId() != null) {
                return false;
            }
            return switch (request.action()) {
                case TREE -> warehouseOrganizations.matches(request) || authorization.has(ORGANIZATION_READ);
                case READ_UNIT, ANCESTORS -> warehouseOrganizations.matches(request);
                case CREATE_UNIT, UPDATE_UNIT, MOVE_UNIT, ENABLE_UNIT -> authorization.canManage(ORGANIZATION_MANAGE);
                case DISABLE_UNIT -> authorization.canManage(ORGANIZATION_MANAGE)
                        && request.unitId() != null && !warehouseMapper.hasEnabledWarehouse(request.unitId());
                default -> false;
            };
        };
    }
}
