package com.platform.reference.warehouse;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.AdministrationDtos.StrictInput;
import com.platform.reference.iam.authorization.ManagementAuthorization.CatalogAccess;
import com.platform.reference.warehouse.entity.ReferenceWarehouseEntity;

import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_STATUS;
import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_UPDATE;

/** 仓库接口只接受指定操作允许修改的业务字段。 */
final class WarehouseDtos {
    private WarehouseDtos() {}

    /** 创建时组织必填，地址及说明可空。 */
    record Create(String code, String name, String organizationId, String address, String description)
            implements StrictInput {}

    /** 按页面版本更新资料，编码和状态不可经此入口修改。 */
    record Edit(Long version, String name, String organizationId, String address, String description)
            implements StrictInput {}

    /** 单页记录与详情共用最小展示资料，不返回组织树或授权配置。 */
    record View(String id, String code, String name, String organizationId, String organizationName,
                String address, String description, boolean enabled, long version, boolean canEdit, boolean canToggle) {
        /** 仅映射可见仓库。缺失或异常名称中止整页，不能用空名、标识或其他仓库的名称补齐。 */
        static View from(ReferenceWarehouseEntity row, CatalogAccess access) {
            String organizationName = row.getOrganizationName();
            if (organizationName == null) {
                throw new CoreException(OrganizationErrorCode.NOT_FOUND);
            }
            if (organizationName.isBlank() || !organizationName.equals(organizationName.strip())
                    || organizationName.codePointCount(0, organizationName.length()) > 120) {
                throw new CoreException(OrganizationErrorCode.STORAGE_FAILURE);
            }
            boolean writable = access.warehouses().writable(row.getId());
            return new View(row.getId().toString(), row.getCode(), row.getName(), Long.toString(row.getOrganizationId()),
                    organizationName, row.getAddress(), row.getDescription(), row.isEnabled(), row.getVersion(),
                    writable && access.actions().contains(WAREHOUSE_UPDATE),
                    writable && access.actions().contains(WAREHOUSE_STATUS));
        }
    }

    /**
     * 仓库办理专用组织候选。编码区分同名同路径的组织，标识以十进制字符串传递。
     * @param parentId 同批有效候选中的直接上级标识，顶级显式返回 null 以区别旧版缺失字段
     */
    record Choice(String id, String code, String name, @JsonInclude(JsonInclude.Include.ALWAYS) String parentId) {}
}
