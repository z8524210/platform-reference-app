package com.platform.reference.product;

import com.platform.reference.administration.AdministrationDtos.StrictInput;
import com.platform.reference.product.entity.ReferenceProductEntity;

/** 商品录入与资料展示协议，不向客户端开放创建、修改审计字段。 */
final class ProductDtos {
    private ProductDtos() {}

    /** 编码、名称与基本单位必填，说明可空。 */
    record Create(String code, String name, String unit, String description) implements StrictInput {}

    /** 编码与基本单位固定，更新说明时可传 null 清空。 */
    record Edit(Long version, String name, String description) implements StrictInput {}

    /** 详情与单页记录共用只读资料，版本用于后续条件更新。 */
    record View(String id, String code, String name, String unit, String description, boolean enabled, long version) {
        /** 从已获准的商品记录取值，主键按字符串返回。 */
        static View from(ReferenceProductEntity row) {
            return new View(row.getId().toString(), row.getCode(), row.getName(), row.getUnit(),
                    row.getDescription(), row.isEnabled(), row.getVersion());
        }
    }
}
