package com.platform.reference.organization;

import java.util.List;

import com.platform.reference.administration.CatalogInput.Saved;
import com.platform.reference.administration.CatalogInput.Status;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

import static com.platform.reference.organization.OrganizationService.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 单企业组织节点管理，不提供岗位、任职或按人查询组织的入口。 */
@RestController
@RequestMapping("/api/admin/organizations")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class OrganizationController {
    private final OrganizationService organizationService;

    /** 只接受应用服务给出的可见节点和已提交的变更结果。 */
    OrganizationController(OrganizationService organizationService) {
        this.organizationService = organizationService;
    }

    /** 读取根节点及全部下级。 */
    @GetMapping(name = ORGANIZATION_READ)
    List<Node> tree() {
        return organizationService.tree();
    }

    /** 新建根或下级。 */
    @PostMapping(name = ORGANIZATION_MANAGE)
    Saved create(@RequestBody Create input) {
        return organizationService.create(input);
    }

    /** 更新资料和同级排序。 */
    @PutMapping(name = ORGANIZATION_MANAGE, path = "/{id}")
    Saved edit(@PathVariable long id, @RequestBody Edit input) {
        return organizationService.edit(id, input);
    }

    /** 以整棵子树为单位移动。 */
    @PutMapping(name = ORGANIZATION_MANAGE, path = "/{id}/move")
    Saved move(@PathVariable long id, @RequestBody Move input) {
        return organizationService.move(id, input);
    }

    /** 按节点原版本启用或停用。 */
    @PutMapping(name = ORGANIZATION_MANAGE, path = "/{id}/status")
    Saved status(@PathVariable long id, @RequestBody Status input) {
        return organizationService.status(id, input);
    }
}
