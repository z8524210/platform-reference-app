package com.platform.reference.warehouse;

import java.util.HashMap;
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
import com.platform.reference.iam.authorization.WarehouseScopeStore;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.dao.DataRetrievalFailureException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.administration.CatalogInput.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static com.platform.reference.warehouse.WarehouseDtos.*;

/**
 * 按当前可信主体取动作与仓库范围的交集。同步 Web 写请求从在线认证前到事务提交后独占，
 * 保证本实例内组织、动作与授权配置不会在核验和仓库落库之间变更。
 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class WarehouseService {
    private final ManagementAuthorization authorization;
    private final ReferenceWarehouseMapper warehouseMapper;
    private final WarehouseScopeStore scopes;
    private final WarehouseOrganizations organizations;
    private final MybatisPages pages;
    private final TransactionTemplate pageSnapshot;

    /** 仓库分页使用短快照，释放连接后再逐个解析不同的组织名称，避免与组织独立事务层层嵌套。 */
    WarehouseService(ManagementAuthorization authorization, ReferenceWarehouseMapper warehouseMapper,
                     WarehouseOrganizations organizations, WarehouseScopeStore scopes, MybatisPages pages,
                     PlatformTransactionManager manager) {
        this.authorization = authorization;
        this.warehouseMapper = warehouseMapper;
        this.organizations = organizations;
        this.scopes = scopes;
        this.pages = pages;
        pageSnapshot = new TransactionTemplate(manager);
        pageSnapshot.setReadOnly(true);
        pageSnapshot.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
    }

    /** 数据库按同一授权谓词完成总数与分页，名称只对当前页实际引用的组织解析一次。 */
    PageResult<View> list(PageRequest request, String keyword, Boolean enabled) {
        long actor = authorization.requireAction(WAREHOUSE_READ);
        String term = CatalogInput.keyword(keyword);
        var page = pages.<ReferenceWarehouseEntity>query(request);
        page.setOptimizeCountSql(false);
        var result = Objects.requireNonNull(pageSnapshot.execute(transaction ->
                pages.result(warehouseMapper.search(page, actor, scopes.checkedVersion(actor, false), term, enabled))));
        boolean edit = authorization.has(WAREHOUSE_UPDATE);
        boolean toggle = authorization.has(WAREHOUSE_STATUS);
        var names = new HashMap<Long, String>();
        var items = result.items().stream().map(row -> View.from(row,
                names.computeIfAbsent(row.getOrganizationId(), id -> organizations.name(actor, id)), edit, toggle)).toList();
        return new PageResult<>(result.request(), result.totalItems(), items);
    }

    /** 不可见与不存在统一拒绝，拒绝前不解析任何组织资料。 */
    View detail(long id) {
        long actor = authorization.requireAction(WAREHOUSE_READ);
        var row = accessible(actor, id, scopes.checkedVersion(actor, false), false);
        return View.from(row, organizations.name(actor, row.getOrganizationId()),
                authorization.has(WAREHOUSE_UPDATE), authorization.has(WAREHOUSE_STATUS));
    }

    /** 新建需全仓资格；编辑只能为当前可修改的具体仓库读取有效选项。 */
    List<Choice> choices(Long warehouseId) {
        long actor;
        if (warehouseId == null) {
            actor = authorization.requireAction(WAREHOUSE_CREATE);
            authorization.requireAction(WAREHOUSE_READ);
            if (!scopes.hasAll(actor, false)) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
        } else {
            actor = authorization.requireAction(WAREHOUSE_UPDATE);
            accessible(actor, warehouseId, scopes.checkedVersion(actor, false), true);
        }
        return organizations.choices(actor);
    }

    /** 创建之前锁定显式 ALL 行到提交，避免把已指定目前所有仓库当作全仓资格。 */
    @Transactional
    Saved create(Create input) {
        long actor = authorization.requireAction(WAREHOUSE_CREATE);
        authorization.requireAction(WAREHOUSE_READ);
        if (!scopes.hasAll(actor, true)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var row = ReferenceWarehouseEntity.create(code(input.code()), text(input.name(), 120, "名称"), id(input.organizationId()),
                optional(input.address(), 255, "地址"), optional(input.description(), 500, "说明"));
        organizations.requireEffective(actor, row.getOrganizationId());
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

    /** 停用仓库可保留原有失效归属并修订资料，改变归属或维护启用仓库时必须核对整条组织链。 */
    @Transactional
    Saved edit(long id, Edit input) {
        long actor = authorization.requireAction(WAREHOUSE_UPDATE);
        long scopeVersion = scopes.checkedVersion(actor, true);
        var row = accessible(actor, id, scopeVersion, true);
        long version = positive(input.version());
        requireVersion(row, version);
        long organizationId = CatalogInput.id(input.organizationId());
        if (row.isEnabled() || row.getOrganizationId() != organizationId) {
            organizations.requireEffective(actor, organizationId);
        }
        int changed = warehouseMapper.edit(actor, scopeVersion, id, version, text(input.name(), 120, "名称"), organizationId,
                optional(input.address(), 255, "地址"), optional(input.description(), 500, "说明"));
        var saved = updated(changed, id, version);
        BusinessEvents.afterCommit("warehouse", "edit", id);
        return saved;
    }

    /** 重新启用须重验组织有效性，停用不删除授权关系。 */
    @Transactional
    Saved status(long id, Status input) {
        long actor = authorization.requireAction(WAREHOUSE_STATUS);
        long scopeVersion = scopes.checkedVersion(actor, true);
        var row = accessible(actor, id, scopeVersion, true);
        requireVersion(row, input.version());
        if (row.isEnabled() == input.enabled()) {
            return new Saved(id, row.getVersion());
        }
        if (input.enabled()) {
            organizations.requireEffective(actor, row.getOrganizationId());
        }
        int changed = warehouseMapper.setEnabled(actor, scopeVersion, id, input.version(), input.enabled());
        var saved = updated(changed, id, input.version());
        BusinessEvents.afterCommit("warehouse", input.enabled() ? "enable" : "disable", id);
        return saved;
    }

    /** 只接收本次动作鉴权所得的真实主体，不区分越权目标和缺失目标。 */
    private ReferenceWarehouseEntity accessible(long actor, long id, long scopeVersion, boolean writing) {
        var row = warehouseMapper.findAccessible(actor, scopeVersion, positive(id));
        if (row == null || writing && !row.isMaintainable()) {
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
            throw new PolicyConflict("仓库资料或可用范围已变化，请刷新后重新操作。");
        }
        return new Saved(id, version + 1);
    }
}
