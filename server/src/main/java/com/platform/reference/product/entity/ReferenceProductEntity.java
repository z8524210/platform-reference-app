package com.platform.reference.product.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import com.platform.framework.mybatis.AuditedEntity;

/** 单一库存计量单元。编码与基本单位仅在创建时写入，审计列由 L1 在插入时填充。 */
@TableName("reference_product")
public final class ReferenceProductEntity extends AuditedEntity {
    @TableId(type = IdType.AUTO)
    private Long id;
    private String code;
    private String name;
    private String unit;
    private String description;
    private boolean enabled;
    private long version;

    /** 使用已校验的业务资料创建启用商品，主键由数据库回填。 */
    public static ReferenceProductEntity create(String code, String name, String unit, String description) {
        var row = new ReferenceProductEntity();
        row.code = code;
        row.name = name;
        row.unit = unit;
        row.description = description;
        row.enabled = true;
        row.version = 1;
        return row;
    }

    public Long getId() { return id; }
    public String getCode() { return code; }
    public String getName() { return name; }
    public String getUnit() { return unit; }
    public String getDescription() { return description; }
    public boolean isEnabled() { return enabled; }
    public long getVersion() { return version; }
}
