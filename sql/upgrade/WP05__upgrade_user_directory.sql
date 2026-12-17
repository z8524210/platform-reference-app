-- L3 WP05，适用于已完成 WP01 双范围升级的标准 27 项库。只新增目录定义、系统绑定和独立策略。
-- 先按 README 核实停写、备份、版本、旧调用处置及本次审批。新建专用连接，首错即关闭，禁止重连或强制继续。
-- 变量由部署方从受控批准记录和独立人员登记提供。脚本只能校验一致性，不能代替来源验证。
SET NAMES utf8mb4;
CREATE TEMPORARY TABLE wp05_guard (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO wp05_guard VALUES
    ('WP05_target_or_session'), ('WP05_approval'), ('WP05_open_work'), ('WP05_not_WP01'),
    ('WP05_permission_lock'), ('WP05_catalog'), ('WP05_system_role'), ('WP05_wrong_scope'),
    ('WP05_invalid_binding'), ('WP05_definition'), ('WP05_binding'), ('WP05_policy'), ('WP05_invalid_result');

INSERT INTO wp05_guard
SELECT 'WP05_target_or_session'
WHERE DATABASE() IS NULL OR DATABASE() IN ('mysql','sys','information_schema','performance_schema')
   OR VERSION() NOT LIKE '8.4.%' OR @@autocommit <> 1 OR @@read_only <> 0 OR @@transaction_read_only <> 0
   OR @@foreign_key_checks <> 1 OR @@unique_checks <> 1
   OR NOT (FIND_IN_SET('STRICT_TRANS_TABLES', @@sql_mode) OR FIND_IN_SET('STRICT_ALL_TABLES', @@sql_mode))
   OR NOT (CAST(@wp05_schema AS BINARY) <=> CAST(DATABASE() AS BINARY))
   OR NOT (CAST(@wp05_instance AS BINARY) <=> CAST(@@server_uuid AS BINARY))
   OR NOT (CAST(@wp05_database_actor AS BINARY) <=> CAST(CURRENT_USER() AS BINARY));

-- 不推断操作者身份。仅接受两处独立来源核对一致的规范十进制正 Long，拒绝溢出或隐式截断。
INSERT INTO wp05_guard
SELECT 'WP05_approval'
WHERE NOT REGEXP_LIKE(COALESCE(CAST(@wp05_actor AS CHAR), ''), '^[1-9][0-9]{0,18}$')
   OR (CHAR_LENGTH(@wp05_actor) = 19 AND CAST(@wp05_actor AS BINARY) > '9223372036854775807')
   OR NOT (CAST(@wp05_actor AS BINARY) <=> CAST(@wp05_registry_actor AS BINARY))
   OR NOT REGEXP_LIKE(COALESCE(@wp05_approval, ''), '^[a-zA-Z0-9._-]{1,80}$')
   OR NOT REGEXP_LIKE(COALESCE(@wp05_batch, ''), '^[a-zA-Z0-9._-]{1,80}$')
   OR NOT REGEXP_LIKE(COALESCE(@wp05_executor, ''), '^[a-zA-Z0-9._-]{1,80}$');

-- 包括脚本、集成及已停用的来源。数据库不能自行证明外部只写调用均已妥善处理。
INSERT INTO wp05_guard
SELECT 'WP05_open_work'
WHERE NOT REGEXP_LIKE(COALESCE(@wp05_disposition, ''), '^[a-zA-Z0-9._-]{1,80}$')
   OR NOT (CAST(@wp05_unresolved AS BINARY) <=> '0');

-- 必须是双范围库。核对事务引擎、关键列、约束与索引，防止定制写入副作用。
INSERT INTO wp05_guard
SELECT 'WP05_not_WP01'
WHERE (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE()
       AND table_name IN ('permission_definition','permission_role','permission_role_permission',
           'permission_subject_role','permission_write_lock','reference_permission_policy',
           'user_bootstrap','user_account','user_credential','reference_warehouse_scope',
           'reference_warehouse_scope_item','reference_warehouse') AND engine = 'InnoDB') <> 12
   OR EXISTS (SELECT 1 FROM information_schema.triggers WHERE trigger_schema = DATABASE()
       AND event_object_table IN ('permission_definition','permission_role_permission','reference_permission_policy'))
   OR (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE()
       AND ((table_name = 'reference_warehouse_scope' AND column_name IN ('read_mode','write_mode')
                  AND collation_name = 'utf8mb4_0900_bin')
            OR (table_name = 'reference_warehouse_scope_item' AND column_name = 'can_write' AND column_type = 'tinyint')
            OR (table_name = 'permission_definition' AND column_name = 'code' AND collation_name = 'utf8mb4_0900_bin')
            OR (table_name = 'reference_permission_policy' AND column_name = 'permission_code'
                  AND collation_name = 'utf8mb4_0900_bin'))) <> 5
   OR (SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_schema = DATABASE()
       AND constraint_type = 'CHECK' AND enforced = 'YES'
       AND ((table_name = 'reference_permission_policy' AND constraint_name IN ('ck_reference_policy_flags','ck_reference_policy_actor'))
         OR (table_name = 'reference_warehouse_scope' AND constraint_name IN ('ck_reference_scope_modes','ck_reference_scope_identity'))
         OR (table_name = 'reference_warehouse_scope_item' AND constraint_name = 'ck_reference_scope_item_write')
         OR (table_name = 'permission_definition' AND constraint_name IN ('ck_permission_definition_enabled','ck_permission_definition_audit')))) <> 7
   OR (SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema = DATABASE()
       AND non_unique = 0 AND sub_part IS NULL AND is_visible = 'YES'
       AND ((table_name = 'permission_definition' AND index_name = 'uk_permission_definition_code' AND column_name = 'code')
         OR (table_name = 'reference_permission_policy' AND index_name = 'PRIMARY' AND column_name = 'permission_code')
         OR (table_name = 'permission_role_permission' AND index_name = 'PRIMARY'
             AND column_name IN ('scope_id','role_id','permission_id')))) <> 5;

START TRANSACTION;
SET @wp05_lock = NULL, @wp05_system = NULL, @wp05_first = NULL;
SELECT id INTO @wp05_lock FROM permission_write_lock WHERE id = 1 FOR UPDATE;
INSERT INTO wp05_guard SELECT 'WP05_permission_lock' WHERE @wp05_lock IS NULL;

-- 持锁复核完整集合。按各项原值保留客户调整，禁止用新装策略补正旧数据。
INSERT INTO wp05_guard
SELECT 'WP05_catalog'
WHERE (SELECT COUNT(*) FROM permission_definition) <> 27
   OR (SELECT COUNT(*) FROM reference_permission_policy) <> 27
   OR (SELECT COUNT(DISTINCT d.code)
       FROM permission_definition d JOIN reference_permission_policy p ON p.permission_code = d.code
       WHERE d.id > 0 AND p.delegable IN (0,1) AND p.additional_sensitive IN (0,1)
         AND d.name <> '查询全局账户目录'
         AND ((d.enabled = 1 AND d.code IN (
           'user:read', 'role:read', 'permission:read', 'product:read', 'warehouse:read', 'organization:read',
           'role:create', 'role:update', 'role:enable', 'role:disable', 'role:permission:manage','user:role:manage',
           'permission:status:manage','permission:policy:manage','organization:manage','warehouse:scope:manage'))
          OR (d.enabled IN (0,1) AND d.code IN (
           'user:create','user:update','user:disable','user:restore','user:reset-password',
           'product:create','product:update','product:status','warehouse:create','warehouse:update','warehouse:status')))) <> 27;

SELECT b.first_user_id, r.id INTO @wp05_first, @wp05_system
FROM user_bootstrap b
JOIN user_account a ON a.id = b.first_user_id AND a.status = 'NORMAL' AND a.eligibility_version > 0
JOIN user_credential c ON c.user_id = a.id
JOIN permission_subject_role sr ON sr.scope_id = 0 AND sr.subject_id = a.id
JOIN permission_role r ON r.id = sr.role_id AND r.scope_id = 0 AND r.code = 'system-admin' AND r.enabled = 1
JOIN reference_warehouse_scope s ON s.subject_id = a.id AND s.read_mode = 'ALL' AND s.write_mode = 'ALL'
WHERE b.id = 1 AND b.closed_at IS NOT NULL AND b.first_user_id > 0 AND b.closed_by > 0;
INSERT INTO wp05_guard
SELECT 'WP05_system_role'
WHERE @wp05_first IS NULL OR @wp05_system IS NULL OR @wp05_system <= 0
   -- 首户与系统角色须双向唯一。首户持有的普通角色即使已停用，也会触及系统账户保护。
   OR (SELECT COUNT(*) FROM permission_subject_role WHERE subject_id = @wp05_first) <> 1
   OR (SELECT COUNT(*) FROM permission_subject_role WHERE role_id = @wp05_system) <> 1
   OR (SELECT COUNT(*) FROM permission_role_permission WHERE scope_id = 0 AND role_id = @wp05_system) <> 27
   OR EXISTS (SELECT 1 FROM permission_definition d WHERE NOT EXISTS (
       SELECT 1 FROM permission_role_permission rp
       WHERE rp.scope_id = 0 AND rp.role_id = @wp05_system AND rp.permission_id = d.id));

-- 核对包含停用账户的范围记录，防止带入孤儿、失配或半升级数据。维护集合必须在查看集合内。
INSERT INTO wp05_guard
SELECT 'WP05_wrong_scope'
WHERE EXISTS (
    SELECT 1 FROM reference_warehouse_scope s
    LEFT JOIN user_account u ON u.id = s.subject_id
    LEFT JOIN reference_warehouse_scope_item i ON i.subject_id = s.subject_id
    GROUP BY s.subject_id, s.version, s.read_mode, s.write_mode, u.id
    HAVING u.id IS NULL OR s.version <= 0
        OR s.read_mode NOT IN ('NONE','SPECIFIED','ALL') OR s.write_mode NOT IN ('NONE','SPECIFIED','ALL')
        OR (s.write_mode = 'ALL' AND s.read_mode <> 'ALL')
        OR (s.read_mode = 'SPECIFIED' AND COUNT(i.warehouse_id) NOT BETWEEN 1 AND 100)
        OR (s.read_mode <> 'SPECIFIED' AND COUNT(i.warehouse_id) <> COALESCE(SUM(i.can_write),0))
        OR (s.read_mode = 'NONE' AND COUNT(i.warehouse_id) <> 0)
        OR (s.write_mode = 'SPECIFIED' AND COALESCE(SUM(i.can_write),0) NOT BETWEEN 1 AND 100)
        OR (s.write_mode <> 'SPECIFIED' AND COALESCE(SUM(i.can_write),0) <> 0))
   OR EXISTS (SELECT 1 FROM reference_warehouse_scope_item i
       LEFT JOIN reference_warehouse_scope s ON s.subject_id = i.subject_id
       LEFT JOIN reference_warehouse w ON w.id = i.warehouse_id
       WHERE s.subject_id IS NULL OR w.id IS NULL OR i.can_write NOT IN (0,1));

-- 仅支持 L3 全局关系。核对所有普通绑定，停用角色、停用动作和强制不可委派项均不可略过。
INSERT INTO wp05_guard
SELECT 'WP05_invalid_binding'
WHERE EXISTS (SELECT 1 FROM permission_role WHERE scope_id <> 0 OR id <= 0)
   OR EXISTS (SELECT 1 FROM permission_subject_role sr
       LEFT JOIN user_account u ON sr.subject_id = u.id
       LEFT JOIN permission_role r ON sr.role_id = r.id
       WHERE sr.scope_id <> 0 OR u.id IS NULL OR r.id IS NULL OR sr.membership_id IS NOT NULL OR sr.tenant_version IS NOT NULL)
   OR EXISTS (SELECT 1 FROM permission_role_permission rp
       LEFT JOIN permission_role r ON r.id = rp.role_id
       LEFT JOIN permission_definition d ON d.id = rp.permission_id
       LEFT JOIN reference_permission_policy p ON p.permission_code = d.code
       WHERE rp.scope_id <> 0 OR r.id IS NULL OR d.id IS NULL OR p.permission_code IS NULL
          OR (rp.role_id <> @wp05_system AND (p.delegable = 0 OR d.code IN (
              'role:create','role:update','role:enable','role:disable','role:permission:manage','user:role:manage',
              'permission:status:manage','permission:policy:manage','organization:manage','warehouse:scope:manage'))));

-- 只复制一次，不沿用开户主体，不更新现有记录。逐条检查影响行数，提交前复核新增关系及两项策略。
SELECT delegable, additional_sensitive INTO @wp05_grant, @wp05_protect
FROM reference_permission_policy WHERE permission_code = 'user:read' FOR UPDATE;
SET @wp05_time = CURRENT_TIMESTAMP(6);
INSERT INTO permission_definition (code, name, description, enabled, create_time, create_by, update_time, update_by)
VALUES ('user:directory:read', '查询全局账户目录', '检索全局账户的用户名、昵称、状态和编号，含停用及系统账户。',
        1, @wp05_time, @wp05_actor, @wp05_time, @wp05_actor);
SET @wp05_id = LAST_INSERT_ID(), @wp05_count = ROW_COUNT();
INSERT INTO wp05_guard SELECT 'WP05_definition' WHERE @wp05_count <> 1 OR @wp05_id <= 0;

INSERT INTO permission_role_permission (scope_id, role_id, permission_id) VALUES (0, @wp05_system, @wp05_id);
SET @wp05_count = ROW_COUNT();
INSERT INTO wp05_guard SELECT 'WP05_binding' WHERE @wp05_count <> 1;

INSERT INTO reference_permission_policy (permission_code, delegable, additional_sensitive, create_time, create_by, update_time, update_by)
VALUES ('user:directory:read', @wp05_grant, @wp05_protect, @wp05_time, @wp05_actor, @wp05_time, @wp05_actor);
SET @wp05_count = ROW_COUNT();
INSERT INTO wp05_guard SELECT 'WP05_policy' WHERE @wp05_count <> 1;

INSERT INTO wp05_guard
SELECT 'WP05_invalid_result'
WHERE (SELECT COUNT(*) FROM permission_definition) <> 28
   OR (SELECT COUNT(*) FROM reference_permission_policy) <> 28
   OR (SELECT COUNT(*) FROM permission_role_permission WHERE permission_id = @wp05_id) <> 1
   OR NOT EXISTS (
       SELECT 1 FROM permission_definition d
       JOIN permission_role_permission rp ON rp.scope_id = 0 AND rp.role_id = @wp05_system AND rp.permission_id = d.id
       JOIN reference_permission_policy p ON p.permission_code = d.code
       WHERE d.code = 'user:directory:read' AND d.id = @wp05_id AND d.enabled = 1
         AND p.delegable = @wp05_grant AND p.additional_sensitive = @wp05_protect
         AND p.create_by = @wp05_actor AND p.update_by = @wp05_actor
         AND d.create_by = @wp05_actor AND d.update_by = @wp05_actor
         AND d.create_time = @wp05_time AND d.update_time = @wp05_time
         AND p.create_time = @wp05_time AND p.update_time = @wp05_time);
COMMIT;

SELECT @wp05_batch AS batch_id, @wp05_approval AS approval_id, @wp05_executor AS executor_reference,
       @wp05_disposition AS disposition_reference, @wp05_actor AS deployment_actor, CURRENT_USER() AS database_actor,
       @@server_uuid AS server_uuid, DATABASE() AS target_schema, @wp05_time AS changed_at_local,
       @wp05_first AS first_user_id, @wp05_system AS system_role_id, @wp05_id AS directory_id,
       @wp05_grant AS delegable, @wp05_protect AS additional_sensitive, 'WP05_COMMITTED' AS deployment_result;
