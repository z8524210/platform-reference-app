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
    deleted TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除标记，本表不开放删除，固定为 0',
    PRIMARY KEY (id),
    UNIQUE KEY uk_reference_product_code (code),
    CONSTRAINT ck_reference_product_state CHECK (enabled IN (0,1) AND version > 0),
    CONSTRAINT ck_reference_product_actor CHECK (create_by > 0 AND update_by > 0),
    CONSTRAINT ck_reference_product_deleted CHECK (deleted = 0)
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
    deleted TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除标记，本表不开放删除，固定为 0',
    PRIMARY KEY (id),
    UNIQUE KEY uk_reference_warehouse_code (code),
    KEY idx_reference_warehouse_org (organization_id, enabled),
    CONSTRAINT ck_reference_warehouse_state CHECK (organization_id > 0 AND enabled IN (0,1) AND version > 0),
    CONSTRAINT ck_reference_warehouse_actor CHECK (create_by > 0 AND update_by > 0),
    CONSTRAINT ck_reference_warehouse_deleted CHECK (deleted = 0)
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

-- 授权办理登记。一个操作有一条登记 R、至多一条终态 T，成功终态和业务同源提交。
-- 两个方向争用同一资源。初始前序为全零，之后用最近终态操作号。活动项和前序分别唯一。
CREATE TABLE reference_grant_operation (
    row_seq BIGINT NOT NULL AUTO_INCREMENT COMMENT '本表局部顺序，不代表全库提交顺序',
    operation_id BINARY(16) NOT NULL COMMENT '服务端随机操作号，禁止全零，不作授权凭据',
    slot VARCHAR(1) NOT NULL COMMENT 'R 登记，T 仅追加的唯一终态',
    scope_id BIGINT NOT NULL COMMENT '单企业 GLOBAL 固定为 0',
    family VARCHAR(20) NOT NULL COMMENT 'ROLE_PERMISSION 角色权限，SUBJECT_ROLE 主体角色，ROLE_STATUS 角色状态，PERMISSION_STATUS 权限状态',
    key1 BIGINT NOT NULL COMMENT '按资源依次为角色、主体、角色、权限标识',
    key2 BIGINT NOT NULL COMMENT '关系的权限或角色标识，状态动作固定为 0',
    actor_id BIGINT NOT NULL COMMENT 'R 可信申请人，T 实际办结者，不保存账号资料',
    registration_key BINARY(16) NULL COMMENT '仅 R 保存的随机登记关联键，同一申请人在域内唯一',
    protocol VARCHAR(12) NOT NULL COMMENT '授权办理协议版本',
    action VARCHAR(24) NOT NULL COMMENT '八个受控方向对应的 Permission 动作',
    expected TINYINT NOT NULL COMMENT '期望已绑定或启用为 1，解绑撤销或停用为 0',
    confirmation_type VARCHAR(8) NULL COMMENT '仅 R 保存 NONE、NOTICE、TEXT 或 CHECK，不记答案',
    parameter_hash BINARY(32) NULL COMMENT '仅 R 保存受保护登记参数摘要，不存校验凭据',
    confirmation_hash BINARY(32) NULL COMMENT '仅需确认的 R 保存风险指纹',
    predecessor BINARY(16) NULL COMMENT 'R 占用的前序，配对 T 为空，空闲作废 T 保留前序',
    result VARCHAR(16) NULL COMMENT '仅 T 保存 CHANGED、UNCHANGED、SAVED、NOT_EXECUTED、ROLLED_BACK 或 SEALED',
    reason VARCHAR(20) NULL COMMENT '仅 T 记录完成、拒绝、回滚、本人停止或核准的空闲作废原因',
    basis_hash BINARY(32) NULL COMMENT '仅受控处置 T 保存处置依据关联摘要',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '主库登记或办结时间',
    claimed_at DATETIME(6) NULL COMMENT '仅 R 待执行转换为已受理时写入，未受理为空',
    closed_at DATETIME(6) NULL COMMENT '仅 R 在追加终态的同一事务中关闭',
    expires_at DATETIME(6) GENERATED ALWAYS AS (IF(slot='R',created_at + INTERVAL 5 MINUTE,NULL)) STORED
        COMMENT '仅限制待执行的 R，自登记起 5 分钟，到点不再受理',
    active TINYINT GENERATED ALWAYS AS (IF(slot='R' AND closed_at IS NULL,1,NULL)) STORED
        COMMENT '未关闭的 R 固定为 1，其他行为空，不因时间自动解除占用',
    role_name VARCHAR(120) NULL COMMENT '首次登记时的角色名称，旧记录、终态及不涉及角色时为空',
    role_code VARCHAR(80) NULL COMMENT '首次登记时的角色编码，与角色名称同时留存或为空',
    permission_name VARCHAR(120) NULL COMMENT '首次登记时的权限名称，旧记录、终态及不涉及权限时为空',
    permission_code VARCHAR(120) NULL COMMENT '首次登记时的权限编码，与权限名称同时留存或为空',
    PRIMARY KEY (row_seq),
    UNIQUE KEY uk_grant_slot (operation_id,slot),
    UNIQUE KEY uk_grant_registration (scope_id,actor_id,registration_key),
    UNIQUE KEY uk_grant_active (scope_id,family,key1,key2,active),
    UNIQUE KEY uk_grant_predecessor (scope_id,family,key1,key2,predecessor),
    KEY idx_grant_latest (scope_id,family,key1,key2,slot,row_seq),
    KEY idx_grant_recent (scope_id,actor_id,slot,active,created_at,row_seq),
    KEY idx_grant_expiry (active,expires_at),
    CONSTRAINT ck_grant_owner CHECK (actor_id>0 AND scope_id=0 AND protocol='grant-v1'
        AND operation_id<>0x00000000000000000000000000000000 AND key1>0),
    CONSTRAINT ck_grant_direction CHECK (
        (family='ROLE_PERMISSION' AND key2>0 AND ((expected=1 AND action='BIND_PERMISSION') OR (expected=0 AND action='UNBIND_PERMISSION')))
        OR (family='SUBJECT_ROLE' AND key2>0 AND ((expected=1 AND action='ASSIGN_ROLE') OR (expected=0 AND action='REVOKE_ROLE')))
        OR (family='ROLE_STATUS' AND key2=0 AND ((expected=1 AND action='ENABLE_ROLE') OR (expected=0 AND action='DISABLE_ROLE')))
        OR (family='PERMISSION_STATUS' AND key2=0 AND ((expected=1 AND action='ENABLE_PERMISSION') OR (expected=0 AND action='DISABLE_PERMISSION')))),
    CONSTRAINT ck_grant_stage CHECK (
        (slot='R' AND registration_key IS NOT NULL AND registration_key<>0x00000000000000000000000000000000
         AND predecessor IS NOT NULL AND predecessor<>operation_id AND parameter_hash IS NOT NULL
         AND confirmation_type IS NOT NULL AND ((confirmation_type='NONE' AND confirmation_hash IS NULL)
           OR (expected=1 AND confirmation_type IN ('NOTICE','TEXT','CHECK') AND confirmation_hash IS NOT NULL))
         AND result IS NULL AND reason IS NULL AND basis_hash IS NULL
         AND (claimed_at IS NULL OR (claimed_at>=created_at AND claimed_at<created_at + INTERVAL 5 MINUTE))
         AND (closed_at IS NULL OR closed_at>=COALESCE(claimed_at,created_at)))
        OR (slot='T' AND registration_key IS NULL AND confirmation_type IS NULL AND parameter_hash IS NULL
         AND confirmation_hash IS NULL AND claimed_at IS NULL AND closed_at IS NULL
         AND result IS NOT NULL AND reason IS NOT NULL AND (
            (predecessor IS NULL AND basis_hash IS NULL AND (
                (reason='COMMIT' AND ((key2>0 AND result IN ('CHANGED','UNCHANGED')) OR (key2=0 AND result='SAVED')))
                OR (reason='REJECT' AND result='NOT_EXECUTED') OR (reason='ROLLBACK' AND result='ROLLED_BACK')))
            OR (predecessor IS NULL AND basis_hash IS NOT NULL AND reason='STOP' AND result IN ('NOT_EXECUTED','SEALED'))
            OR (predecessor IS NOT NULL AND basis_hash IS NOT NULL AND reason='EMERGENCY' AND result='SEALED')))),
    -- 旧记录和终态不带名称。新登记按资源留存完整配对，显式处理 NULL，避免 CHECK 因 UNKNOWN 放行。
    CONSTRAINT ck_grant_labels CHECK (
        (role_name IS NULL AND role_code IS NULL AND permission_name IS NULL AND permission_code IS NULL)
        OR (slot='R'
            AND IF(family='PERMISSION_STATUS', role_name IS NULL AND role_code IS NULL,
                   COALESCE(TRIM(role_name),'')<>'' AND COALESCE(TRIM(role_code),'')<>'')
            AND IF(family IN ('SUBJECT_ROLE','ROLE_STATUS'), permission_name IS NULL AND permission_code IS NULL,
                   COALESCE(TRIM(permission_name),'')<>'' AND COALESCE(TRIM(permission_code),'')<>'')))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin COMMENT='全局授权办理登记和唯一终态，未决与资源最近前序不得清除';
