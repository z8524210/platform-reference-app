-- 参考应用初始授权。仅限 MySQL 8.4 新库建表并完成首次开户后，在启动应用前独占执行一次。
-- 同一部署主体按 docs/t04-deployment.md 核对目标库、首账户和空目录。专用连接禁止自动重连。
-- 首错立即停止并 ROLLBACK 或关闭连接，禁止继续提交。单条失败不保证整笔回滚。
SET NAMES utf8mb4;
START TRANSACTION;

-- 先锁定 Permission 写锁，再读取已闭合门闩、正常账户与凭据。未匹配时不沿用旧会话值。
SET @locked_id = NULL, @actual_first_id = NULL, @deployment_actor = NULL;
SELECT id INTO @locked_id FROM permission_write_lock WHERE id = 1 FOR UPDATE;
SELECT b.first_user_id, b.closed_by INTO @actual_first_id, @deployment_actor
FROM user_bootstrap b
JOIN user_account a ON a.id = b.first_user_id AND a.deleted = 0
JOIN user_credential c ON c.user_id = a.id AND c.deleted = 0
WHERE @locked_id IS NOT NULL AND b.id = 1 AND b.closed_at IS NOT NULL
  AND b.first_user_id > 0 AND b.closed_by > 0 AND a.status = 'NORMAL' AND a.eligibility_version > 0
FOR SHARE;

-- 按权限列表的展示顺序插入，全部默认启用。审计归属沿用首次开户的部署主体。
SET @changed_at = CURRENT_TIMESTAMP(6);
INSERT INTO permission_definition
    (code, name, description, enabled, create_time, create_by, update_time, update_by)
VALUES
    ('permission:read', '查询权限目录', '查看应用已登记动作的编码、名称、状态及业务说明。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('role:create', '创建角色', '在全局作用域创建普通业务角色，初始不含权限。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('role:disable', '停用角色', '停用普通角色，保留配置关系并停止该角色的授权效果。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('role:enable', '启用角色', '在授权边界内启用普通角色，使已有的有效绑定可参与权限判断。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('role:permission:manage', '角色权限管理', '在委派规则允许的范围内，为普通角色绑定或解除动作权限。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('role:read', '角色查询', '查询全局角色列表、角色资料及其启停状态。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('role:update', '修改角色资料', '修改普通业务角色的显示名称及用途说明。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:create', '创建账户', '创建普通用户账户并设置该账户的初始密码。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:disable', '停用账户', '停用获准的普通账户，使其失去登录和有效业务授权资格。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:directory:read', '查询全局账户目录', '检索全局账户的用户名、昵称、状态和编号，含停用及系统账户。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:read', '查看全局账户完整资料', '查看全局账户完整资料，含联系方式、旧分页列表和目录查询。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:reset-password', '管理员重置密码', '为获准的普通账户设置新密码，使旧会话失效。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:restore', '恢复账户', '恢复已停用的普通账户，重新按当前角色关系判断其授权。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:role:manage', '用户角色管理', '在委派规则允许的范围内，向目标账户授予或撤销普通角色。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('user:update', '修改用户资料', '修改获准目标账户的显示资料和联系信息。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('product:read', '商品查询', '分页查询商品及查看商品资料。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('product:create', '新增商品', '创建商品并确定编码和基本计量单位。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('product:update', '修改商品', '修改商品名称及说明。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('product:status', '商品启停', '启用或停用商品。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('warehouse:read', '仓库查询', '仅查询本人仓库范围内的资料。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('warehouse:create', '新增仓库', '具有全部仓库范围时可为有效组织创建仓库。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('warehouse:update', '修改仓库', '修改获准仓库的资料和组织归属。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('warehouse:status', '仓库启停', '启用或停用获准仓库，保留范围配置。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('organization:read', '组织查询', '查看组织树及节点资料。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('organization:manage', '组织管理', '新增、修改、移动和启停组织节点。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('warehouse:scope:manage', '仓库授权管理', '具有全仓范围的系统管理员可以配置其他普通账户的仓库范围。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('permission:status:manage', '权限状态管理', '全局启用或停用获准的普通业务写入功能。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor),
    ('permission:policy:manage', '权限策略管理', '调整普通角色可分配范围和账户保护。', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor);

-- 全局系统管理员。立即取得本次实际生成的角色标识。
INSERT INTO permission_role (scope_id, code, name, enabled, create_time, create_by, update_time, update_by)
VALUES (0, 'system-admin', '系统管理员', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor);
SET @role_id = LAST_INSERT_ID();

-- 只绑定本应用的 28 项权限，不包含同库的其他目录项。
INSERT INTO permission_role_permission (scope_id, role_id, permission_id)
SELECT 0, @role_id, id FROM permission_definition
WHERE code IN (
    'user:directory:read', 'user:read', 'role:read', 'permission:read',
    'user:create', 'user:update', 'user:disable', 'user:restore', 'user:reset-password',
    'product:read', 'product:create', 'product:update', 'product:status',
    'warehouse:read', 'warehouse:create', 'warehouse:update', 'warehouse:status',
    'organization:read', 'organization:manage', 'warehouse:scope:manage',
    'role:create', 'role:update', 'role:enable', 'role:disable',
    'role:permission:manage', 'user:role:manage', 'permission:status:manage', 'permission:policy:manage'
);

-- 仅授予真实首账户，全局关系没有租户资格。
INSERT INTO permission_subject_role
    (scope_id, subject_id, role_id, membership_id, tenant_version, create_time, create_by, update_time, update_by)
VALUES (0, @actual_first_id, @role_id, NULL, NULL, @changed_at, @deployment_actor, @changed_at, @deployment_actor);

-- 七项查询与十一项普通业务写入允许委派。仅完整读取默认附加敏感，强制保护仍由应用独立判定。
INSERT INTO reference_permission_policy
    (permission_code, delegable, additional_sensitive, create_time, create_by, update_time, update_by)
SELECT d.code, d.code IN (
           'user:directory:read', 'user:read', 'role:read', 'permission:read',
           'product:read', 'product:create', 'product:update', 'product:status',
           'warehouse:read', 'warehouse:create', 'warehouse:update', 'warehouse:status', 'organization:read',
           'user:create', 'user:update', 'user:disable', 'user:restore', 'user:reset-password'
       ), d.code = 'user:read', @changed_at, @deployment_actor, @changed_at, @deployment_actor
FROM permission_role_permission rp
JOIN permission_definition d ON d.id = rp.permission_id
WHERE rp.scope_id = 0 AND rp.role_id = @role_id;

-- 管理角色本身不产生仓库授权。保持实际首账户原有职责，显式授予全部查看及维护范围，不产生明细。
INSERT INTO reference_warehouse_scope
    (subject_id, read_mode, write_mode, version, create_time, create_by, update_time, update_by)
VALUES (@actual_first_id, 'ALL', 'ALL', 1, @changed_at, @deployment_actor, @changed_at, @deployment_actor);

COMMIT;

SELECT CURRENT_USER() AS database_actor, @deployment_actor AS deployment_actor,
       DATABASE() AS target_schema, @@server_uuid AS server_uuid, @actual_first_id AS first_user_id,
       @role_id AS system_role_id, @changed_at AS changed_at_local, 'COMMITTED' AS deployment_result;
