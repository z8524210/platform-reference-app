-- TIME-01 新装专用。使用部署会话的当地时间，已提交本步骤任一版本的库禁止重跑。
-- L3-T04-R03。仅限已提交 V001、V002 且未执行任一版 V003 的独占维护窗口。
-- 专用连接零参数执行，首错停止并回滚或断开，禁止自动重连。实际发布人员和审批由部署流程记录。
ROLLBACK;
SET NAMES utf8mb4;
DROP TEMPORARY TABLE IF EXISTS r02_assert, r02_defaults;
-- 利用重复键 1062 报告失败原因，无需创建存储过程。
CREATE TEMPORARY TABLE r02_assert (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO r02_assert VALUES ('INVALID_BOOTSTRAP'),('MISSING_LOCK'),('CHECK_SYSTEM_ROLE'),
    ('CHECK_T04_BASELINE'),('CHECK_EXISTING_GRANTS'),('CHECK_NEW_DEFINITIONS'),
    ('CHECK_NEW_BINDINGS'),('CHECK_POLICIES');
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
SET @locked = NULL, @admin = NULL, @first_user_id = NULL, @initialization_actor = NULL;
SELECT id INTO @locked FROM permission_write_lock WHERE id=1 FOR UPDATE;
INSERT INTO r02_assert SELECT 'MISSING_LOCK' WHERE @locked IS NULL;
-- 先取得 Permission 写锁，再共享锁定已闭合门闩。部署主体用于基础数据归属，首账户只用于核对绑定。
SELECT first_user_id, closed_by INTO @first_user_id, @initialization_actor
FROM user_bootstrap
WHERE id=1 AND closed_at IS NOT NULL AND first_user_id>0 AND closed_by BETWEEN 1 AND 9223372036854775807
FOR SHARE;
INSERT INTO r02_assert SELECT 'INVALID_BOOTSTRAP' WHERE @first_user_id IS NULL OR @initialization_actor IS NULL;
SELECT id INTO @admin FROM permission_role WHERE scope_id=0 AND code='system-admin' AND enabled=1 FOR SHARE;
-- 仅升级原首账户的系统角色，拒绝给异常新增的系统成员扩权。
INSERT INTO r02_assert SELECT 'CHECK_SYSTEM_ROLE' WHERE @admin IS NULL
    OR (SELECT COUNT(*) FROM permission_subject_role WHERE scope_id=0 AND role_id=@admin) <> 1
    OR NOT EXISTS (SELECT 1 FROM permission_subject_role
                   WHERE subject_id=@first_user_id AND scope_id=0 AND role_id=@admin);
INSERT INTO r02_assert SELECT 'CHECK_T04_BASELINE'
WHERE (SELECT COUNT(*) FROM permission_definition) <> 14
   OR (SELECT COUNT(*) FROM r02_defaults x JOIN permission_definition d ON d.code=x.code) <> 14
   OR EXISTS (SELECT 1 FROM reference_permission_policy)
   OR EXISTS (SELECT 1 FROM reference_permission_policy_audit);
-- T04 普通角色仅可配置查询。异常历史授权不能直接升级；不要求系统角色保留全部旧权限。
INSERT INTO r02_assert SELECT 'CHECK_EXISTING_GRANTS' WHERE EXISTS (
    SELECT 1 FROM permission_role_permission rp JOIN permission_definition p ON p.id=rp.permission_id
    WHERE rp.scope_id<>0 OR (rp.role_id<>@admin AND p.code NOT IN ('user:read','role:read','permission:read'))
);
SET @changed = CURRENT_TIMESTAMP(6);
INSERT INTO permission_definition (code,name,description,enabled,create_time,create_by,update_time,update_by) VALUES
    ('permission:status:manage','权限状态管理','全局启用或停用获准的用户管理功能。',1,@changed,@initialization_actor,@changed,@initialization_actor),
    ('permission:policy:manage','权限策略管理','调整普通角色可分配范围和账户保护。',1,@changed,@initialization_actor,@changed,@initialization_actor);
SET @definitions = ROW_COUNT();
INSERT INTO r02_assert SELECT 'CHECK_NEW_DEFINITIONS' WHERE @definitions<>2;
INSERT INTO permission_role_permission (scope_id,role_id,permission_id)
SELECT 0,@admin,id FROM permission_definition WHERE code IN ('permission:status:manage','permission:policy:manage');
SET @bindings = ROW_COUNT();
INSERT INTO r02_assert SELECT 'CHECK_NEW_BINDINGS' WHERE @bindings<>2 OR (
    SELECT COUNT(*) FROM permission_role_permission rp JOIN permission_definition d ON d.id=rp.permission_id
    WHERE rp.scope_id=0 AND rp.role_id=@admin AND d.enabled=1 AND d.create_by=@initialization_actor AND d.update_by=@initialization_actor
      AND d.code IN ('permission:status:manage','permission:policy:manage'))<>2;
INSERT INTO r02_defaults VALUES ('permission:status:manage',0),('permission:policy:manage',0);
INSERT INTO reference_permission_policy
    (permission_code,delegable,additional_sensitive,create_time,create_by,update_time,update_by)
SELECT code,delegable,0,@changed,@initialization_actor,@changed,@initialization_actor FROM r02_defaults;
SET @policies = ROW_COUNT();
INSERT INTO r02_assert SELECT 'CHECK_POLICIES' WHERE @policies<>16 OR (
    SELECT COUNT(*) FROM r02_defaults x JOIN reference_permission_policy p ON p.permission_code=x.code
    WHERE p.delegable=x.delegable AND p.additional_sensitive=0 AND p.create_by=@initialization_actor AND p.update_by=@initialization_actor)<>16;
COMMIT;
SELECT 'COMMITTED' AS result, @@server_uuid AS server_uuid, DATABASE() AS target_schema,
       CURRENT_USER() AS database_actor, @initialization_actor AS initialization_actor,
       @admin AS system_role_id, @changed AS changed_at_local,
       @definitions AS added_permissions, @bindings AS added_bindings, @policies AS added_policies;
DROP TEMPORARY TABLE IF EXISTS r02_assert, r02_defaults;
