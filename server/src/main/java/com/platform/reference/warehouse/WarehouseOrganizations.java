package com.platform.reference.warehouse;

import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Supplier;

import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.enums.OrganizationAction;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.warehouse.WarehouseDtos.Choice;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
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
    /** 组织名称公开批限，按当页不同组织分段，空页不调用平台。 */
    private static final int NAME_BATCH = 100;
    private final ThreadLocal<ReadScope> current = new ThreadLocal<>();
    private final ObjectProvider<OrganizationQueryService> queries;

    /** 查询服务创建时要注入组织授权 SPI，实际查询留到已核准业务操作中解析。 */
    WarehouseOrganizations(ObjectProvider<OrganizationQueryService> queries) {
        this.queries = queries;
    }

    /** 本线程内仅可存在一项明确的组织读取用途。 */
    private sealed interface ReadScope permits Read, PageNames {}

    /** 对同一操作者，仅放行当前公开服务所需的特定动作和起始节点。 */
    private record Read(long actor, OrganizationAction action, Long unitId) implements ReadScope {}

    /** 本页单批名称只允许对完整键集先预检一次、再终检一次，任何错配使本批失效。 */
    private static final class PageNames implements ReadScope {
        private final long actor;
        private final List<Long> ids;
        private boolean checked;
        private boolean confirmed;
        private boolean failed;

        /** 绑定已通过仓库范围查询的操作者和本批不可变升序键。 */
        private PageNames(long actor, List<Long> ids) {
            this.actor = actor;
            this.ids = ids;
        }

        /** 终检成功后再发起授权同样拒绝，避免替换实现重复使用本次许可。 */
        private boolean approve(long subject, List<Long> requested, boolean resolved, boolean trusted) {
            if (failed || !trusted || actor != subject || !ids.equals(requested) || confirmed || checked != resolved) {
                failed = true;
                return false;
            }
            checked = true;
            confirmed = resolved;
            return true;
        }
    }

    /** 供组织 SPI 在预检和结果复核时调用，真实身份和全局作用域由 SPI 另行校验。 */
    public boolean matches(OrganizationAuthorizationRequest request) {
        return new Read(request.operatorId(), request.action(), request.unitId()).equals(current.get());
    }

    /** 批读期间旧单项、整树或写策略均不能借用当前读取许可。 */
    public boolean readingNames() {
        return current.get() instanceof PageNames;
    }

    /** 仅由客户组织策略在核对实际身份和作用域后调用。 */
    public boolean approveNames(long actor, List<Long> ids, boolean resolved, boolean trusted) {
        return current.get() instanceof PageNames batch && batch.approve(actor, ids, resolved, trusted);
    }

    /** 从本页可见行生成精确键集，每批独立核准，全部完整才交给仓库列表按原序组装。 */
    Map<Long, String> names(long actor, List<ReferenceWarehouseEntity> rows) {
        var ids = rows.stream().map(ReferenceWarehouseEntity::getOrganizationId).distinct().sorted().toList();
        var names = new HashMap<Long, String>();
        for (int from = 0; from < ids.size(); from += NAME_BATCH) {
            var batch = new PageNames(actor, ids.subList(from, Math.min(from + NAME_BATCH, ids.size())));
            names.putAll(read(batch, () -> checkedNames(batch)));
        }
        return names;
    }

    /** 不支持或跳过任一阶段的替换服务不能静默回落到逐项读取。错键、漏键和无效名称均中止整页。 */
    private Map<Long, String> checkedNames(PageNames batch) {
        Map<Long, String> received;
        try {
            received = queries.getObject().unitNamesByIds(GLOBAL, batch.ids);
        } catch (UnsupportedOperationException unsupported) {
            throw new CoreException(OrganizationErrorCode.AUTHORITY_FAILURE, unsupported);
        }
        if (received == null || batch.failed || !batch.confirmed) {
            throw new CoreException(OrganizationErrorCode.AUTHORITY_FAILURE);
        }
        var names = new LinkedHashMap<>(received);
        if (!new java.util.ArrayList<>(names.keySet()).equals(batch.ids)
                || names.values().stream().anyMatch(name -> name == null || name.isBlank()
                || !name.equals(name.strip()) || name.codePointCount(0, name.length()) > 120)) {
            throw new CoreException(OrganizationErrorCode.STORAGE_FAILURE);
        }
        return names;
    }

    /** 仅对仓库查询实际返回的组织标识取名称，停用组织仍允许展示。 */
    String name(long actor, long unitId) {
        return unit(actor, unitId).name();
    }

    /** 新建、改归属和启用时同时检查节点及祖先链，任职和组织关系不产生任何仓库范围。 */
    void requireEffective(long actor, long unitId) {
        if (!unit(actor, unitId).enabled() || read(new Read(actor, ANCESTORS, unitId),
                () -> queries.getObject().ancestors(GLOBAL, unitId)).stream().anyMatch(node -> !node.enabled())) {
            throw new PolicyConflict("所属组织或上级组织已停用，请选择有效组织。");
        }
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
    private <T> T read(ReadScope request, Supplier<T> query) {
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
