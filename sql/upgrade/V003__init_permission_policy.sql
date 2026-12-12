-- L3-T04-R02。仅限已提交 V001、V002 的独占维护窗口。保留已有授权和状态。
-- 专用连接先 SET @upgrade_actor 为本次获批部署主体正整数。首错停止并回滚或断开，禁止自动重连。
ROLLBACK;
SET NAMES utf8mb4;
SET @actor_text = CAST(@upgrade_actor AS CHAR);
SET @upgrade_actor = NULL;
DROP TEMPORARY TABLE IF EXISTS r02_assert, r02_defaults;
-- 利用重复键 1062 报告失败原因，无需创建存储过程。
CREATE TEMPORARY TABLE r02_assert (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO r02_assert VALUES ('INVALID_UPGRADE_ACTOR'),('MISSING_LOCK'),('CHECK_SYSTEM_ROLE'),
    ('CHECK_T04_BASELINE'),('CHECK_EXISTING_GRANTS'),('CHECK_NEW_DEFINITIONS'),
    ('CHECK_NEW_BINDINGS'),('CHECK_POLICIES');
INSERT INTO r02_assert SELECT 'INVALID_UPGRADE_ACTOR'
WHERE @actor_text IS NULL OR NOT REGEXP_LIKE(@actor_text, '^[1-9][0-9]{0,18}$')
   OR (CHAR_LENGTH(@actor_text)=19 AND @actor_text > '9223372036854775807');
SET @actor = CAST(@actor_text AS SIGNED);
CREATE TEMPORARY TABLE r02_defaults (
    code VARCHAR(120) COLLATE utf8mb4_0900_bin PRIMARY KEY,
    delegable TINYINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO r02_defaults VALUES
    ('user:read',1),('user:create',1),('user:update',1),('user:disable',1),
    ('user:restore',1),('user:reset-password',1),('role:read',1),('permission:read',1),
    ('role:create',0),('role:update',0),('role:enable',0),('role:disable',0),
    ('role:permission:manage',0),('user:role:manage',0);

SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
SET @locked = NULL, @admin = NULL;
SELECT id INTO @locked FROM permission_write_lock WHERE id=1 FOR UPDATE;
INSERT INTO r02_assert SELECT 'MISSING_LOCK' WHERE @locked IS NULL;
SELECT id INTO @admin FROM permission_role WHERE scope_id=0 AND code='system-admin' AND enabled=1 FOR SHARE;
-- 仅升级原首账户的系统角色，拒绝给异常新增的系统成员扩权。门闩不作为本次审计主体来源。
INSERT INTO r02_assert SELECT 'CHECK_SYSTEM_ROLE' WHERE @admin IS NULL
    OR (SELECT COUNT(*) FROM permission_subject_role WHERE scope_id=0 AND role_id=@admin) <> 1
    OR NOT EXISTS (SELECT 1 FROM permission_subject_role s JOIN user_bootstrap b ON b.first_user_id=s.subject_id
                   WHERE b.id=1 AND b.closed_at IS NOT NULL AND s.scope_id=0 AND s.role_id=@admin);
INSERT INTO r02_assert SELECT 'CHECK_T04_BASELINE'
WHERE (SELECT COUNT(*) FROM permission_definition) <> 14
   OR (SELECT COUNT(*) FROM r02_defaults x JOIN permission_definition d ON d.code=x.code) <> 14
   OR EXISTS (SELECT 1 FROM reference_permission_policy)
   OR EXISTS (SELECT 1 FROM reference_permission_policy_audit);
-- T04 普通角色仅可配置查询。异常历史授权不能未经交接直接升级；不要求系统角色保留全部旧权限。
INSERT INTO r02_assert SELECT 'CHECK_EXISTING_GRANTS' WHERE EXISTS (
    SELECT 1 FROM permission_role_permission rp JOIN permission_definition p ON p.id=rp.permission_id
    WHERE rp.scope_id<>0 OR (rp.role_id<>@admin AND p.code NOT IN ('user:read','role:read','permission:read'))
);
SET @changed = UTC_TIMESTAMP(6);
INSERT INTO permission_definition (code,name,description,enabled,create_time,create_by,update_time,update_by) VALUES
    ('permission:status:manage','权限状态管理','全局启用或停用获准的用户管理功能。',1,@changed,@actor,@changed,@actor),
    ('permission:policy:manage','权限策略管理','调整普通角色可分配范围和账户保护。',1,@changed,@actor,@changed,@actor);
SET @written = ROW_COUNT();
INSERT INTO r02_assert SELECT 'CHECK_NEW_DEFINITIONS' WHERE @written<>2;
INSERT INTO permission_role_permission (scope_id,role_id,permission_id)
SELECT 0,@admin,id FROM permission_definition WHERE code IN ('permission:status:manage','permission:policy:manage');
SET @written = ROW_COUNT();
INSERT INTO r02_assert SELECT 'CHECK_NEW_BINDINGS' WHERE @written<>2 OR (
    SELECT COUNT(*) FROM permission_role_permission rp JOIN permission_definition d ON d.id=rp.permission_id
    WHERE rp.scope_id=0 AND rp.role_id=@admin AND d.enabled=1 AND d.create_by=@actor AND d.update_by=@actor
      AND d.code IN ('permission:status:manage','permission:policy:manage'))<>2;
INSERT INTO r02_defaults VALUES ('permission:status:manage',0),('permission:policy:manage',0);
INSERT INTO reference_permission_policy
    (permission_code,delegable,additional_sensitive,create_time,create_by,update_time,update_by)
SELECT code,delegable,0,@changed,@actor,@changed,@actor FROM r02_defaults;
SET @written = ROW_COUNT();
INSERT INTO r02_assert SELECT 'CHECK_POLICIES' WHERE @written<>16 OR (
    SELECT COUNT(*) FROM r02_defaults x JOIN reference_permission_policy p ON p.permission_code=x.code
    WHERE p.delegable=x.delegable AND p.additional_sensitive=0 AND p.create_by=@actor AND p.update_by=@actor)<>16;
COMMIT;
SELECT 'COMMITTED' AS result, @@server_uuid AS server_uuid, DATABASE() AS target_schema,
       CURRENT_USER() AS database_actor, @actor AS deployment_actor, @admin AS system_role_id, @changed AS changed_at_utc;
DROP TEMPORARY TABLE IF EXISTS r02_assert, r02_defaults;
