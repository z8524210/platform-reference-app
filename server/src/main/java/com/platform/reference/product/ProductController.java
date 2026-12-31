package com.platform.reference.product;

import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.administration.CatalogInput.Saved;
import com.platform.reference.administration.CatalogInput.Status;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

import static com.platform.reference.product.ProductDtos.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 商品资料管理入口，ID 由数据库生成，首版不开放删除和计量单位变更。 */
@RestController
@RequestMapping("/api/admin/products")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class ProductController {
    private final ProductService productService;

    /** 读写动作均由商品服务校验。 */
    ProductController(ProductService productService) {
        this.productService = productService;
    }

    /** 按编码或名称和可选状态分页。 */
    @GetMapping(name = PRODUCT_READ)
    PageResult<View> list(PageRequest page, @RequestParam(required = false) String keyword,
                          @RequestParam(required = false) Boolean enabled) {
        return productService.list(page, keyword, enabled);
    }

    /** 读取商品当前资料及版本。 */
    @GetMapping(name = PRODUCT_READ, path = "/{id}")
    View detail(@PathVariable long id) {
        return productService.detail(id);
    }

    /** 新商品默认启用。 */
    @PostMapping(name = PRODUCT_CREATE)
    Saved create(@RequestBody Create input) {
        return productService.create(input);
    }

    /** 保存名称和说明。 */
    @PutMapping(name = PRODUCT_UPDATE, path = "/{id}")
    Saved edit(@PathVariable long id, @RequestBody Edit input) {
        return productService.edit(id, input);
    }

    /** 按原版本启停商品。 */
    @PutMapping(name = PRODUCT_STATUS, path = "/{id}/status")
    Saved status(@PathVariable long id, @RequestBody Status input) {
        return productService.status(id, input);
    }
}
