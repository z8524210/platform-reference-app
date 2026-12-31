package com.platform.reference.warehouse;

import java.util.List;
import java.util.Map;
import java.util.Set;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.enums.OrganizationAction;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.ManagementAuthorization.CatalogAccess;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.iam.authorization.WarehouseScopeStore.Access;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper.Node;
import org.apache.ibatis.reflection.SystemMetaObject;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.organization.api.dto.OrganizationScope.GLOBAL;
import static com.platform.capability.organization.api.enums.OrganizationAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_STATUS;
import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_UPDATE;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 验证最小化的仓库组织读取：限定同步动作、真实操作者与节点，任何中止都必须释放授权。 */
class WarehouseOrganizationsTest {
    private final OrganizationQueryService queries = mock(OrganizationQueryService.class);
    private final ReferenceWarehouseMapper mapper = mock(ReferenceWarehouseMapper.class);

    /** 模拟断开的祖先链，不能将表面启用节点当成合法归属。 */
    @Test
    void rejectsDisabledAncestorsAndOmitsUnrelatedDetails() {
        var organizations = bindings();
        var root = node(1, null, false);
        var child = node(2, 1L, true);
        var other = node(3, null, true);
        when(mapper.lockOrganization(2L)).thenReturn(new Node(1L, true));
        when(mapper.ancestors(1L, 63)).thenReturn(List.of(new Node(null, false)));
        when(queries.tree(GLOBAL, null)).thenReturn(List.of(root, other, child));
        assertThatThrownBy(() -> organizations.requireEffective(2)).isInstanceOf(PolicyConflict.class);
        assertThat(organizations.choices(51)).containsExactly(new WarehouseDtos.Choice("3", "org3", "组织3", null));
        verify(mapper).lockOrganization(2L);
        verify(mapper).ancestors(1L, 63);
        verify(queries).tree(GLOBAL, null);
        verifyNoMoreInteractions(queries, mapper);
    }

    /** 失效或断开的祖先链不构成有效归属，根节点和刚好达到最大深度的链仍可使用。 */
    @Test
    void distinguishesRootMissingAncestorAndUnterminatedChain() {
        var organizations = bindings();
        when(mapper.lockOrganization(1)).thenReturn(new Node(null, true));
        organizations.requireEffective(1);
        verify(mapper, never()).ancestors(anyLong(), anyInt());
        when(mapper.lockOrganization(2)).thenReturn(new Node(3L, true));
        when(mapper.ancestors(3, 63)).thenReturn(List.of(new Node(4L, true)));
        assertThatExceptionOfType(CoreException.class).isThrownBy(() -> organizations.requireEffective(2))
                .satisfies(error -> assertThat(error.errorCode()).isEqualTo(OrganizationErrorCode.NOT_FOUND));
        var parents = new java.util.ArrayList<>(java.util.Collections.nCopies(63, new Node(4L, true)));
        when(mapper.ancestors(3, 63)).thenReturn(parents);
        assertThatExceptionOfType(CoreException.class).isThrownBy(() -> organizations.requireEffective(2))
                .satisfies(error -> assertThat(error.errorCode()).isEqualTo(OrganizationErrorCode.TREE_CONFLICT));
        parents.set(62, new Node(null, true));
        organizations.requireEffective(2);
    }

    /** 在默认忽略空值时仍须保留根的 null。按平台原顺序披露有效父链，大标识不经浮点数。 */
    @Test
    void exposesOnlySameBatchParentLinksInOriginalOrder() throws Exception {
        long root = 9_007_199_254_740_993L;
        when(queries.tree(GLOBAL, null)).thenReturn(List.of(
                node(root, null, true), node(1, null, true), node(4, root, true),
                node(2, root, false), node(3, 1L, true), node(5, 2L, true), node(6, 4L, true)));
        var choices = bindings().choices(51);
        var mapper = new ObjectMapper().setSerializationInclusion(JsonInclude.Include.NON_NULL);
        var actual = mapper.valueToTree(choices);
        assertThat(actual).isEqualTo(mapper.readTree("""
                [
                  {"id":"9007199254740993","code":"org9007199254740993","name":"组织9007199254740993","parentId":null},
                  {"id":"1","code":"org1","name":"组织1","parentId":null},
                  {"id":"4","code":"org4","name":"组织4","parentId":"9007199254740993"},
                  {"id":"3","code":"org3","name":"组织3","parentId":"1"},
                  {"id":"6","code":"org6","name":"组织6","parentId":"4"}
                ]
                """));
        verify(queries).tree(GLOBAL, null);
        verifyNoMoreInteractions(queries);
    }

