-- 归属：L3 客户端部署。用途：为已批准的实际首账户一次性建立 T04 GLOBAL 管理关系。
-- MySQL 8.4，全新专用连接，启用失败即停止，关闭自动重连。审批变量见 docs/t04-deployment.md。
-- temporary 对象随连接销毁。所有业务 DML 属于同一个 InnoDB 事务，批处理遇错断开即回滚。
SET NAMES utf8mb4;
CREATE TEMPORARY TABLE t04_assert (
    reason VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY
) ENGINE=InnoDB;
-- 将故障原因作为唯一键。断言失败时 MySQL 1062 直接给出原因，兼容无例程创建权限的发布会话。
INSERT INTO t04_assert (reason) VALUES
    ('INVALID_DEPLOYMENT_APPROVAL'), ('WRONG_DATABASE_OR_INSTANCE'), ('PERMISSION_LOCK_MISSING'),
    ('FIRST_ACCOUNT_OR_APPROVAL_MISMATCH'), ('ALREADY_MATCHES_VERIFY_CHANGE_HISTORY'),
    ('EXISTING_PERMISSION_OR_ROLE_CONFLICT'), ('INCOMPLETE_PERMISSION_CATALOG'),
    ('INCOMPLETE_SYSTEM_ROLE'), ('INCOMPLETE_ADMIN_PERMISSIONS'), ('INCOMPLETE_ADMIN_ASSIGNMENT');

