package com.platform.reference.organization;

import java.util.Objects;

import com.platform.capability.organization.api.spi.OrganizationSubjectDirectoryAdapterService;
import com.platform.capability.organization.api.spi.OrganizationAuthorizationExtService;
import com.platform.capability.permission.api.spi.PermissionSubjectDirectoryAdapterService;
import com.platform.core.context.OperatorContext;
import com.platform.reference.iam.auth.CatalogRequest;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.warehouse.WarehouseOrganizations;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.capability.organization.api.enums.OrganizationAction.DISABLE_UNIT;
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
     * 新建可直接决策，解析出旧父或子树时再核资源。仅节点管理可写，停用在节点锁内核全域仓库。
     * 移动由 Organization 核对目标祖先链、整棵子树深度与环，不能移入失效节点。
     */
    @Bean
    OrganizationAuthorizationExtService organizationAuthorization(OperatorContext operator,
            ManagementAuthorization authorization, WarehouseOrganizations warehouseOrganizations,
            ReferenceWarehouseMapper warehouseMapper) {
        // 复用仅限本次身份与已批准的动作。停用时的仓库状态必须在实际检查点重读。
        return request -> {
            if (request == null || request.action() == null || request.operatorId() <= 0
                    || !GLOBAL.equals(request.scope()) || !Objects.equals(operator.getUserId(), request.operatorId())
                    || operator.getTenantId() != null) {
                return false;
            }
            return switch (request.action()) {
                case TREE -> warehouseOrganizations.matches(request)
                        || CatalogRequest.access(request.operatorId(), ORGANIZATION_READ) != null
                        || authorization.has(ORGANIZATION_READ);
                case READ_UNIT, ANCESTORS -> warehouseOrganizations.matches(request);
                case CREATE_UNIT, UPDATE_UNIT, MOVE_UNIT, ENABLE_UNIT, DISABLE_UNIT ->
                        (CatalogRequest.access(request.operatorId(), ORGANIZATION_MANAGE) != null
                                || authorization.canManage(ORGANIZATION_MANAGE))
                        && (request.action() != DISABLE_UNIT || request.unitId() != null
                                && (!request.resolved() || !warehouseMapper.hasEnabledWarehouse(request.unitId())));
                default -> false;
            };
        };
    }
}
