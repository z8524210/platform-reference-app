-- L3 UX-R3 F025。仅在已备份和停写的标准 WP05R 库追加登记时名称、编码，不回填、不变更业务、时间和权限。
-- DBA 在 UXR3__review_grant_labels.sql 旧库预检通过的原连接执行一次，首错关闭，禁止强制继续或重连重试。
SET NAMES utf8mb4;
SET @uxr3_ready = NULL;
SELECT reason INTO @uxr3_ready FROM uxr3_review WHERE reason='WP05R_READY';
INSERT INTO uxr3_review SELECT 'UXR3_target_or_session'
WHERE @uxr3_ready IS NULL OR NOT (CAST(@uxr3_phase AS BINARY) <=> 'WP05R')
   OR NOT (CAST(@uxr3_schema AS BINARY) <=> CAST(DATABASE() AS BINARY))
   OR NOT (CAST(@uxr3_instance AS BINARY) <=> CAST(@@server_uuid AS BINARY))
   OR NOT (CAST(@uxr3_database_actor AS BINARY) <=> CAST(CURRENT_USER() AS BINARY));

-- 独立审核的批准人和执行人。未决数指定外部未核清的在途写入，不把有可靠登记的存量活动项当成失败。
INSERT INTO uxr3_review VALUES ('UXR3_approval'),('UXR3_open_work');
INSERT INTO uxr3_review SELECT 'UXR3_approval'
WHERE NOT REGEXP_LIKE(COALESCE(CAST(@uxr3_actor AS CHAR),''),'^[1-9][0-9]{0,18}$')
   OR (CHAR_LENGTH(@uxr3_actor)=19 AND CAST(@uxr3_actor AS BINARY)>'9223372036854775807')
   OR NOT (CAST(@uxr3_actor AS BINARY) <=> CAST(@uxr3_registry_actor AS BINARY))
   OR NOT REGEXP_LIKE(COALESCE(@uxr3_approval,''),'^[a-zA-Z0-9._-]{1,80}$')
   OR NOT REGEXP_LIKE(COALESCE(@uxr3_batch,''),'^[a-zA-Z0-9._-]{1,80}$')
   OR NOT REGEXP_LIKE(COALESCE(@uxr3_executor,''),'^[a-zA-Z0-9._-]{1,80}$');
INSERT INTO uxr3_review SELECT 'UXR3_open_work'
WHERE NOT REGEXP_LIKE(COALESCE(@uxr3_disposition,''),'^[a-zA-Z0-9._-]{1,80}$')
   OR NOT (CAST(@uxr3_unresolved AS BINARY) <=> '0');
INSERT INTO uxr3_review SELECT 'UXR3_ledger'
WHERE NOT EXISTS (SELECT 1 FROM reference_grant_operation
                  HAVING COUNT(*)=@uxr3_rows AND COUNT(active)=@uxr3_active
                     AND COUNT(claimed_at)=@uxr3_claimed AND COUNT(closed_at)=@uxr3_closed);

-- 一次 ALTER 原子增加列和约束。旧记录及终态均为空；新登记按资源留存完整配对，避免 CHECK 因 UNKNOWN 放行。
ALTER TABLE reference_grant_operation
    ADD COLUMN role_name VARCHAR(120) NULL COMMENT '首次登记时的角色名称，旧记录、终态及不涉及角色时为空',
    ADD COLUMN role_code VARCHAR(80) NULL COMMENT '首次登记时的角色编码，与角色名称同时留存或为空',
    ADD COLUMN permission_name VARCHAR(120) NULL COMMENT '首次登记时的权限名称，旧记录、终态及不涉及权限时为空',
    ADD COLUMN permission_code VARCHAR(120) NULL COMMENT '首次登记时的权限编码，与权限名称同时留存或为空',
    ADD CONSTRAINT ck_grant_labels CHECK (
        (role_name IS NULL AND role_code IS NULL AND permission_name IS NULL AND permission_code IS NULL)
        OR (slot='R'
            AND IF(family='PERMISSION_STATUS', role_name IS NULL AND role_code IS NULL,
                   COALESCE(TRIM(role_name),'')<>'' AND COALESCE(TRIM(role_code),'')<>'')
            AND IF(family IN ('SUBJECT_ROLE','ROLE_STATUS'), permission_name IS NULL AND permission_code IS NULL,
                   COALESCE(TRIM(permission_name),'')<>'' AND COALESCE(TRIM(permission_code),'')<>'')));

-- 此处 DDL 已提交。任何异常均维持停写，换新连接核实，不直接重试。
INSERT INTO uxr3_review SELECT 'UXR3_ledger'
WHERE NOT EXISTS (SELECT 1 FROM reference_grant_operation
                  HAVING COUNT(*)=@uxr3_rows AND COUNT(active)=@uxr3_active
                     AND COUNT(claimed_at)=@uxr3_claimed AND COUNT(closed_at)=@uxr3_closed
                     AND COUNT(role_name)+COUNT(role_code)+COUNT(permission_name)+COUNT(permission_code)=0);
SELECT @uxr3_batch,@uxr3_approval,@uxr3_executor,@uxr3_disposition,@uxr3_actor,
       CURRENT_USER(),@@server_uuid,DATABASE(),@uxr3_rows,'UXR3_LABELS_ADDED';
