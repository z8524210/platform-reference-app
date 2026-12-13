package com.platform.reference.product.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.platform.reference.product.entity.ReferenceProductEntity;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 商品资料按全局动作管理。新增、详情使用原生映射，资料和启停分别限定可写列。 */
@Mapper
public interface ReferenceProductMapper extends BaseMapper<ReferenceProductEntity> {
    /** 在数据库按编码或名称、启用状态组合查询，分页插件根据同一查询生成总数。 */
    IPage<ReferenceProductEntity> search(IPage<ReferenceProductEntity> page,
                                        @Param("keyword") String keyword, @Param("enabled") Boolean enabled);

    /** 版本匹配才更新，说明可清空，返回实际影响行数。 */
    int edit(@Param("id") long id, @Param("version") long version, @Param("name") String name,
             @Param("description") String description, @Param("actor") long actor);

    /** 只改变状态和修改审计，任何版本变化都会阻止覆盖。 */
    int setEnabled(@Param("id") long id, @Param("version") long version, @Param("enabled") boolean enabled,
                   @Param("actor") long actor);
}
