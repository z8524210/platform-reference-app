-- L3 TIME-01。仅修订 V002、V004 的时间列注释。保留 DATETIME(6)、非空及无默认值约束。
-- 各条 DDL 单独提交，停服后逐表核验。不改变已有值，也不能据此推断或切换存储时区。
ALTER TABLE reference_permission_policy
    MODIFY COLUMN create_time DATETIME(6) NOT NULL COMMENT '策略创建时间，遵循数据库部署时间约定',
    MODIFY COLUMN update_time DATETIME(6) NOT NULL COMMENT '最后实际变更时间，遵循数据库部署时间约定';

ALTER TABLE reference_permission_policy_audit
    MODIFY COLUMN changed_at DATETIME(6) NOT NULL COMMENT '策略实际变更时间，遵循数据库部署时间约定';

ALTER TABLE reference_grant_confirmation
    MODIFY COLUMN confirmed_at DATETIME(6) NOT NULL COMMENT '服务端确认成功时间，遵循数据库部署时间约定';
