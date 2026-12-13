package com.platform.reference.warehouse;

import java.util.List;
import java.util.Map;

import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.enums.OrganizationAction;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.reference.iam.authorization.PolicyConflict;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.capability.organization.api.enums.OrganizationAction.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 验证最小化的仓库组织读取：限定同步动作、真实操作者与节点，任何中止都必须释放授权。 */
class WarehouseOrganizationsTest {
    private final OrganizationQueryService queries = mock(OrganizationQueryService.class);

    /** 模拟断开的祖先链，不能将表面启用节点当成合法归属。 */
    @Test
    void rejectsDisabledAncestorsAndOmitsUnrelatedDetails() {
        var organizations = bindings();
        var root = node(1, null, false);
        var child = node(2, 1L, true);
        var other = node(3, null, true);
        when(queries.unit(GLOBAL, 2L)).thenReturn(child);
        when(queries.ancestors(GLOBAL, 2L)).thenReturn(List.of(root));
        when(queries.tree(GLOBAL, null)).thenReturn(List.of(root, other, child));
        assertThatThrownBy(() -> organizations.requireEffective(51, 2)).isInstanceOf(PolicyConflict.class);
        assertThat(organizations.choices(51)).containsExactly(new WarehouseDtos.Choice("3", "org3", "组织3"));
        assertThat(organizations.name(51, 2)).isEqualTo("组织2");
    }

    /** 本次读取不允许跨主体、换动作或更换目标，依赖失败不能把内部许可遗留给下一个请求。 */
    @Test
    void confinesInternalReadEvenWhenDirectoryFails() {
        var organizations = bindings();
        var approved = request(51, READ_UNIT, 2L);
        assertThat(organizations.matches(approved)).isFalse();
        when(queries.unit(GLOBAL, 2L)).thenAnswer(call -> {
            assertThat(organizations.matches(approved)).isTrue();
            assertThat(organizations.matches(request(51, READ_UNIT, 3L))).isFalse();
            assertThat(organizations.matches(request(52, READ_UNIT, 2L))).isFalse();
            assertThat(organizations.matches(request(51, TREE, null))).isFalse();
            throw new IllegalStateException("组织查询不可用");
        });
        assertThatThrownBy(() -> organizations.name(51, 2)).isInstanceOf(IllegalStateException.class);
        assertThat(organizations.matches(approved)).isFalse();
    }

    /** 通过和生产相同的延迟公开服务解析方式调用。 */
    private WarehouseOrganizations bindings() {
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("queries", queries);
        return new WarehouseOrganizations(beans.getBeanProvider(OrganizationQueryService.class));
    }

    /** 以测试节点构造有效、停用及父链失效三种情形。 */
    private OrganizationUnit node(long id, Long parent, boolean enabled) {
        return new OrganizationUnit(id, GLOBAL, parent, "org" + id, "组织" + id, "内部描述", 1, enabled, 1);
    }

    /** 只更换测试关注的主体、动作和节点。 */
    private OrganizationAuthorizationRequest request(long actor, OrganizationAction action, Long id) {
        return new OrganizationAuthorizationRequest(actor, GLOBAL, action, id, null, null, null,
                null, null, List.of(), List.of(), Map.of(), false);
    }
}
