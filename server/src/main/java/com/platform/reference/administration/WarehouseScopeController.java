package com.platform.reference.administration;

import java.util.List;

import com.platform.reference.administration.AdministrationDtos.StrictInput;
import com.platform.reference.iam.authorization.WarehouseScopeService;
import com.platform.reference.iam.authorization.WarehouseScopeService.Mode;
import com.platform.reference.iam.authorization.WarehouseScopeService.Preview;
import com.platform.reference.iam.authorization.WarehouseScopeService.View;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

/** 用户管理页的仓库范围配置。路径只指定被授权人，操作者必须来自当前可信上下文。 */
@RestController
@RequestMapping("/api/admin/users/{id}/warehouse-scope")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class WarehouseScopeController {
    private final WarehouseScopeService scopes;

    /** 所有分支由同一个服务核对当前委派资格。 */
    WarehouseScopeController(WarehouseScopeService scopes) {
        this.scopes = scopes;
    }

    /** 预览只接受目标模式、明确的仓库集合及页面原版本。 */
    record Proposal(Mode mode, List<String> warehouseIds, Long version) implements StrictInput {}

    /** 保存携带本次预览摘要。普通确认传 false，须勾选时传 true。 */
    record Save(Mode mode, List<String> warehouseIds, Long version, String fingerprint, Boolean confirmed)
            implements StrictInput {}

    /** 返回目标范围及明确指定的仓库，ALL 不枚举仓库。 */
    @GetMapping
    View current(@PathVariable long id) {
        return scopes.get(id);
    }

    /** 预览本身无副作用，使用请求体传递有界集合。 */
    @PostMapping("/impact")
    Preview impact(@PathVariable long id, @RequestBody Proposal input) {
        return scopes.preview(id, input.mode(), input.warehouseIds(), input.version());
    }

    /** 仅已提交的真实变化返回 true，重复保存返回 false。 */
    @PutMapping
    boolean save(@PathVariable long id, @RequestBody Save input) {
        return scopes.save(id, input.mode(), input.warehouseIds(), input.version(), input.fingerprint(), input.confirmed());
    }
}
