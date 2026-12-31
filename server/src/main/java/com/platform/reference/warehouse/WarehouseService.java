package com.platform.reference.warehouse;

import java.util.List;
import java.util.Objects;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.framework.mybatis.MybatisPages;
import com.platform.reference.administration.BusinessEvents;
import com.platform.reference.administration.CatalogInput;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.iam.authorization.WarehouseScopeStore.Access;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.dao.DataRetrievalFailureException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.administration.CatalogInput.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static com.platform.reference.warehouse.WarehouseDtos.*;

/** 使用同一次请求的功能和个人范围授权，提交时只协调实际组织行和仓库资料版本。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class WarehouseService {
    private final ManagementAuthorization authorization;
    private final ReferenceWarehouseMapper warehouseMapper;
    private final WarehouseOrganizations organizations;
    private final MybatisPages pages;
    private final TransactionTemplate pageSnapshot;
    private final TransactionTemplate writes;

    /** 仓库总数、数据页与组织名称使用同一短读快照。 */
    WarehouseService(ManagementAuthorization authorization, ReferenceWarehouseMapper warehouseMapper,
                     WarehouseOrganizations organizations, MybatisPages pages,
                     PlatformTransactionManager manager) {
        this.authorization = authorization;
        this.warehouseMapper = warehouseMapper;
        this.organizations = organizations;
        this.pages = pages;
        writes = new TransactionTemplate(manager);
        pageSnapshot = new TransactionTemplate(manager);
        pageSnapshot.setReadOnly(true);
        pageSnapshot.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
    }

    /** 数据库按同一范围完成总数与分页，页内仓库只关联自己的组织名称。 */
    PageResult<View> list(PageRequest request, String keyword, Boolean enabled) {
        var access = authorization.catalog(WAREHOUSE_READ);
        String term = CatalogInput.keyword(keyword);
        var page = pages.<ReferenceWarehouseEntity>query(request);
        page.setOptimizeCountSql(false);
        // 总数、数据行和名称共用读快照，不套用核权后新授予的范围。
        var result = Objects.requireNonNull(pageSnapshot.execute(transaction ->
                pages.result(warehouseMapper.search(page, access.warehouses(), term, enabled))));
        var items = result.items().stream().map(row -> View.from(row, access)).toList();
        return new PageResult<>(result.request(), result.totalItems(), items);
    }

    /** 不可见与不存在统一拒绝，不返回组织资料。 */
    View detail(long id) {
        var access = authorization.catalog(WAREHOUSE_READ, id);
        if (!access.warehouses().readable(positive(id))) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var row = warehouseMapper.findDetail(id);
        if (row == null) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return View.from(row, access);
    }

    /** 新建需全仓资格；编辑只能为当前可修改的具体仓库读取有效选项。 */
    List<Choice> choices(Long warehouseId) {
        var access = authorization.catalog(warehouseId == null ? WAREHOUSE_CREATE : WAREHOUSE_UPDATE, warehouseId);
        if (warehouseId != null) {
            maintainable(access.warehouses(), warehouseId);
        }
        return organizations.choices(access.actor());
    }

    /** 新建须显式全仓查看，归属检查和写入在一个业务事务内完成。 */
    Saved create(Create input) {
        authorization.catalog(WAREHOUSE_CREATE);
        var row = ReferenceWarehouseEntity.create(code(input.code()), text(input.name(), 120, "名称"), id(input.organizationId()),
                optional(input.address(), 255, "地址"), optional(input.description(), 500, "说明"));
        return writes.execute(status -> {
            organizations.requireEffective(row.getOrganizationId());
            return insert(row);
        });
    }

    /** 在已锁定的数据条件下创建，主键冲突或未回填均不得记录成功。 */
    private Saved insert(ReferenceWarehouseEntity row) {
        try {
            if (warehouseMapper.insert(row) != 1 || row.getId() == null || row.getId() <= 0) {
                throw new DataRetrievalFailureException("未取得新增仓库标识");
            }
        } catch (DuplicateKeyException duplicate) {
            throw new PolicyConflict("仓库编码已使用，请检查已有仓库或更换编码。");
        }
        BusinessEvents.afterCommit("warehouse", "create", row.getId());
        return new Saved(row.getId(), row.getVersion());
    }

    /** 停用仓库可保留失效归属。维护启用仓或更换归属时必须核准整条组织链。 */
    Saved edit(long id, Edit input) {
        var access = authorization.catalog(WAREHOUSE_UPDATE, id);
        var row = maintainable(access.warehouses(), id);
        long version = positive(input.version());
        requireVersion(row, version);
        long organizationId = CatalogInput.id(input.organizationId());
        return writes.execute(status -> {
            if (row.isEnabled() || row.getOrganizationId() != organizationId) {
                organizations.requireEffective(organizationId);
            }
            int changed = warehouseMapper.edit(access.actor(), row.getId(), version, text(input.name(), 120, "名称"), organizationId,
                    optional(input.address(), 255, "地址"), optional(input.description(), 500, "说明"));
            var saved = updated(changed, id, version);
            BusinessEvents.afterCommit("warehouse", "edit", id);
            return saved;
        });
    }

    /** 重新启用须重验组织，停用不删除授权关系。相同状态只返回本次读到的版本。 */
    Saved status(long id, Status input) {
        var access = authorization.catalog(WAREHOUSE_STATUS, id);
        var row = maintainable(access.warehouses(), id);
        requireVersion(row, input.version());
        if (row.isEnabled() == input.enabled()) {
            return new Saved(id, row.getVersion());
        }
        return writes.execute(status -> {
            if (input.enabled()) {
                organizations.requireEffective(row.getOrganizationId());
            }
            int changed = warehouseMapper.setEnabled(access.actor(), row.getId(), input.version(), input.enabled());
            var saved = updated(changed, id, input.version());
            BusinessEvents.afterCommit("warehouse", input.enabled() ? "enable" : "disable", id);
            return saved;
        });
    }

    /** 实际更新只沿用从获准范围内读出的标识，越权、缺失与不可维护统一拒绝。 */
    private ReferenceWarehouseEntity maintainable(Access scope, long id) {
        if (!scope.writable(positive(id))) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var row = warehouseMapper.findForMaintenance(id);
        if (row == null) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return row;
    }

    /** 避免用过期页面继续处理归属，实际更新另有版本条件。 */
    private void requireVersion(ReferenceWarehouseEntity row, long version) {
        if (row.getVersion() != version) {
            throw new PolicyConflict("仓库资料已变化，请刷新后重新操作。");
        }
    }

    /** 条件更新未命中时，不回退到不带授权范围或版本的更新。 */
    private Saved updated(int changed, long id, long version) {
        if (changed != 1) {
            throw new PolicyConflict("仓库资料已变化，请刷新后重新操作。");
        }
        return new Saved(id, version + 1);
    }
}
