-- L3-T04-R03，仅追加已完成风险确认且实际改变授权的事件。与 Permission 共用 InnoDB 主库事务。
-- 两版 V003 均可作为前置。停服单独核验 DDL，运行身份只授 INSERT，不回填历史事件。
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
    confirmed_at DATETIME(6) NOT NULL COMMENT '服务端确认成功的 UTC 时间',
    PRIMARY KEY (id),
    CONSTRAINT ck_grant_confirmation CHECK (operator_id>0 AND account_count>=0
        AND effective_count BETWEEN 0 AND account_count AND confirmation_type IN ('NOTICE','CHECK','TEXT'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin COMMENT='参考应用敏感授权成功确认流水';
