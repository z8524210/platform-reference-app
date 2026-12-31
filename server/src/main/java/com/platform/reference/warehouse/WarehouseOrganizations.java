package com.platform.reference.warehouse;

import java.util.HashSet;
import java.util.List;

import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.warehouse.WarehouseDtos.Choice;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.capability.organization.api.enums.OrganizationAction.TREE;

/** 归属只核对节点和祖先。展示可选列表才在获准的同步调用中请求组织树。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class WarehouseOrganizations {
    // Organization 的链长上限含目标本身。
    private static final int MAX_ANCESTORS = 63;
    private final ThreadLocal<Long> chooser = new ThreadLocal<>();
    private final ObjectProvider<OrganizationQueryService> queries;
    private final ReferenceWarehouseMapper mapper;

    /** 组织查询服务延迟解析，避免与组织授权 SPI 循环依赖。 */
    WarehouseOrganizations(ObjectProvider<OrganizationQueryService> queries, ReferenceWarehouseMapper mapper) {
        this.queries = queries;
        this.mapper = mapper;
    }

    /** 仅对本次操作者读取整棵候选树开放，不能转作节点详情或任意子树查询。 */
    public boolean matches(OrganizationAuthorizationRequest request) {
        return request.action() == TREE && request.unitId() == null
                && Long.valueOf(request.operatorId()).equals(chooser.get());
    }

    /** 仓库写事务在读取祖先前先锁归属节点。组织写本身禁止把启用子树移到停用父级下。 */
    void requireEffective(long unitId) {
        var node = mapper.lockOrganization(unitId);
        if (node == null) {
            throw new CoreException(OrganizationErrorCode.NOT_FOUND);
        }
        if (!node.enabled()) {
            throw new PolicyConflict("所属组织或上级组织已停用，请选择有效组织。");
        }
        if (node.parentId() == null) {
            return;
        }
        var parents = mapper.ancestors(node.parentId(), MAX_ANCESTORS);
        if (parents.isEmpty() || parents.get(parents.size() - 1).parentId() != null) {
            throw new CoreException(parents.size() == MAX_ANCESTORS
                    ? OrganizationErrorCode.TREE_CONFLICT : OrganizationErrorCode.NOT_FOUND);
        }
        if (parents.stream().anyMatch(parent -> !parent.enabled())) {
            throw new PolicyConflict("所属组织或上级组织已停用，请选择有效组织。");
        }
    }

    /** 新建或编辑目标已授权才读取选项，异常后也不得留下许可。 */
    List<Choice> choices(long actor) {
        if (chooser.get() != null) {
            throw new IllegalStateException("组织事实读取不可重入");
        }
        chooser.set(actor);
        try {
            return effectiveChoices(queries.getObject().tree(GLOBAL, null));
        } finally {
            chooser.remove();
        }
    }

    /** 平台按层返回。仅当有效父节点已进入本批选项时，才允许子节点入选并披露该父子关系。 */
    static List<Choice> effectiveChoices(List<OrganizationUnit> tree) {
        var effective = new HashSet<Long>();
        var result = new java.util.ArrayList<Choice>();
        for (var node : tree) {
            if (node.enabled() && (node.parentId() == null || effective.contains(node.parentId()))) {
                effective.add(node.id());
                result.add(new Choice(Long.toString(node.id()), node.code(), node.name(),
                        node.parentId() == null ? null : node.parentId().toString()));
            }
        }
        return List.copyOf(result);
    }
}
