package com.platform.reference.warehouse;

import java.util.List;

import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import com.platform.reference.administration.CatalogInput.Saved;
import com.platform.reference.administration.CatalogInput.Status;
import com.platform.reference.iam.auth.CatalogRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

import static com.platform.reference.warehouse.WarehouseDtos.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 仓库资料管理，只接受业务目标和资料，不从客户端获取主体或可见范围。 */
@RestController
@RequestMapping("/api/admin/warehouses")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class WarehouseController {
    private final WarehouseService warehouseService;

    /** 由应用服务按每个动作核对主体和仓库范围。 */
    WarehouseController(WarehouseService warehouseService) {
        this.warehouseService = warehouseService;
    }

    /** 返回当前范围内按编码、名称或状态筛选的结果。 */
    @GetMapping(name = WAREHOUSE_READ)
    PageResult<View> list(PageRequest page, @RequestParam(required = false) String keyword,
                          @RequestParam(required = false) Boolean enabled) {
        return warehouseService.list(page, keyword, enabled);
    }

    /** 读取单仓资料及其组织名称。 */
    @GetMapping(name = WAREHOUSE_READ, path = "/{id}")
    View detail(@PathVariable long id) {
        return warehouseService.detail(id);
    }

    /** 创建时不传仓库，编辑时指定本次目标。 */
    @GetMapping(name = CatalogRequest.WAREHOUSE_CHOICES, path = "/organizations")
    List<Choice> choices(@RequestParam(required = false) Long warehouseId) {
        return warehouseService.choices(warehouseId);
    }

    /** 新建启用仓库。 */
    @PostMapping(name = WAREHOUSE_CREATE)
    Saved create(@RequestBody Create input) {
        return warehouseService.create(input);
    }

    /** 按版本保存资料及组织归属。 */
    @PutMapping(name = WAREHOUSE_UPDATE, path = "/{id}")
    Saved edit(@PathVariable long id, @RequestBody Edit input) {
        return warehouseService.edit(id, input);
    }

    /** 按版本切换启用状态。 */
    @PutMapping(name = WAREHOUSE_STATUS, path = "/{id}/status")
    Saved status(@PathVariable long id, @RequestBody Status input) {
        return warehouseService.status(id, input);
    }
}
