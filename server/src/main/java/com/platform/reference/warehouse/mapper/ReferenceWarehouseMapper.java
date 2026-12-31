package com.platform.reference.warehouse.mapper;

import java.util.List;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.platform.reference.iam.authorization.WarehouseScopeStore.Access;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 查询仅接收服务核准的范围，插入须有全仓资格，更新使用已核准的真实目标和业务版本。 */
@Mapper
public interface ReferenceWarehouseMapper extends BaseMapper<ReferenceWarehouseEntity> {
    /** 由分页插件根据完整范围和筛选条件取得总数及当前页。 */
    IPage<ReferenceWarehouseEntity> search(IPage<ReferenceWarehouseEntity> page, @Param("scope") Access scope,
                                            @Param("keyword") String keyword, @Param("enabled") Boolean enabled);

    /** 展示详情包含当前归属名称，仓库不可见时不披露其组织。 */
    ReferenceWarehouseEntity findDetail(@Param("id") long id);

    /** 只接受已获准维护的标识，查不到时不泄露目标是否已删除。 */
    ReferenceWarehouseEntity findForMaintenance(@Param("id") long id);

    /** 归属检查不向仓库办理人披露组织资料。 */
    record Node(Long parentId, boolean enabled) {}

    /** 获取当前归属并共享锁定至本次仓库写入结束。 */
    Node lockOrganization(@Param("id") long id);

    /** 从近到远一次读取剩余层级，不再查询目标本身。 */
    List<Node> ancestors(@Param("parentId") long parentId, @Param("limit") int limit);

    /** 只给组织停用保护使用，全域判断是否仍有启用仓库，不对外返回具体仓库。 */
    boolean hasEnabledWarehouse(@Param("organizationId") long organizationId);

    /** 名称、归属、地址和说明整体提交，授权后仍须版本匹配。 */
    int edit(@Param("subjectId") long subjectId, @Param("id") long id, @Param("version") long version,
             @Param("name") String name, @Param("organizationId") long organizationId,
             @Param("address") String address, @Param("description") String description);

    /** 启停不改变主体授权关系，返回实际更新行数。 */
    int setEnabled(@Param("subjectId") long subjectId, @Param("id") long id, @Param("version") long version,
                   @Param("enabled") boolean enabled);
}