    /** 本次读取不允许跨主体、换动作或更换目标，依赖失败不能把内部许可遗留给下一个请求。 */
    @Test
    void confinesInternalReadEvenWhenDirectoryFails() {
        var organizations = bindings();
        var approved = request(51, TREE, null);
        assertThat(organizations.matches(approved)).isFalse();
        when(queries.tree(GLOBAL, null)).thenAnswer(call -> {
            assertThat(organizations.matches(approved)).isTrue();
            assertThat(organizations.matches(request(51, TREE, 3L))).isFalse();
            assertThat(organizations.matches(request(52, TREE, null))).isFalse();
            assertThat(organizations.matches(request(51, READ_UNIT, 2L))).isFalse();
            assertThatThrownBy(() -> organizations.choices(51)).isInstanceOf(IllegalStateException.class);
            throw new IllegalStateException("组织查询不可用");
        });
        assertThatThrownBy(() -> organizations.choices(51)).isInstanceOf(IllegalStateException.class);
        assertThat(organizations.matches(approved)).isFalse();
    }

    /** 展示投影只能使用本行的组织名称，保留大标识。范围和动作缺一不可。 */
    @Test
    void projectsOnlyTheWarehousesOwnNameAndAllowedActions() {
        var row = ReferenceWarehouseEntity.create("A", "东仓", 9_007_199_254_740_993L, null, null);
        var projection = SystemMetaObject.forObject(row);
        projection.setValue("id", 11L);
        projection.setValue("organizationName", "已停用的原组织");
        var read = new Access(true, false, Set.of(), Set.of(12L));
        var readOnly = WarehouseDtos.View.from(row, new CatalogAccess(51, read, Set.of(WAREHOUSE_UPDATE, WAREHOUSE_STATUS)));
        assertThat(readOnly.organizationId()).isEqualTo("9007199254740993");
        assertThat(readOnly.organizationName()).isEqualTo("已停用的原组织");
        assertThat(readOnly.canEdit()).isFalse();
        assertThat(readOnly.canToggle()).isFalse();
        var write = new Access(false, false, Set.of(11L), Set.of(11L));
        var edit = WarehouseDtos.View.from(row, new CatalogAccess(51, write, Set.of(WAREHOUSE_UPDATE)));
        assertThat(edit.canEdit()).isTrue();
        assertThat(edit.canToggle()).isFalse();
        var toggle = WarehouseDtos.View.from(row, new CatalogAccess(51, write, Set.of(WAREHOUSE_STATUS)));
        assertThat(toggle.canEdit()).isFalse();
        assertThat(toggle.canToggle()).isTrue();
        verifyNoInteractions(queries);
    }

    /** 无匹配组织与损坏名称分别拒绝，不把半页数据或未核实的名称交给浏览器。 */
    @Test
    void rejectsMissingOrMalformedNameInsteadOfDroppingTheWarehouse() {
        var row = ReferenceWarehouseEntity.create("B", "西仓", 2L, null, null);
        var access = new CatalogAccess(51, new Access(true, true, Set.of(), Set.of()), Set.of(WAREHOUSE_UPDATE, WAREHOUSE_STATUS));
        assertThatExceptionOfType(CoreException.class).isThrownBy(() -> WarehouseDtos.View.from(row, access))
                .satisfies(e -> assertThat(e.errorCode()).isEqualTo(OrganizationErrorCode.NOT_FOUND));
        for (String name : List.of("", " ", " 部门", "部门 ", "名".repeat(121))) {
            SystemMetaObject.forObject(row).setValue("organizationName", name);
            assertThatExceptionOfType(CoreException.class).isThrownBy(() -> WarehouseDtos.View.from(row, access))
                    .satisfies(e -> assertThat(e.errorCode()).isEqualTo(OrganizationErrorCode.STORAGE_FAILURE));
        }
        verifyNoInteractions(queries);
    }

    /** 同一线程上后续业务不继承前一次合法读取，也不能借树权限扩大范围。 */
    @Test
    void releasesAuthorizedScopeBetweenOperations() {
        var organizations = bindings();
        when(queries.tree(GLOBAL, null)).thenAnswer(call -> {
            assertThat(organizations.matches(request(51, TREE, null))).isTrue();
            assertThat(organizations.matches(request(52, TREE, null))).isFalse();
            assertThat(organizations.matches(request(51, ANCESTORS, 2L))).isFalse();
            return List.of();
        }).thenReturn(List.of());
        organizations.choices(51);
        assertThat(organizations.matches(request(51, TREE, null))).isFalse();
        assertThat(organizations.choices(52)).isEmpty();
        assertThat(organizations.matches(request(52, TREE, null))).isFalse();
    }

    /** 通过和生产相同的延迟公开服务解析方式调用。 */
    private WarehouseOrganizations bindings() {
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("queries", queries);
        return new WarehouseOrganizations(beans.getBeanProvider(OrganizationQueryService.class), mapper);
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