CREATE TEMPORARY TABLE t04_catalog (
    code VARCHAR(120) COLLATE utf8mb4_0900_bin PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    description VARCHAR(500) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO t04_catalog (code, name, description) VALUES
    ('user:read', '用户查询', '分页查询全局用户列表，查看账户资料与启停状态。'),
    ('user:create', '创建账户', '创建普通用户账户并设置该账户的初始密码。'),
    ('user:update', '修改用户资料', '修改获准目标账户的显示资料和联系信息。'),
    ('user:disable', '停用账户', '停用获准的普通账户，使其失去登录和有效业务授权资格。'),
    ('user:restore', '恢复账户', '恢复已停用的普通账户，重新按当前角色关系判断其授权。'),
    ('user:reset-password', '管理员重置密码', '为获准的普通账户设置新密码，使旧会话失效。'),
    ('role:read', '角色查询', '查询全局角色列表、角色资料及其启停状态。'),
    ('role:create', '创建角色', '在全局作用域创建普通业务角色，初始不含权限。'),
    ('role:update', '修改角色资料', '修改普通业务角色的显示名称及用途说明。'),
    ('role:enable', '启用角色', '在授权边界内启用普通角色，使已有的有效绑定可参与权限判断。'),
    ('role:disable', '停用角色', '停用普通角色，保留配置关系并停止该角色的授权效果。'),
    ('permission:read', '查询权限目录', '查看应用已登记动作的编码、名称、状态及业务说明。'),
    ('role:permission:manage', '角色权限管理', '在委派规则允许的范围内，为普通角色绑定或解除动作权限。'),
    ('user:role:manage', '用户角色管理', '在委派规则允许的范围内，向目标账户授予或撤销普通角色。');

SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
INSERT INTO t04_assert SELECT 'INVALID_DEPLOYMENT_APPROVAL'
WHERE NOT COALESCE(
    @change_id REGEXP '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'
    AND CAST(@deployment_actor AS CHAR) REGEXP '^[1-9][0-9]{0,18}$'
    AND CAST(@deployment_actor AS DECIMAL(20,0)) <= 9223372036854775807
    AND CAST(@approved_first_id AS CHAR) REGEXP '^[1-9][0-9]{0,18}$'
    AND CAST(@approved_boot_actor AS CHAR) REGEXP '^[1-9][0-9]{0,18}$', FALSE);
INSERT INTO t04_assert SELECT 'WRONG_DATABASE_OR_INSTANCE'
WHERE NOT COALESCE(CAST(DATABASE() AS BINARY) = CAST(@approved_schema AS BINARY)
               AND CAST(@@server_uuid AS BINARY) = CAST(@approved_server_uuid AS BINARY), FALSE);

-- 与 Permission 现有写锁协作，防止同库两个初始化事务并行通过预检。
SET @locked_id = NULL, @actual_first_id = NULL;
SELECT id INTO @locked_id FROM permission_write_lock WHERE id=1 FOR UPDATE;
INSERT INTO t04_assert SELECT 'PERMISSION_LOCK_MISSING' WHERE @locked_id IS NULL;
-- 同时校验首账户、凭据存在及闭锁的开户主体；共享锁持有到提交，避免并发停用目标。
SELECT b.first_user_id INTO @actual_first_id
FROM user_bootstrap b
JOIN user_account a ON a.id=b.first_user_id
JOIN user_credential c ON c.user_id=a.id
WHERE b.id=1 AND b.closed_at IS NOT NULL AND b.closed_by=CAST(@approved_boot_actor AS DECIMAL(20,0))
  AND b.first_user_id=CAST(@approved_first_id AS DECIMAL(20,0)) AND b.first_user_id>0
  AND CAST(a.username AS BINARY)=CAST(@approved_username AS BINARY)
  AND a.status='NORMAL' AND a.eligibility_version>0
FOR SHARE;
INSERT INTO t04_assert SELECT 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH' WHERE @actual_first_id IS NULL;

-- 只有全新命名空间可写入。一致状态单独返回原因，部署方核对已有发布回执。
-- 校验角色、目录以及精确的权限和主体集合；即使客户只撤销一项授权，也保留现场。
SET @role_id = (SELECT id FROM permission_role WHERE scope_id=0 AND code='system-admin');
SELECT COUNT(*), COUNT(IF(d.enabled=1 AND CAST(d.name AS BINARY)=CAST(c.name AS BINARY)
                         AND CAST(d.description AS BINARY)=CAST(c.description AS BINARY), 1, NULL))
INTO @present_codes, @matching_codes
FROM t04_catalog c JOIN permission_definition d ON d.code=c.code;
SET @role_codes = (SELECT COUNT(*) FROM permission_role WHERE code='system-admin');
INSERT INTO t04_assert SELECT 'ALREADY_MATCHES_VERIFY_CHANGE_HISTORY'
WHERE @role_codes=1 AND @matching_codes=14
  AND EXISTS (SELECT 1 FROM permission_role WHERE id=@role_id AND enabled=1
              AND CAST(name AS BINARY)=CAST('系统管理员' AS BINARY) AND description IS NULL)
  AND (SELECT COUNT(*) FROM permission_role_permission WHERE scope_id=0 AND role_id=@role_id)=14
  AND (SELECT COUNT(*) FROM permission_role_permission b JOIN permission_definition d ON d.id=b.permission_id
       JOIN t04_catalog c ON c.code=d.code WHERE b.scope_id=0 AND b.role_id=@role_id)=14
  AND (SELECT COUNT(*) FROM permission_subject_role WHERE scope_id=0 AND role_id=@role_id)=1
  AND EXISTS (SELECT 1 FROM permission_subject_role WHERE scope_id=0 AND role_id=@role_id
              AND subject_id=@actual_first_id AND membership_id IS NULL AND tenant_version IS NULL);
INSERT INTO t04_assert SELECT 'EXISTING_PERMISSION_OR_ROLE_CONFLICT' WHERE @present_codes<>0 OR @role_codes<>0;

SET @changed_at=UTC_TIMESTAMP(6);
INSERT INTO permission_definition (code,name,description,enabled,create_time,create_by,update_time,update_by)
SELECT code,name,description,1,@changed_at,@deployment_actor,@changed_at,@deployment_actor FROM t04_catalog ORDER BY code;
INSERT INTO t04_assert SELECT 'INCOMPLETE_PERMISSION_CATALOG' WHERE ROW_COUNT()<>14;

INSERT INTO permission_role (scope_id,code,name,enabled,create_time,create_by,update_time,update_by)
VALUES (0,'system-admin','系统管理员',1,@changed_at,@deployment_actor,@changed_at,@deployment_actor);
SET @role_id = (SELECT id FROM permission_role WHERE scope_id=0 AND code='system-admin' AND enabled=1);
INSERT INTO t04_assert SELECT 'INCOMPLETE_SYSTEM_ROLE' WHERE @role_id IS NULL;

INSERT INTO permission_role_permission (scope_id,role_id,permission_id)
SELECT 0,@role_id,d.id FROM t04_catalog c JOIN permission_definition d ON d.code=c.code WHERE d.enabled=1;
INSERT INTO t04_assert SELECT 'INCOMPLETE_ADMIN_PERMISSIONS' WHERE ROW_COUNT()<>14;
INSERT INTO permission_subject_role
    (scope_id,subject_id,role_id,membership_id,tenant_version,create_time,create_by,update_time,update_by)
VALUES (0,@actual_first_id,@role_id,NULL,NULL,@changed_at,@deployment_actor,@changed_at,@deployment_actor);
INSERT INTO t04_assert SELECT 'INCOMPLETE_ADMIN_ASSIGNMENT' WHERE ROW_COUNT()<>1;
COMMIT;

SELECT @change_id AS change_id, CURRENT_USER() AS database_actor, @deployment_actor AS deployment_actor,
       DATABASE() AS target_schema, @actual_first_id AS first_user_id, @role_id AS system_role_id,
       @changed_at AS changed_at_utc, 'COMMITTED' AS deployment_result;
