-- L3-T04-R02 应用策略和变更审计。MySQL 8.4，停服执行，逐表核验 DDL 提交结果。
-- 编码与公开目录精确匹配；不建立跨能力外键，不复制目录状态或账户关系。
CREATE TABLE reference_permission_policy (
    permission_code VARCHAR(120) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '权限目录的稳定业务编码',
    delegable TINYINT NOT NULL COMMENT '1 允许分配给普通角色，0 禁止；系统禁止规则优先',
    additional_sensitive TINYINT NOT NULL COMMENT '1 额外保护配置此权限的账户，0 不增加保护；不改变强制保护',
    create_time DATETIME(6) NOT NULL COMMENT '策略创建时间，UTC',
    create_by BIGINT NOT NULL COMMENT '创建策略的部署主体标识',
    update_time DATETIME(6) NOT NULL COMMENT '最后实际变更时间，UTC',
    update_by BIGINT NOT NULL COMMENT '最后变更主体标识',
    PRIMARY KEY (permission_code),
    CONSTRAINT ck_reference_policy_flags CHECK (delegable IN (0,1) AND additional_sensitive IN (0,1)),
    CONSTRAINT ck_reference_policy_actor CHECK (create_by > 0 AND update_by > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='参考应用普通角色分配与额外账户保护策略';

CREATE TABLE reference_permission_policy_audit (
    id BIGINT NOT NULL AUTO_INCREMENT COMMENT '策略变更流水标识',
    permission_code VARCHAR(120) COLLATE utf8mb4_0900_bin NOT NULL COMMENT '变更时的权限编码',
    attribute VARCHAR(24) COLLATE utf8mb4_0900_bin NOT NULL COMMENT 'delegable 允许分配，additional_sensitive 额外保护',
    old_value TINYINT NOT NULL COMMENT '原值，1 是，0 否',
    new_value TINYINT NOT NULL COMMENT '变更后值，1 是，0 否',
    operator_id BIGINT NOT NULL COMMENT '在线认证的实际操作主体标识',
    changed_at DATETIME(6) NOT NULL COMMENT '策略实际变更时间，UTC',
    PRIMARY KEY (id),
    CONSTRAINT ck_reference_audit_attribute CHECK (attribute IN ('delegable','additional_sensitive')),
    CONSTRAINT ck_reference_audit_change CHECK (old_value IN (0,1) AND new_value IN (0,1)
        AND old_value <> new_value AND operator_id > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='参考应用权限策略变更审计，仅记录实际变化';
