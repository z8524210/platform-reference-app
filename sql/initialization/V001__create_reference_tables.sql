-- 参考应用自有表。仅在 MySQL 8.4 新库执行一次，先按清单创建 User、Auth、Permission、Organization、Audit 表。
-- DDL 逐条提交。失败立即停止，由部署方核对已生效的表和约束。
SET NAMES utf8mb4;

-- 分配与额外保护策略。按稳定业务编码引用权限，不建立跨能力外键。
CREATE TABLE reference_permission_policy (
    permission_code VARCHAR(120) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '权限目录的稳定业务编码',
    delegable TINYINT NOT NULL COMMENT '1 允许分配给普通角色，0 禁止；系统禁止规则优先',
    additional_sensitive TINYINT NOT NULL COMMENT '1 额外保护配置此权限的账户，0 不增加保护；不改变强制保护',
    create_time DATETIME(6) NOT NULL COMMENT '策略创建时间，遵循数据库部署时间约定',
    create_by BIGINT NOT NULL COMMENT '创建策略的部署主体标识',
    update_time DATETIME(6) NOT NULL COMMENT '最后实际变更时间，遵循数据库部署时间约定',
    update_by BIGINT NOT NULL COMMENT '最后变更主体标识',
    PRIMARY KEY (permission_code),
    CONSTRAINT ck_reference_policy_flags CHECK (delegable IN (0,1) AND additional_sensitive IN (0,1)),
    CONSTRAINT ck_reference_policy_actor CHECK (create_by > 0 AND update_by > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='参考应用普通角色分配与额外账户保护策略';

-- 策略审计。只记录实际变化，与策略更新共用业务事务。
CREATE TABLE reference_permission_policy_audit (
    id BIGINT NOT NULL AUTO_INCREMENT COMMENT '策略变更流水标识',
    permission_code VARCHAR(120) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '变更时的权限编码',
    attribute VARCHAR(24) COLLATE utf8mb4_0900_bin NOT NULL COMMENT 'delegable 允许分配，additional_sensitive 额外保护',
    old_value TINYINT NOT NULL COMMENT '原值，1 是，0 否',
    new_value TINYINT NOT NULL COMMENT '变更后值，1 是，0 否',
    operator_id BIGINT NOT NULL COMMENT '在线认证的实际操作主体标识',
    changed_at DATETIME(6) NOT NULL COMMENT '策略实际变更时间，遵循数据库部署时间约定',
    PRIMARY KEY (id),
    CONSTRAINT ck_reference_audit_attribute CHECK (attribute IN ('delegable','additional_sensitive')),
    CONSTRAINT ck_reference_audit_change CHECK (old_value IN (0,1) AND new_value IN (0,1)
        AND old_value <> new_value AND operator_id > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='参考应用权限策略变更审计，仅记录实际变化';

-- 风险确认流水。仅在已确认且成功改变授权时追加，运行身份只有 INSERT 权限。
CREATE TABLE reference_grant_confirmation (
    id BIGINT NOT NULL AUTO_INCREMENT COMMENT '成功确认流水标识',
    operator_id BIGINT NOT NULL COMMENT '在线认证的实际操作者',
    action VARCHAR(32) NOT NULL COMMENT 'GLOBAL 授予角色、绑定权限、启用角色或启用权限',
    subject_id BIGINT NULL COMMENT '授予角色的目标账户，其他动作为空',
    role_id BIGINT NULL COMMENT '目标角色，全局权限恢复时为空',
    permission_id BIGINT NULL COMMENT '绑定或恢复的目标权限，其他动作为空',
    permission_codes VARCHAR(2048) NOT NULL COMMENT '本次操作涉及的权限编码，逗号分隔',
    sensitive_codes VARCHAR(2048) NOT NULL COMMENT '需确认的敏感编码，逗号分隔',
    account_count BIGINT NOT NULL COMMENT '配置影响账户数，单次授予为一',
    effective_count BIGINT NOT NULL COMMENT '当前新增至少一项有效权限的账户数',
    scope_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '含操作者、目标、配置和成员的 SHA-256 摘要',
    confirmation_type VARCHAR(12) NOT NULL COMMENT '已完成 NOTICE 提示确认、CHECK 勾选或 TEXT 文字确认',
    confirmed_at DATETIME(6) NOT NULL COMMENT '服务端确认成功时间，遵循数据库部署时间约定',
    PRIMARY KEY (id),
    CONSTRAINT ck_grant_confirmation CHECK (operator_id>0 AND account_count>=0
        AND effective_count BETWEEN 0 AND account_count AND confirmation_type IN ('NOTICE','CHECK','TEXT'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin COMMENT='参考应用敏感授权成功确认流水';

-- 每行代表一个独立计量单元。编码按二进制区分大小写，停用后仍占用原编码。
CREATE TABLE reference_product (
    id BIGINT NOT NULL AUTO_INCREMENT COMMENT '商品标识',
    code VARCHAR(80) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '唯一商品编码，创建后固定',
    name VARCHAR(120) NOT NULL COMMENT '商品名称',
    unit VARCHAR(32) NOT NULL COMMENT '基本计量单位，创建后固定',
    description VARCHAR(500) NULL COMMENT '商品说明，可空',
    enabled TINYINT NOT NULL COMMENT '1 启用，0 停用，停用保留资料',
    version BIGINT NOT NULL COMMENT '从 1 开始，资料或状态更新时递增',
    create_time DATETIME(6) NOT NULL COMMENT '创建时间，遵循数据库部署时间约定',
    create_by BIGINT NOT NULL COMMENT '创建主体标识',
    update_time DATETIME(6) NOT NULL COMMENT '最后修改时间，遵循数据库部署时间约定',
    update_by BIGINT NOT NULL COMMENT '最后修改主体标识',
    PRIMARY KEY (id),
    UNIQUE KEY uk_reference_product_code (code),
    CONSTRAINT ck_reference_product_state CHECK (enabled IN (0,1) AND version > 0),
    CONSTRAINT ck_reference_product_actor CHECK (create_by > 0 AND update_by > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品基础资料';

-- 组织归属仅引用 Organization 公开标识，不建立跨能力外键。组织停用前按归属核对启用仓库。
CREATE TABLE reference_warehouse (
    id BIGINT NOT NULL AUTO_INCREMENT COMMENT '仓库标识',
    code VARCHAR(80) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '唯一仓库编码，创建后固定',
    name VARCHAR(120) NOT NULL COMMENT '仓库名称',
    organization_id BIGINT NOT NULL COMMENT '所属 GLOBAL 组织节点标识，不授予访问权',
    address VARCHAR(255) NULL COMMENT '仓库地址，可空',
    description VARCHAR(500) NULL COMMENT '仓库说明，可空',
    enabled TINYINT NOT NULL COMMENT '1 启用，0 停用，停用保留授权关系',
    version BIGINT NOT NULL COMMENT '从 1 开始，资料或状态更新时递增',
    create_time DATETIME(6) NOT NULL COMMENT '创建时间，遵循数据库部署时间约定',
    create_by BIGINT NOT NULL COMMENT '创建主体标识',
    update_time DATETIME(6) NOT NULL COMMENT '最后修改时间，遵循数据库部署时间约定',
    update_by BIGINT NOT NULL COMMENT '最后修改主体标识',
    PRIMARY KEY (id),
    UNIQUE KEY uk_reference_warehouse_code (code),
    KEY idx_reference_warehouse_org (organization_id, enabled),
    CONSTRAINT ck_reference_warehouse_state CHECK (organization_id > 0 AND enabled IN (0,1) AND version > 0),
    CONSTRAINT ck_reference_warehouse_actor CHECK (create_by > 0 AND update_by > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='仓库基础资料及组织归属';

-- 一个主体一对范围、一个版本。无行视为双 NONE 版本 0，撤权仍保留版本，防止旧页面覆盖撤销。
CREATE TABLE reference_warehouse_scope (
    subject_id BIGINT NOT NULL COMMENT 'User 公开主体标识，无跨能力外键',
    read_mode VARCHAR(12) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '查看范围，NONE 无、SPECIFIED 指定、ALL 含未来仓库',
    write_mode VARCHAR(12) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '维护范围，NONE 无、SPECIFIED 指定、ALL 含未来仓库',
    version BIGINT NOT NULL COMMENT '首次写入为 1，任一范围实际变更、撤销或模型升级时统一递增',
    create_time DATETIME(6) NOT NULL COMMENT '首次配置时间，遵循数据库部署时间约定',
    create_by BIGINT NOT NULL COMMENT '首次配置主体标识',
    update_time DATETIME(6) NOT NULL COMMENT '最后变更时间，遵循数据库部署时间约定',
    update_by BIGINT NOT NULL COMMENT '最后变更主体标识',
    PRIMARY KEY (subject_id),
    -- 维护必须包含于查看。指定集合的非空性、上限及包含关系由应用跨行核对。
    CONSTRAINT ck_reference_scope_modes CHECK (
        (read_mode = 'NONE' AND write_mode = 'NONE')
        OR (read_mode = 'SPECIFIED' AND write_mode IN ('NONE','SPECIFIED'))
        OR (read_mode = 'ALL' AND write_mode IN ('NONE','SPECIFIED','ALL'))),
    CONSTRAINT ck_reference_scope_identity CHECK (subject_id > 0 AND version > 0 AND create_by > 0 AND update_by > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户仓库查看和维护范围及统一版本';

-- 指定查看时保存全部查看项，全仓查看时仅保存指定维护项。组合主键使同仓只记一次。
CREATE TABLE reference_warehouse_scope_item (
    subject_id BIGINT NOT NULL COMMENT '仓库范围所属主体标识',
    warehouse_id BIGINT NOT NULL COMMENT '指定仓库标识',
    can_write TINYINT NOT NULL COMMENT '0 仅在查看范围内，1 同时在维护范围内，具体动作另行授权',
    PRIMARY KEY (subject_id, warehouse_id),
    KEY idx_reference_scope_warehouse (warehouse_id),
    CONSTRAINT ck_reference_scope_item_write CHECK (can_write IN (0,1)),
    CONSTRAINT fk_reference_scope_subject FOREIGN KEY (subject_id) REFERENCES reference_warehouse_scope (subject_id),
    CONSTRAINT fk_reference_scope_warehouse FOREIGN KEY (warehouse_id) REFERENCES reference_warehouse (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户指定仓库明细';
