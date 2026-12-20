package com.platform.reference.warehouse;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.LongStream;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.organization.api.dto.OrganizationAuthorizationRequest;
import com.platform.capability.organization.api.dto.OrganizationUnit;
import com.platform.capability.organization.api.enums.OrganizationAction;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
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
        assertThat(organizations.choices(51)).containsExactly(new WarehouseDtos.Choice("3", "org3", "组织3", null));
        assertThat(organizations.name(51, 2)).isEqualTo("组织2");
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

    /** 空页不解析服务。业务行先按组织去重，不同键超出上限才切分；大量重复仓库不能扩大批次。 */
    @Test
    void authorizesOnlyDistinctKeysOfEachVisibleBatch() {
        var organizations = bindings();
        assertThat(organizations.names(51, List.of())).isEmpty();
        verifyNoInteractions(queries);
        var first = LongStream.rangeClosed(1, 100).boxed().toList();
        long large = 9_007_199_254_740_993L;
        var last = List.of(large);
        var page = new ArrayList<ReferenceWarehouseEntity>();
        page.add(warehouse(large));
        page.add(warehouse(1));
        for (long id = 100; id > 0; id--) {
            page.add(warehouse(id));
        }
        when(queries.unitNamesByIds(eq(GLOBAL), anyList())).thenAnswer(call -> {
            List<Long> ids = call.getArgument(1);
            assertThatThrownBy(() -> ids.add(101L)).isInstanceOf(UnsupportedOperationException.class);
            assertThat(organizations.readingNames()).isTrue();
            assertThat(organizations.matches(request(51, READ_UNIT, 1L))).isFalse();
            assertThat(organizations.approveNames(51, ids, false, true)).isTrue();
            var results = new LinkedHashMap<Long, String>();
            ids.forEach(id -> results.put(id, "部门" + id));
            assertThat(organizations.approveNames(51, ids, true, true)).isTrue();
            return results;
        });
        var names = organizations.names(51, page);
        assertThat(names).hasSize(101);
        page.forEach(row -> assertThat(names).containsEntry(row.getOrganizationId(), "部门" + row.getOrganizationId()));
        var sequence = inOrder(queries);
        sequence.verify(queries).unitNamesByIds(GLOBAL, first);
        sequence.verify(queries).unitNamesByIds(GLOBAL, last);
        verifyNoMoreInteractions(queries);
        assertThat(organizations.readingNames()).isFalse();
        assertThat(organizations.approveNames(51, last, false, true)).isFalse();
    }

    /** 替换服务不检查、只预检、换人、换键、跳步、重复授权和忽略失败均不能以完整数据冒充授权成功。 */
    @Test
    void refusesMissingOrMismatchedChecksEvenWhenResultsLookComplete() {
        var organizations = bindings();
        var keys = List.of(2L);
        var page = List.of(warehouse(2));
        var complete = Map.of(2L, "部门2");
        when(queries.unitNamesByIds(GLOBAL, keys))
                .thenThrow(new UnsupportedOperationException())
                .thenReturn(complete)
                .thenAnswer(call -> {
                    assertThat(organizations.approveNames(51, keys, false, true)).isTrue();
                    return complete;
                })
                .thenAnswer(call -> {
                    assertThat(organizations.approveNames(51, keys, true, true)).isFalse();
                    return complete;
                })
                .thenAnswer(call -> {
                    assertThat(organizations.approveNames(52, keys, false, true)).isFalse();
                    assertThat(organizations.approveNames(51, keys, false, true)).isFalse();
                    return complete;
                })
                .thenAnswer(call -> {
                    assertThat(organizations.approveNames(51, keys, false, true)).isTrue();
                    assertThat(organizations.approveNames(51, List.of(3L), true, true)).isFalse();
                    return complete;
                })
                .thenAnswer(call -> {
                    assertThat(organizations.approveNames(51, keys, false, false)).isFalse();
                    return complete;
                })
                .thenAnswer(call -> {
                    assertThat(organizations.approveNames(51, keys, false, true)).isTrue();
                    assertThat(organizations.approveNames(51, keys, true, true)).isTrue();
                    assertThat(organizations.approveNames(51, keys, true, true)).isFalse();
                    return complete;
                });
        for (int i = 0; i < 8; i++) {
            assertThatThrownBy(() -> organizations.names(51, page)).isInstanceOfSatisfying(CoreException.class,
                    e -> assertThat(e.errorCode()).isEqualTo(OrganizationErrorCode.AUTHORITY_FAILURE));
            assertThat(organizations.readingNames()).isFalse();
        }
        verify(queries, times(8)).unitNamesByIds(GLOBAL, keys);
        verifyNoMoreInteractions(queries);
    }

    /** 实际键必须与授权范围相同。服务缺行、错序、越界或名称不可用时不能返回残缺仓库列表。 */
    @Test
    void validatesWholeResponseAndAlwaysClearsScope() {
        var organizations = bindings();
        var keys = List.of(1L, 2L);
        var page = List.of(warehouse(2), warehouse(1));
        var reversed = new LinkedHashMap<Long, String>();
        reversed.put(2L, "部门2");
        reversed.put(1L, "部门1");
        var blank = new LinkedHashMap<Long, String>();
        blank.put(1L, "部门1");
        blank.put(2L, " ");
        var wrong = List.of(Map.of(1L, "部门1"), Map.of(1L, "部门1", 3L, "部门3"), reversed, blank);
        var iterator = wrong.iterator();
        when(queries.unitNamesByIds(GLOBAL, keys)).thenAnswer(call -> {
            assertThat(organizations.approveNames(51, keys, false, true)).isTrue();
            assertThatThrownBy(() -> organizations.name(51, 1)).isInstanceOf(IllegalStateException.class);
            assertThat(organizations.approveNames(51, keys, true, true)).isTrue();
            return iterator.next();
        });
        for (var ignored : wrong) {
            assertThatThrownBy(() -> organizations.names(51, page)).isInstanceOfSatisfying(CoreException.class,
                    e -> assertThat(e.errorCode()).isEqualTo(OrganizationErrorCode.STORAGE_FAILURE));
            assertThat(organizations.readingNames()).isFalse();
        }
        verify(queries, times(wrong.size())).unitNamesByIds(GLOBAL, keys);
        verifyNoMoreInteractions(queries);
    }

    /** 仅模拟仓库范围查询已产出的可见行。 */
    private ReferenceWarehouseEntity warehouse(long id) {
        return ReferenceWarehouseEntity.create("仓" + id, "测试仓", id, null, null);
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
