package com.platform.reference.administration;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.core.context.OperatorContext;
import com.platform.reference.iam.authorization.WarehouseScopeStore;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 从已提交的本人权限和必要的系统资格生成菜单及按钮依据，仅返回版本管理的路由名。 */
@RestController
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class AccessContextController {
    private final OperatorContext operator;
    private final PermissionEligibilityService eligibility;
    private final WarehouseScopeStore warehouses;

    /** 可信主体来自 L1，权限来自 L2。 */
    AccessContextController(OperatorContext operator, PermissionEligibilityService eligibility,
                            WarehouseScopeStore warehouses) {
        this.operator = operator;
        this.eligibility = eligibility;
        this.warehouses = warehouses;
    }

    /** 每次访问刷新实际权限；不从客户端、JWT 或缓存恢复权限。 */
    @GetMapping("/api/auth/access-context")
    AccessContext current() {
        var granted = eligibility.effectivePermissions(GLOBAL, operator.requireUserId());
        // 即使存在历史异常绑定，也不向缺少系统资格的账户展示核心管理入口。
        if (granted.stream().anyMatch(CORE::contains) && eligibility.effectiveRoles(GLOBAL, operator.requireUserId())
                .stream().noneMatch(role -> role.enabled() && GLOBAL.equals(role.scope()) && SYSTEM_ADMIN.equals(role.code()))) {
            var visible = new HashSet<>(granted);
            visible.removeAll(CORE);
            granted = Set.copyOf(visible);
        }
        boolean all = (granted.contains(WAREHOUSE_CREATE) || granted.contains(WAREHOUSE_SCOPE_MANAGE))
                && warehouses.hasAll(operator.requireUserId(), false);
        if (granted.contains(WAREHOUSE_SCOPE_MANAGE)
                && (!all || !granted.contains(WAREHOUSE_READ) || !granted.contains(USER_READ))) {
            var visible = new HashSet<>(granted);
            visible.remove(WAREHOUSE_SCOPE_MANAGE);
            granted = Set.copyOf(visible);
        }
        return new AccessContext(granted, menus(granted),
                all && granted.contains(WAREHOUSE_READ) && granted.contains(WAREHOUSE_CREATE));
    }

    /** 保持稳定排序，无可见子节点时省略管理分组。 */
    static List<Menu> menus(Set<String> granted) {
        var menus = new ArrayList<Menu>();
        menus.add(new Menu("Overview", "工程概览", 10, List.of()));
        var children = new ArrayList<Menu>();
        if (granted.contains(USER_READ)) {
            children.add(new Menu("UserManagement", "用户管理", 10, List.of()));
        }
        if (granted.contains(ROLE_READ)) {
            children.add(new Menu("RoleManagement", "角色管理", 20, List.of()));
        }
        if (granted.contains(PERMISSION_READ)) {
            children.add(new Menu("PermissionDirectory", "权限目录", 30, List.of()));
        }
        if (granted.contains(ORGANIZATION_READ)) {
            children.add(new Menu("OrganizationManagement", "组织管理", 40, List.of()));
        }
        if (granted.contains(PRODUCT_READ)) {
            children.add(new Menu("ProductManagement", "商品管理", 50, List.of()));
        }
        if (granted.contains(WAREHOUSE_READ)) {
            children.add(new Menu("WarehouseManagement", "仓库管理", 60, List.of()));
        }
        if (!children.isEmpty()) {
            menus.add(new Menu("SystemManagement", "系统管理", 20, List.copyOf(children)));
        }
        menus.add(new Menu("PersonalCenter", "个人中心", 30, List.of()));
        return List.copyOf(menus);
    }

    /** 菜单路由必须与前端固定映射匹配，叶节点的 children 为空数组。 */
    record Menu(String route, String title, int order, List<Menu> children) {}

    /** 仓库创建按钮额外依赖查看动作和显式全仓查看范围，此快照不可替代写入前的复核。 */
    record AccessContext(Set<String> permissions, List<Menu> menus, boolean canCreateWarehouse) {}
}
