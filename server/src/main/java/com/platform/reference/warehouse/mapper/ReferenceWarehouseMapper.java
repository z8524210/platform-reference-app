package com.platform.reference.warehouse.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 普通业务的查询和更新只走带范围的显式 SQL，原生 insert 仅在事务锁定全仓资格后使用。 */
@Mapper
public interface ReferenceWarehouseMapper extends BaseMapper<ReferenceWarehouseEntity> {
    /** 由分页插件根据完整范围和筛选条件取得总数及当前页。 */
    IPage<ReferenceWarehouseEntity> search(IPage<ReferenceWarehouseEntity> page, @Param("subjectId") long subjectId,
                                         @Param("scopeVersion") long scopeVersion, @Param("keyword") String keyword, @Param("enabled") Boolean enabled);

    /** 对不存在、未获准的仓库统一返回 null。 */
    ReferenceWarehouseEntity findAccessible(@Param("subjectId") long subjectId, @Param("scopeVersion") long scopeVersion,
                                              @Param("id") long id);

    /** 只给组织停用保护使用，全域判断是否仍有启用仓库，不对外返回具体仓库。 */
    boolean hasEnabledWarehouse(@Param("organizationId") long organizationId);

    /** 组织、名称、可空地址与说明整体提交，要求当前版本及实际主体范围同时匹配。 */
    int edit(@Param("subjectId") long subjectId, @Param("scopeVersion") long scopeVersion,
             @Param("id") long id, @Param("version") long version,
             @Param("name") String name, @Param("organizationId") long organizationId,
             @Param("address") String address, @Param("description") String description);

    /** 启停不改变主体授权关系，返回实际更新行数。 */
    int setEnabled(@Param("subjectId") long subjectId, @Param("scopeVersion") long scopeVersion,
             @Param("id") long id, @Param("version") long version,
                   @Param("enabled") boolean enabled);
}
