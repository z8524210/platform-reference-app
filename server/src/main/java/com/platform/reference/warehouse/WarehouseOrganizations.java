package com.platform.reference.warehouse;

import java.util.HashSet;
import java.util.List;
import java.util.function.Supplier;

import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.enums.OrganizationAction;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.warehouse.WarehouseDtos.Choice;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.capability.organization.api.enums.OrganizationAction.*;

/**
 * 将已授权仓库操作需要的组织事实限定在同步调用期间。仓库包外只开放 SPI 匹配判断，
 * 不能直接请求名称、任意组织详情或完整组织树。
 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class WarehouseOrganizations {
    private final ThreadLocal<Read> current = new ThreadLocal<>();
    private final ObjectProvider<OrganizationQueryService> queries;

    /** 查询服务创建时要注入组织授权 SPI，实际查询留到已核准业务操作中解析。 */
    WarehouseOrganizations(ObjectProvider<OrganizationQueryService> queries) {
        this.queries = queries;
    }

    /** 仓库只为有效归属校验和可选组织读取临时开放一项用途。 */
    private record Read(long actor, OrganizationAction action, Long unitId) {}

    /** 仅对本次业务操作者、动作及真实起始组织放行。 */
    public boolean matches(OrganizationAuthorizationRequest request) {
        return new Read(request.operatorId(), request.action(), request.unitId()).equals(current.get());
    }

    /** 新建、改归属和启用时同时检查节点及祖先链，任职和组织关系不产生任何仓库范围。 */
    long requireEffective(long actor, long unitId) {
        var node = unit(actor, unitId);
        if (!node.enabled() || read(new Read(actor, ANCESTORS, unitId),
                () -> queries.getObject().ancestors(GLOBAL, unitId)).stream().anyMatch(ancestor -> !ancestor.enabled())) {
            throw new PolicyConflict("所属组织或上级组织已停用，请选择有效组织。");
        }
        return node.version();
    }

    /** 只有持有创建资格或已获准编辑具体仓库的操作可调用。对外只返回有效选项。 */
    List<Choice> choices(long actor) {
        var tree = read(new Read(actor, TREE, null), () -> queries.getObject().tree(GLOBAL, null));
        return effectiveChoices(tree);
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

    /** 名称与启用校验只读取该节点本身。 */
    private OrganizationUnit unit(long actor, long unitId) {
        return read(new Read(actor, READ_UNIT, unitId), () -> queries.getObject().unit(GLOBAL, unitId));
    }

    /** 拒绝重入，异常时同样清理，避免线程复用继承上次仓库业务的读取许可。 */
    private <T> T read(Read request, Supplier<T> query) {
        if (current.get() != null) {
            throw new IllegalStateException("组织事实读取不可重入");
        }
        current.set(request);
        try {
            return query.get();
        } finally {
            current.remove();
        }
    }
}
