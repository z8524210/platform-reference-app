-- L3 UX-R3。DBA 按 UXR3.md 在停写窗口执行，首错关连接。核对原 WP05R、当前新装或增量后的结构和列授权。
-- 仅创建会话临时表。旧库预检通过后在同一连接执行增量，其他路径仅核对，不得执行增量。
SET NAMES utf8mb4;
CREATE TEMPORARY TABLE uxr3_review (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO uxr3_review VALUES
    ('UXR3_target_or_session'),('UXR3_table'),('UXR3_indexes'),('UXR3_privileges'),('UXR3_ledger');

INSERT INTO uxr3_review SELECT 'UXR3_target_or_session'
WHERE DATABASE() IS NULL OR DATABASE() IN ('mysql','sys','information_schema','performance_schema')
   OR VERSION() NOT LIKE '8.4.%' OR @@autocommit <> 1 OR @@read_only <> 0 OR @@transaction_read_only <> 0
   OR @@foreign_key_checks <> 1 OR @@unique_checks <> 1
   OR NOT (FIND_IN_SET('STRICT_TRANS_TABLES', @@sql_mode) OR FIND_IN_SET('STRICT_ALL_TABLES', @@sql_mode))
   OR NOT (CAST(@uxr3_schema AS BINARY) <=> CAST(DATABASE() AS BINARY))
   OR NOT (CAST(@uxr3_instance AS BINARY) <=> CAST(@@server_uuid AS BINARY))
   OR NOT (CAST(@uxr3_database_actor AS BINARY) <=> CAST(CURRENT_USER() AS BINARY))
   OR NOT REGEXP_LIKE(COALESCE(@uxr3_runtime_user,''),'^[0-9a-zA-Z_.-]{1,32}$')
   OR NOT REGEXP_LIKE(COALESCE(@uxr3_runtime_host,''),'^[0-9a-zA-Z%_.:-]{1,255}$')
   OR CAST(COALESCE(@uxr3_phase,'') AS BINARY) NOT IN ('WP05R','FRESH','UPGRADED');
SET @uxr3_grantee = CONCAT(QUOTE(@uxr3_runtime_user),'@',QUOTE(@uxr3_runtime_host));
SET @uxr3_extra = IF(@uxr3_phase='WP05R',0,4);

-- 检查旧表的全部列名及主要类型，逐列检查新增列的长度、可空性、排序及注释。另核完整 SHOW CREATE TABLE。
INSERT INTO uxr3_review SELECT 'UXR3_table'
WHERE (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()) <> 27
   OR (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND engine='InnoDB'
       AND table_name IN ('user_account','user_credential','user_bootstrap','auth_session','auth_refresh_token',
        'auth_login_attempt','auth_audit','permission_definition','permission_role','permission_role_permission',
        'permission_subject_role','permission_write_lock','permission_audit','organization_unit','organization_write_lock',
        'organization_position','organization_assignment','organization_audit','audit_event','reference_permission_policy',
        'reference_permission_policy_audit','reference_grant_confirmation','reference_product','reference_warehouse',
        'reference_warehouse_scope','reference_warehouse_scope_item','reference_grant_operation')) <> 27
   OR EXISTS (SELECT 1 FROM information_schema.triggers WHERE trigger_schema=DATABASE())
   OR NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation' AND table_collation='utf8mb4_0900_bin')
   OR (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation') <> 24 + @uxr3_extra
   OR (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation' AND column_comment <> ''
       AND ((column_name='row_seq' AND column_type='bigint' AND extra='auto_increment')
         OR (column_name IN ('actor_id','key1','key2','scope_id') AND column_type='bigint' AND is_nullable='NO')
         OR (column_name IN ('operation_id','registration_key','predecessor') AND column_type='binary(16)')
         OR (column_name IN ('parameter_hash','confirmation_hash','basis_hash') AND column_type='binary(32)')
         OR (column_name IN ('created_at','claimed_at','closed_at') AND column_type='datetime(6)')
         OR (column_name='expected' AND column_type='tinyint' AND is_nullable='NO')
         OR (column_name='expires_at' AND column_type='datetime(6)' AND extra='STORED GENERATED')
         OR (column_name='active' AND column_type='tinyint' AND extra='STORED GENERATED')
         OR (column_name IN ('slot','protocol','action','family','confirmation_type','reason','result')
             AND data_type='varchar' AND collation_name='utf8mb4_0900_bin'))) <> 24
   OR (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation' AND column_comment <> '' AND is_nullable='YES'
       AND column_default IS NULL AND extra='' AND collation_name='utf8mb4_0900_bin'
       AND ((column_name='role_code' AND column_type='varchar(80)')
         OR (column_name IN ('role_name','permission_name','permission_code') AND column_type='varchar(120)'))) <> @uxr3_extra
   OR (SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation' AND constraint_type='CHECK' AND enforced='YES'
       AND constraint_name IN ('ck_grant_owner','ck_grant_direction','ck_grant_stage')) <> 3
   OR (SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation' AND constraint_type='CHECK') <> IF(@uxr3_extra=0,3,4)
   OR (@uxr3_extra=4 AND NOT EXISTS (SELECT 1 FROM information_schema.table_constraints
       WHERE table_schema=DATABASE() AND table_name='reference_grant_operation' AND constraint_type='CHECK'
         AND constraint_name='ck_grant_labels' AND enforced='YES'));

INSERT INTO uxr3_review SELECT 'UXR3_indexes'
WHERE (SELECT COUNT(DISTINCT index_name) FROM information_schema.statistics WHERE table_schema=DATABASE()
       AND table_name='reference_grant_operation') <> 8
   OR (SELECT COUNT(*) FROM (
    SELECT index_name,non_unique,GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols
    FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name='reference_grant_operation'
      AND sub_part IS NULL AND is_visible='YES' AND index_type='BTREE'
    GROUP BY index_name,non_unique
) i WHERE (non_unique=0 AND (index_name,cols) IN (
    ('PRIMARY','row_seq'),('uk_grant_slot','operation_id,slot'),
    ('uk_grant_registration','scope_id,actor_id,registration_key'),
    ('uk_grant_active','scope_id,family,key1,key2,active'),
    ('uk_grant_predecessor','scope_id,family,key1,key2,predecessor')))
 OR (non_unique=1 AND (index_name,cols) IN (
    ('idx_grant_latest','scope_id,family,key1,key2,slot,row_seq'),
    ('idx_grant_recent','scope_id,actor_id,slot,active,created_at,row_seq'),
    ('idx_grant_expiry','active,expires_at')))) <> 8;

-- 只对库级授权解释模式。partial_revokes 关闭时，元数据中的转义符必须保留。
-- 同时核对覆盖本库的授权总数和原样库名模式，防止已有精确授权时遗漏额外的通配授权。
SET @uxr3_lock_schema = IF(@@GLOBAL.partial_revokes, DATABASE(),
    REPLACE(REPLACE(REPLACE(DATABASE(), CHAR(92), CONCAT(CHAR(92), CHAR(92))),
                    '_', CONCAT(CHAR(92), '_')), '%', CONCAT(CHAR(92), '%')));

-- 锁表限本库，旧列精确 21/18/2。新增四列只读和插入，其他库、角色和代理授权另查 SHOW GRANTS。
INSERT INTO uxr3_review SELECT 'UXR3_privileges'
WHERE EXISTS (SELECT 1 FROM information_schema.user_privileges
              WHERE CAST(grantee AS BINARY)=CAST(@uxr3_grantee AS BINARY) AND privilege_type<>'USAGE')
   OR (SELECT COUNT(*) FROM information_schema.schema_privileges
       WHERE CAST(grantee AS BINARY)=CAST(@uxr3_grantee AS BINARY)
         AND IF(@@GLOBAL.partial_revokes, CAST(table_schema AS BINARY)=CAST(DATABASE() AS BINARY),
                CAST(DATABASE() AS BINARY) LIKE CAST(table_schema AS BINARY) ESCAPE 0x5C)) <> 1
   OR NOT EXISTS (SELECT 1 FROM information_schema.schema_privileges
       WHERE CAST(grantee AS BINARY)=CAST(@uxr3_grantee AS BINARY)
         AND CAST(table_schema AS BINARY)=CAST(@uxr3_lock_schema AS BINARY)
         AND privilege_type='LOCK TABLES' AND is_grantable='NO')
   OR EXISTS (SELECT 1 FROM information_schema.table_privileges WHERE CAST(grantee AS BINARY)=CAST(@uxr3_grantee AS BINARY)
       AND table_schema=DATABASE() AND table_name='reference_grant_operation')
   OR (SELECT COUNT(*) FROM information_schema.column_privileges WHERE CAST(grantee AS BINARY)=CAST(@uxr3_grantee AS BINARY)
       AND table_schema=DATABASE() AND table_name='reference_grant_operation') <> 41 + 2 * @uxr3_extra
   OR (SELECT COUNT(*) FROM information_schema.column_privileges WHERE CAST(grantee AS BINARY)=CAST(@uxr3_grantee AS BINARY)
       AND table_schema=DATABASE() AND table_name='reference_grant_operation' AND is_grantable='NO'
       AND ((privilege_type='SELECT' AND column_name IN (
              'row_seq','operation_id','slot','scope_id','family','key1','key2','actor_id','registration_key',
              'action','expected','confirmation_type','parameter_hash','confirmation_hash','predecessor','result',
              'created_at','claimed_at','closed_at','expires_at','active'))
         OR (privilege_type='UPDATE' AND column_name IN ('claimed_at','closed_at'))
         OR (privilege_type='INSERT' AND column_name IN (
              'operation_id','slot','scope_id','family','key1','key2','actor_id','registration_key','protocol',
              'action','expected','confirmation_type','parameter_hash','confirmation_hash','predecessor','result',
              'reason','basis_hash'))
         OR (privilege_type IN ('SELECT','INSERT')
             AND column_name IN ('role_name','role_code','permission_name','permission_code')))) <> 41 + 2 * @uxr3_extra;

-- 新装首用前必须为空。存量按停写后的实数复核，不要求删除或终结待执行和已受理记录。
SELECT COUNT(*),COUNT(active),COUNT(claimed_at),COUNT(closed_at)
INTO @uxr3_rows,@uxr3_active,@uxr3_claimed,@uxr3_closed FROM reference_grant_operation;
INSERT INTO uxr3_review SELECT 'UXR3_ledger'
WHERE IF(@uxr3_phase='FRESH', @uxr3_rows<>0,
         NOT (CAST(@uxr3_ledger_rows AS BINARY) <=> CAST(@uxr3_rows AS BINARY)));
SHOW CREATE TABLE reference_grant_operation;
INSERT INTO uxr3_review SELECT 'WP05R_READY' WHERE @uxr3_phase='WP05R';
SELECT CURRENT_USER(),@@server_uuid,DATABASE(),@uxr3_grantee,@uxr3_rows,@uxr3_active,@uxr3_claimed,@uxr3_closed,
       CONCAT('UXR3_',@uxr3_phase,'_CHECKED');
