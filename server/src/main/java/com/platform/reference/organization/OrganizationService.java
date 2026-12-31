package com.platform.reference.organization;

import java.util.List;

import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.organization.api.service.OrganizationManagementService;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.AdministrationDtos.StrictInput;
import com.platform.reference.administration.BusinessEvents;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.reference.administration.CatalogInput.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 组织节点编排。每次变更及内部审计均由 Organization 独立提交，L3 不再叠加写事务。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class OrganizationService {
    private final ManagementAuthorization authorization;
    private final OrganizationManagementService management;
    private final OrganizationQueryService queries;
    private final ReferenceWarehouseMapper warehouseMapper;

    /** 组织资料只经公开 API 操作，仓库校验只使用应用自己的表。 */
    OrganizationService(ManagementAuthorization authorization, OrganizationManagementService management,
                        OrganizationQueryService queries, ReferenceWarehouseMapper warehouseMapper) {
        this.authorization = authorization;
        this.management = management;
        this.queries = queries;
        this.warehouseMapper = warehouseMapper;
    }

    /** 父标识为空表示根，编码创建后固定，说明可空。 */
    record Create(String parentId, String code, String name, String description, Integer sortOrder)
            implements StrictInput {}

    /** 节点编辑只接收名称、可空说明、排序和原版本。 */
    record Edit(Long version, String name, String description, Integer sortOrder) implements StrictInput {}

    /** 空父标识表示移至根层。 */
    record Move(Long version, String parentId) implements StrictInput {}

    /** 按层返回节点，前端依靠父标识构树，管理视图保留停用节点。 */
    record Node(String id, String parentId, String code, String name, String description, int sortOrder,
                boolean enabled, long version) {
        /** 只输出节点资料，父标识缺失时明确为根。 */
        static Node from(OrganizationUnit unit) {
            return new Node(Long.toString(unit.id()), unit.parentId() == null ? null : unit.parentId().toString(),
                    unit.code(), unit.name(), unit.description(), unit.sortOrder(), unit.enabled(), unit.version());
        }
    }

    /** 读取整棵组织森林须具备独立查询动作。 */
    List<Node> tree() {
        authorization.catalog(ORGANIZATION_READ);
        return queries.tree(GLOBAL, null).stream().map(Node::from).toList();
    }

    /** 父链有效性、稳定编码唯一性和树深度由组织中心在作用域锁内核对。 */
    Saved create(Create input) {
        authorization.catalog(ORGANIZATION_MANAGE);
        return saved(management.create(GLOBAL, parent(input.parentId()), code(input.code()), text(input.name(), 120, "名称"),
                optional(input.description(), 500, "说明"), required(input.sortOrder())));
    }

    /** 仅改节点资料，组织归属变化单独通过移动入口处理。 */
    Saved edit(long id, Edit input) {
        authorization.catalog(ORGANIZATION_MANAGE, id);
        return saved(management.update(GLOBAL, positive(id), positive(input.version()), text(input.name(), 120, "名称"),
                optional(input.description(), 500, "说明"), required(input.sortOrder())));
    }

    /** 移动不触碰仓库资源关系，保持直接授予语义。 */
    Saved move(long id, Move input) {
        authorization.catalog(ORGANIZATION_MANAGE, id);
        return saved(management.move(GLOBAL, positive(id), positive(input.version()), parent(input.parentId())));
    }

    /** 由平台锁住停用目标后核在用仓库、启用子节点及可能生效的任职。 */
    Saved status(long id, Status input) {
        authorization.catalog(ORGANIZATION_MANAGE, id);
        positive(id);
        try {
            return saved(management.setEnabled(GLOBAL, id, input.version(), input.enabled()));
        } catch (CoreException failure) {
            // L2 只报告策略拒绝。仅对已获管理许可的停用请求核实冲突，不能把其他拒绝一概解释为仓库在用。
            if (!input.enabled() && failure.errorCode() == OrganizationErrorCode.ACCESS_DENIED
                    && warehouseMapper.hasEnabledWarehouse(id)) {
                BusinessEvents.record("organization", "disable", "warehouse-in-use");
                throw new PolicyConflict("该组织仍有启用的仓库，请先调整仓库归属或停用相关仓库。");
            }
            throw failure;
        }
    }

    /** 只有 null 表示根，非法标识不得回退成根节点。 */
    private Long parent(String value) {
        return value == null ? null : id(value);
    }

    /** 直接使用独立提交的结果，避免写入成功后因二次查询失败而错报。 */
    private Saved saved(OrganizationUnit unit) {
        return new Saved(unit.id(), unit.version());
    }
}
