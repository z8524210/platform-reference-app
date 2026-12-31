package com.platform.reference.warehouse.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import com.platform.framework.mybatis.AuditedEntity;

/** 仓库只保存组织公开标识，关联名称仅用于本次展示。新建记录的审计列由 L1 填充。 */
@TableName("reference_warehouse")
public final class ReferenceWarehouseEntity extends AuditedEntity {
    @TableId(type = IdType.AUTO)
    private Long id;
    private String code;
    private String name;
    private long organizationId;
    private String address;
    private String description;
    private boolean enabled;
    private long version;
    /** 本次查询投影，只表示主体维护范围，不能作为写入凭证或参与实体新增。 */
    @TableField(exist = false)
    private boolean maintainable;
    /** 只读联查的归属名称，不是写入值或组织有效性的依据。 */
    @TableField(exist = false)
    private String organizationName;

    /** 由应用服务核对全仓资格和组织有效性后创建，初始状态为启用。 */
    public static ReferenceWarehouseEntity create(String code, String name, long organizationId,
                                                  String address, String description) {
        var row = new ReferenceWarehouseEntity();
        row.code = code;
        row.name = name;
        row.organizationId = organizationId;
        row.address = address;
        row.description = description;
        row.enabled = true;
        row.version = 1;
        return row;
    }

    public boolean isMaintainable() { return maintainable; }
    public Long getId() { return id; }
    public String getCode() { return code; }
    public String getName() { return name; }
    public long getOrganizationId() { return organizationId; }
    public String getOrganizationName() { return organizationName; }
    public String getAddress() { return address; }
    public String getDescription() { return description; }
    public boolean isEnabled() { return enabled; }
    public long getVersion() { return version; }
}
