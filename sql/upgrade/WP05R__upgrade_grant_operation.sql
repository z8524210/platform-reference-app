-- L3 WP05R。限已完成 WP05 的标准全局单管理员 28 项库。仅一次 DDL，停写窗口外不得执行。
-- 先按 WP05R.md 核实停写、备份、版本、旧调用处置及本次审批。新建专用连接，首错即关闭，禁止重连或强制继续。
-- 变量由部署方从受控批准记录和独立人员登记提供。脚本只能校验一致性，不能代替来源验证。
SET NAMES utf8mb4;
CREATE TEMPORARY TABLE wp05r_guard (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO wp05r_guard VALUES
    ('WP05R_target_or_session'), ('WP05R_approval'), ('WP05R_open_work'), ('WP05R_not_WP01'),
    ('WP05R_not_standard'), ('WP05R_permission_lock'), ('WP05R_catalog'), ('WP05R_system_role'), ('WP05R_wrong_scope'),
    ('WP05R_invalid_binding');

INSERT INTO wp05r_guard
SELECT 'WP05R_target_or_session'
WHERE DATABASE() IS NULL OR DATABASE() IN ('mysql','sys','information_schema','performance_schema')
   OR VERSION() NOT LIKE '8.4.%' OR @@autocommit <> 1 OR @@read_only <> 0 OR @@transaction_read_only <> 0
   OR @@foreign_key_checks <> 1 OR @@unique_checks <> 1
   OR NOT (FIND_IN_SET('STRICT_TRANS_TABLES', @@sql_mode) OR FIND_IN_SET('STRICT_ALL_TABLES', @@sql_mode))
   OR NOT (CAST(@wp05r_schema AS BINARY) <=> CAST(DATABASE() AS BINARY))
   OR NOT (CAST(@wp05r_instance AS BINARY) <=> CAST(@@server_uuid AS BINARY))
   OR NOT (CAST(@wp05r_database_actor AS BINARY) <=> CAST(CURRENT_USER() AS BINARY));

-- 不推断操作者身份。仅接受两处独立来源核对一致的规范十进制正 Long，拒绝溢出或隐式截断。
INSERT INTO wp05r_guard
SELECT 'WP05R_approval'
WHERE NOT REGEXP_LIKE(COALESCE(CAST(@wp05r_actor AS CHAR), ''), '^[1-9][0-9]{0,18}$')
   OR (CHAR_LENGTH(@wp05r_actor) = 19 AND CAST(@wp05r_actor AS BINARY) > '9223372036854775807')
   OR NOT (CAST(@wp05r_actor AS BINARY) <=> CAST(@wp05r_registry_actor AS BINARY))
   OR NOT REGEXP_LIKE(COALESCE(@wp05r_approval, ''), '^[a-zA-Z0-9._-]{1,80}$')
   OR NOT REGEXP_LIKE(COALESCE(@wp05r_batch, ''), '^[a-zA-Z0-9._-]{1,80}$')
   OR NOT REGEXP_LIKE(COALESCE(@wp05r_executor, ''), '^[a-zA-Z0-9._-]{1,80}$');

-- 包括脚本、集成及已停用的来源。数据库不能自行证明外部只写调用均已妥善处理。
INSERT INTO wp05r_guard
SELECT 'WP05R_open_work'
WHERE NOT REGEXP_LIKE(COALESCE(@wp05r_disposition, ''), '^[a-zA-Z0-9._-]{1,80}$')
   OR NOT (CAST(@wp05r_unresolved AS BINARY) <=> '0');

-- 必须是双范围库。核对事务引擎、关键列、约束与索引，防止定制写入副作用。
INSERT INTO wp05r_guard
SELECT 'WP05R_not_WP01'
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

-- DDL 隐式提交。保持所有原入口停写，不能依赖事务锁覆盖检查和建表之间的窗口。
INSERT INTO wp05r_guard
SELECT 'WP05R_not_standard'
WHERE (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE()) <> 26
   OR (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND engine = 'InnoDB'
       AND table_name IN ('user_account','user_credential','user_bootstrap','auth_session','auth_refresh_token',
        'auth_login_attempt','auth_audit','permission_definition','permission_role','permission_role_permission',
        'permission_subject_role','permission_write_lock','permission_audit','organization_unit','organization_write_lock',
        'organization_position','organization_assignment','organization_audit','audit_event','reference_permission_policy',
        'reference_permission_policy_audit','reference_grant_confirmation','reference_product','reference_warehouse',
        'reference_warehouse_scope','reference_warehouse_scope_item')) <> 26
   OR EXISTS (SELECT 1 FROM information_schema.triggers WHERE trigger_schema = DATABASE());


SET @wp05r_lock = NULL, @wp05r_system = NULL, @wp05r_first = NULL;
SELECT id INTO @wp05r_lock FROM permission_write_lock WHERE id = 1;
INSERT INTO wp05r_guard SELECT 'WP05R_permission_lock' WHERE @wp05r_lock IS NULL;

-- 停写复核完整集合。按各项原值保留客户调整，禁止用新装策略补正旧数据。
INSERT INTO wp05r_guard
SELECT 'WP05R_catalog'
WHERE (SELECT COUNT(*) FROM permission_definition) <> 28
   OR (SELECT COUNT(*) FROM reference_permission_policy) <> 28
   OR (SELECT COUNT(DISTINCT d.code)
       FROM permission_definition d JOIN reference_permission_policy p ON p.permission_code = d.code
       WHERE d.id > 0 AND p.delegable IN (0,1) AND p.additional_sensitive IN (0,1)
         AND ((d.enabled = 1 AND d.code IN (
           'user:read', 'user:directory:read', 'role:read', 'permission:read', 'product:read', 'warehouse:read', 'organization:read',
           'role:create', 'role:update', 'role:enable', 'role:disable', 'role:permission:manage','user:role:manage',
           'permission:status:manage','permission:policy:manage','organization:manage','warehouse:scope:manage'))
          OR (d.enabled IN (0,1) AND d.code IN (
           'user:create','user:update','user:disable','user:restore','user:reset-password',
           'product:create','product:update','product:status','warehouse:create','warehouse:update','warehouse:status')))) <> 28;

SELECT b.first_user_id, r.id INTO @wp05r_first, @wp05r_system
FROM user_bootstrap b
JOIN user_account a ON a.id = b.first_user_id AND a.status = 'NORMAL' AND a.eligibility_version > 0
JOIN user_credential c ON c.user_id = a.id
JOIN permission_subject_role sr ON sr.scope_id = 0 AND sr.subject_id = a.id
JOIN permission_role r ON r.id = sr.role_id AND r.scope_id = 0 AND r.code = 'system-admin' AND r.enabled = 1
JOIN reference_warehouse_scope s ON s.subject_id = a.id AND s.read_mode = 'ALL' AND s.write_mode = 'ALL'
WHERE b.id = 1 AND b.closed_at IS NOT NULL AND b.first_user_id > 0 AND b.closed_by > 0;
INSERT INTO wp05r_guard
SELECT 'WP05R_system_role'
WHERE @wp05r_first IS NULL OR @wp05r_system IS NULL OR @wp05r_system <= 0
   -- 首户与系统角色须双向唯一。首户持有的普通角色即使已停用，也会触及系统账户保护。
   OR (SELECT COUNT(*) FROM permission_subject_role WHERE subject_id = @wp05r_first) <> 1
   OR (SELECT COUNT(*) FROM permission_subject_role WHERE role_id = @wp05r_system) <> 1
   OR (SELECT COUNT(*) FROM permission_role_permission WHERE scope_id = 0 AND role_id = @wp05r_system) <> 28
   OR EXISTS (SELECT 1 FROM permission_definition d WHERE NOT EXISTS (
       SELECT 1 FROM permission_role_permission rp
       WHERE rp.scope_id = 0 AND rp.role_id = @wp05r_system AND rp.permission_id = d.id));

-- 核对包含停用账户的范围记录，防止带入孤儿、失配或半升级数据。维护集合必须在查看集合内。
INSERT INTO wp05r_guard
SELECT 'WP05R_wrong_scope'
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
INSERT INTO wp05r_guard
SELECT 'WP05R_invalid_binding'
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
          OR (rp.role_id <> @wp05r_system AND (p.delegable = 0 OR d.code IN (
              'role:create','role:update','role:enable','role:disable','role:permission:manage','user:role:manage',
              'permission:status:manage','permission:policy:manage','organization:manage','warehouse:scope:manage'))));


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
            OR (predecessor IS NOT NULL AND basis_hash IS NOT NULL AND reason='EMERGENCY' AND result='SEALED'))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin COMMENT='全局授权办理登记和唯一终态，未决与资源最近前序不得清除';

-- 仅表明 DDL 已执行。请换连接复核完整定义、空表、运行授权及原数据后再接入。
SELECT @wp05r_batch,@wp05r_approval,@wp05r_executor,@wp05r_disposition,@wp05r_actor,
       CURRENT_USER(),@@server_uuid,DATABASE(),'WP05R_TABLE_CREATED';
