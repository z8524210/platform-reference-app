package com.platform.reference.product;

import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.framework.mybatis.MybatisPages;
import com.platform.reference.administration.BusinessEvents;
import com.platform.reference.administration.CatalogInput;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.product.entity.ReferenceProductEntity;
import com.platform.reference.product.mapper.ReferenceProductMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.dao.DataRetrievalFailureException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import static com.platform.reference.administration.CatalogInput.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static com.platform.reference.product.ProductDtos.*;

/** 商品读写按有效动作分别授权，编码与基本单位没有修改入口，停用不影响资料维护。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class ProductService {
    private final ManagementAuthorization authorization;
    private final ReferenceProductMapper productMapper;
    private final MybatisPages pages;

    /** 统一使用本应用的动作授权和 L1 的分页上限。 */
    ProductService(ManagementAuthorization authorization, ReferenceProductMapper productMapper, MybatisPages pages) {
        this.authorization = authorization;
        this.productMapper = productMapper;
        this.pages = pages;
    }

    /** 分页和总数同一事务读取，未选状态时保留已停用商品。 */
    @Transactional(readOnly = true)
    PageResult<View> list(PageRequest request, String keyword, Boolean enabled) {
        authorization.requireAction(PRODUCT_READ);
        var page = pages.result(productMapper.search(pages.query(request), CatalogInput.keyword(keyword), enabled));
        return new PageResult<>(page.request(), page.totalItems(), page.items().stream().map(View::from).toList());
    }

    /** 单商品详情不授予任何维护动作。 */
    View detail(long id) {
        authorization.requireAction(PRODUCT_READ);
        return View.from(find(id));
    }

    /** 唯一性由数据库裁决，主键未正确回填时回滚新增。 */
    @Transactional
    Saved create(Create input) {
        authorization.requireAction(PRODUCT_CREATE);
        var row = ReferenceProductEntity.create(code(input.code()), text(input.name(), 120, "名称"),
                text(input.unit(), 32, "单位"), optional(input.description(), 500, "说明"));
        try {
            if (productMapper.insert(row) != 1 || row.getId() == null || row.getId() <= 0) {
                throw new DataRetrievalFailureException("未取得新增商品标识");
            }
        } catch (DuplicateKeyException duplicate) {
            throw new PolicyConflict("商品编码已使用，请检查已有商品或更换编码。");
        }
        BusinessEvents.afterCommit("product", "create", row.getId());
        return new Saved(row.getId(), row.getVersion());
    }

    /** 提交的版本直接参与更新条件，允许清空说明。 */
    @Transactional
    Saved edit(long id, Edit input) {
        long actor = authorization.requireAction(PRODUCT_UPDATE);
        long version = positive(input.version());
        int changed = productMapper.edit(positive(id), version, text(input.name(), 120, "名称"),
                optional(input.description(), 500, "说明"), actor);
        var saved = updated(changed, id, version);
        BusinessEvents.afterCommit("product", "edit", id);
        return saved;
    }

    /** 状态相同时保留原版本，但也必须先确认页面版本未过期。 */
    @Transactional
    Saved status(long id, Status input) {
        long actor = authorization.requireAction(PRODUCT_STATUS);
        var row = find(id);
        if (row.getVersion() == input.version() && row.isEnabled() == input.enabled()) {
            return new Saved(id, row.getVersion());
        }
        var saved = updated(productMapper.setEnabled(id, input.version(), input.enabled(), actor), id, input.version());
        BusinessEvents.afterCommit("product", input.enabled() ? "enable" : "disable", id);
        return saved;
    }

    /** 只供本次已授权的详情和状态判断使用。 */
    private ReferenceProductEntity find(long id) {
        var row = productMapper.selectById(positive(id));
        if (row == null) {
            throw new CoreException(CoreErrorCode.NOT_FOUND);
        }
        return row;
    }

    /** 旧版本不能覆盖另一请求已提交的资料或状态。 */
    private Saved updated(int changed, long id, long version) {
        if (changed != 1) {
            throw new PolicyConflict("商品已变化或不存在，请刷新后重试。");
        }
        return new Saved(id, version + 1);
    }
}
