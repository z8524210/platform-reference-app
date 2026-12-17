-- WP05R 仅在切换前的停写窗口由能核实完整授权与结构的 DBA 执行。重新提供独立审批的目标、身份与运行账号。
-- 首错即关，需同时比对 SHOW CREATE TABLE 全文及 SHOW GRANTS。不得在已开始受理的库重跑此空表判定。
SET NAMES utf8mb4;
CREATE TEMPORARY TABLE wp05r_review (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO wp05r_review VALUES
    ('WP05R_wrong_target'),('WP05R_table'),('WP05R_indexes'),('WP05R_privileges'),('WP05R_in_use');

INSERT INTO wp05r_review
SELECT 'WP05R_wrong_target'
WHERE DATABASE() IS NULL OR VERSION() NOT LIKE '8.4.%' OR @@autocommit <> 1 OR @@read_only <> 0
   OR NOT (CAST(@wp05r_schema AS BINARY) <=> CAST(DATABASE() AS BINARY))
   OR NOT (CAST(@wp05r_instance AS BINARY) <=> CAST(@@server_uuid AS BINARY))
   OR NOT (CAST(@wp05r_database_actor AS BINARY) <=> CAST(CURRENT_USER() AS BINARY))
   OR NOT REGEXP_LIKE(COALESCE(@wp05r_runtime_user,''),'^[0-9a-zA-Z_.-]{1,32}$')
   OR NOT REGEXP_LIKE(COALESCE(@wp05r_runtime_host,''),'^[0-9a-zA-Z%_.:-]{1,255}$');
SET @wp05r_grantee = CONCAT(QUOTE(@wp05r_runtime_user),'@',QUOTE(@wp05r_runtime_host));

INSERT INTO wp05r_review
SELECT 'WP05R_table'
WHERE (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND engine = 'InnoDB') <> 27
   OR EXISTS (SELECT 1 FROM information_schema.triggers WHERE trigger_schema = DATABASE())
   OR (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE()
       AND table_name = 'reference_grant_operation') <> 24
   OR (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE()
       AND table_name = 'reference_grant_operation' AND column_comment <> ''
       AND ((column_name = 'row_seq' AND column_type = 'bigint' AND extra = 'auto_increment')
         OR (column_name IN ('actor_id','key1','key2','scope_id') AND column_type = 'bigint' AND is_nullable = 'NO')
         OR (column_name IN ('operation_id','registration_key','predecessor') AND column_type = 'binary(16)')
         OR (column_name IN ('parameter_hash','confirmation_hash','basis_hash') AND column_type = 'binary(32)')
         OR (column_name IN ('created_at','claimed_at','closed_at') AND column_type = 'datetime(6)')
         OR (column_name = 'expected' AND column_type = 'tinyint' AND is_nullable = 'NO')
         OR (column_name = 'expires_at' AND column_type = 'datetime(6)' AND extra = 'STORED GENERATED')
         OR (column_name = 'active' AND column_type = 'tinyint' AND extra = 'STORED GENERATED')
         OR (column_name IN ('slot','protocol','action','family','confirmation_type','reason','result')
             AND data_type = 'varchar' AND collation_name = 'utf8mb4_0900_bin'))) <> 24
   OR (SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_schema = DATABASE()
       AND table_name = 'reference_grant_operation' AND constraint_type = 'CHECK' AND enforced = 'YES'
       AND constraint_name IN ('ck_grant_owner','ck_grant_direction','ck_grant_stage')) <> 3;

INSERT INTO wp05r_review
SELECT 'WP05R_indexes'
WHERE (SELECT COUNT(*) FROM (
    SELECT index_name,non_unique,GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols
    FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = 'reference_grant_operation'
      AND sub_part IS NULL AND is_visible = 'YES' AND index_type = 'BTREE'
    GROUP BY index_name,non_unique
) i WHERE (non_unique = 0 AND (index_name,cols) IN (
    ('PRIMARY','row_seq'),('uk_grant_slot','operation_id,slot'),
    ('uk_grant_registration','scope_id,actor_id,registration_key'),
    ('uk_grant_active','scope_id,family,key1,key2,active'),
    ('uk_grant_predecessor','scope_id,family,key1,key2,predecessor')))
 OR (non_unique = 1 AND (index_name,cols) IN (
    ('idx_grant_latest','scope_id,family,key1,key2,slot,row_seq'),
    ('idx_grant_recent','scope_id,actor_id,slot,active,created_at,row_seq'),
    ('idx_grant_expiry','active,expires_at')))) <> 8;

-- 检查该直接账号在本表的授权。额外角色、代理及通配库授权仍须按交付清单逐项核对。
INSERT INTO wp05r_review
SELECT 'WP05R_privileges'
WHERE EXISTS (SELECT 1 FROM information_schema.user_privileges
              WHERE CAST(grantee AS BINARY) = CAST(@wp05r_grantee AS BINARY) AND privilege_type <> 'USAGE')
   OR EXISTS (SELECT 1 FROM information_schema.schema_privileges
              WHERE CAST(grantee AS BINARY) = CAST(@wp05r_grantee AS BINARY) AND table_schema = DATABASE()
                AND (privilege_type <> 'LOCK TABLES' OR is_grantable <> 'NO'))
   -- 仅允许显式列权限。表级 SELECT 会额外开放协议、原因及处置依据，且随将来新增列扩大。
   OR EXISTS (SELECT 1 FROM information_schema.table_privileges WHERE CAST(grantee AS BINARY) = CAST(@wp05r_grantee AS BINARY)
       AND table_schema = DATABASE() AND table_name = 'reference_grant_operation')
   OR (SELECT COUNT(*) FROM information_schema.column_privileges WHERE CAST(grantee AS BINARY) = CAST(@wp05r_grantee AS BINARY)
       AND table_schema = DATABASE() AND table_name = 'reference_grant_operation') <> 41
   OR (SELECT COUNT(*) FROM information_schema.column_privileges WHERE CAST(grantee AS BINARY) = CAST(@wp05r_grantee AS BINARY)
       AND table_schema = DATABASE() AND table_name = 'reference_grant_operation' AND is_grantable = 'NO'
       AND ((privilege_type = 'SELECT' AND column_name IN (
              'row_seq','operation_id','slot','scope_id','family','key1','key2','actor_id','registration_key',
              'action','expected','confirmation_type','parameter_hash','confirmation_hash','predecessor','result',
              'created_at','claimed_at','closed_at','expires_at','active'))
         OR (privilege_type = 'UPDATE' AND column_name IN ('claimed_at','closed_at'))
         OR (privilege_type = 'INSERT' AND column_name IN (
              'operation_id','slot','scope_id','family','key1','key2','actor_id','registration_key','protocol',
              'action','expected','confirmation_type','parameter_hash','confirmation_hash','predecessor','result',
              'reason','basis_hash')))) <> 41;

INSERT INTO wp05r_review SELECT 'WP05R_in_use' WHERE EXISTS (SELECT 1 FROM reference_grant_operation);
SHOW CREATE TABLE reference_grant_operation;
SELECT CURRENT_USER(),@@server_uuid,DATABASE(),@wp05r_grantee,'WP05R_EMPTY_CHECKED';
