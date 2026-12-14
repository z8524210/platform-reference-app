-- L3 WP01，只升级已完成 T05 初始化的 MySQL 8.4 单范围库。新装禁止执行。
-- 先按 README.md 停写、核对资格、备份试恢复并撤销旧 mode 列的运行 UPDATE。
-- 由 DBA 在专用连接预置获准的 @wp01_database 和 @wp01_server_uuid。禁用自动重连和遇错继续。
-- DDL 分段提交。首错停止、关闭连接并保留现场，严禁从头重跑或依赖事务回滚 DDL。
SET NAMES utf8mb4;

-- 使用会话临时表的唯一键中止不满足条件的批处理。重复键名指示失败步骤。
CREATE TEMPORARY TABLE wp01_guard (reason VARCHAR(64) PRIMARY KEY) ENGINE=InnoDB;
INSERT INTO wp01_guard VALUES
    ('WP01_target_or_session'), ('WP01_not_T05_columns'), ('WP01_not_T05_constraints'),
    ('WP01_invalid_source'), ('WP01_bad_first_account'), ('WP01_incomplete_copy'), ('WP01_invalid_result');

INSERT INTO wp01_guard
SELECT 'WP01_target_or_session'
WHERE NOT (CAST(DATABASE() AS BINARY) <=> CAST(@wp01_database AS BINARY))
   OR NOT (@@server_uuid <=> @wp01_server_uuid)
   OR VERSION() NOT LIKE '8.4.%' OR @@autocommit <> 1
   OR @@read_only <> 0 OR @@transaction_read_only <> 0 OR @@sql_safe_updates <> 0
   OR @@foreign_key_checks <> 1 OR @@unique_checks <> 1
   OR NOT (FIND_IN_SET('STRICT_TRANS_TABLES', @@sql_mode) OR FIND_IN_SET('STRICT_ALL_TABLES', @@sql_mode));

-- 核对两张原表列、顺序、类型、非空和模式排序规则，拒绝新库、已升级库或半成品。
INSERT INTO wp01_guard
SELECT 'WP01_not_T05_columns'
FROM information_schema.columns
WHERE table_schema = DATABASE() AND table_name IN ('reference_warehouse_scope','reference_warehouse_scope_item')
HAVING COUNT(*) <> 9 OR SUM(is_nullable <> 'NO' OR column_default IS NOT NULL OR extra <> '') <> 0
    OR SUM(column_name = 'mode' AND collation_name = 'utf8mb4_0900_bin') <> 1
    OR GROUP_CONCAT(CONCAT(column_name, ':', column_type) ORDER BY table_name, ordinal_position) <>
       CONCAT('subject_id:bigint,mode:varchar(12),version:bigint,create_time:datetime(6),create_by:bigint,',
              'update_time:datetime(6),update_by:bigint,subject_id:bigint,warehouse_id:bigint');

INSERT INTO wp01_guard
SELECT 'WP01_not_T05_constraints'
WHERE (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE()
       AND table_name IN ('reference_warehouse_scope','reference_warehouse_scope_item','reference_warehouse')
       AND engine = 'InnoDB') <> 3
   OR EXISTS (SELECT 1 FROM information_schema.triggers WHERE trigger_schema = DATABASE()
       AND event_object_table IN ('reference_warehouse_scope','reference_warehouse_scope_item'))
   OR (SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_schema = DATABASE()
       AND table_name = 'reference_warehouse_scope' AND constraint_type = 'CHECK' AND enforced = 'YES'
       AND constraint_name IN ('ck_reference_scope_mode','ck_reference_scope_identity')) <> 2
   OR NOT ((SELECT GROUP_CONCAT(CONCAT(index_name, ':', column_name) ORDER BY table_name, index_name, seq_in_index)
       FROM information_schema.statistics WHERE table_schema = DATABASE()
       AND table_name IN ('reference_warehouse_scope','reference_warehouse_scope_item')) <=>
       'PRIMARY:subject_id,idx_reference_scope_warehouse:warehouse_id,PRIMARY:subject_id,PRIMARY:warehouse_id')
   OR EXISTS (SELECT 1 FROM information_schema.statistics WHERE table_schema = DATABASE()
       AND table_name IN ('reference_warehouse_scope','reference_warehouse_scope_item')
       AND (index_type <> 'BTREE' OR is_visible <> 'YES' OR non_unique <> (index_name <> 'PRIMARY')))
   OR (SELECT COUNT(*) FROM information_schema.referential_constraints WHERE constraint_schema = DATABASE()
       AND table_name = 'reference_warehouse_scope_item' AND delete_rule IN ('RESTRICT','NO ACTION')
       AND update_rule IN ('RESTRICT','NO ACTION')) <> 2
   OR (SELECT COUNT(*) FROM information_schema.key_column_usage WHERE table_schema = DATABASE()
       AND table_name = 'reference_warehouse_scope_item' AND referenced_table_schema = DATABASE()
       AND ((constraint_name = 'fk_reference_scope_subject' AND column_name = 'subject_id'
             AND referenced_table_name = 'reference_warehouse_scope' AND referenced_column_name = 'subject_id')
         OR (constraint_name = 'fk_reference_scope_warehouse' AND column_name = 'warehouse_id'
             AND referenced_table_name = 'reference_warehouse' AND referenced_column_name = 'id'))) <> 2;

-- 适用于已有标准初始化的 T05。部署检查仅确认首户和主体存在，不读取凭据，不修改平台数据。
INSERT INTO wp01_guard
SELECT 'WP01_bad_first_account'
WHERE (SELECT COUNT(*) FROM user_bootstrap b
       JOIN user_account a ON a.id = b.first_user_id
       JOIN permission_subject_role sr ON sr.subject_id = a.id AND sr.scope_id = 0
       JOIN permission_role r ON r.id = sr.role_id AND r.scope_id = 0 AND r.code = 'system-admin'
       JOIN reference_warehouse_scope s ON s.subject_id = a.id
       WHERE b.id = 1 AND b.closed_at IS NOT NULL AND a.status = 'NORMAL' AND r.enabled = 1 AND s.mode = 'ALL') <> 1;

-- 原明细必须可无损转为查看和维护同一集合。版本预留一次升级和后续变更空间。
INSERT INTO wp01_guard
SELECT 'WP01_invalid_source'
WHERE EXISTS (
    SELECT 1 FROM reference_warehouse_scope s
    LEFT JOIN user_account u ON u.id = s.subject_id
    LEFT JOIN reference_warehouse_scope_item i ON i.subject_id = s.subject_id
    GROUP BY s.subject_id, s.mode, s.version, s.create_by, s.update_by, u.id
    HAVING u.id IS NULL OR s.subject_id <= 0 OR s.create_by <= 0 OR s.update_by <= 0
        OR s.version <= 0 OR s.version >= 9223372036854775806
        OR s.mode NOT IN ('NONE','SPECIFIED','ALL')
        OR (s.mode = 'SPECIFIED' AND COUNT(i.warehouse_id) NOT BETWEEN 1 AND 100)
        OR (s.mode <> 'SPECIFIED' AND COUNT(i.warehouse_id) <> 0))
   OR EXISTS (
    SELECT 1 FROM reference_warehouse_scope_item i
    LEFT JOIN reference_warehouse_scope s ON s.subject_id = i.subject_id
    LEFT JOIN reference_warehouse w ON w.id = i.warehouse_id
    WHERE s.subject_id IS NULL OR w.id IS NULL OR i.warehouse_id <= 0);

-- 留存本连接内的原始事实，逐条比较迁移结果。临时数据不能替代停机备份。
CREATE TEMPORARY TABLE wp01_original_scope (PRIMARY KEY (subject_id)) ENGINE=InnoDB
    AS SELECT * FROM reference_warehouse_scope;
CREATE TEMPORARY TABLE wp01_original_item (PRIMARY KEY (subject_id, warehouse_id)) ENGINE=InnoDB
    AS SELECT * FROM reference_warehouse_scope_item;
SET @wp01_subjects = (SELECT COUNT(*) FROM wp01_original_scope);
SET @wp01_items = (SELECT COUNT(*) FROM wp01_original_item);
SELECT DATABASE() AS target_schema, @@server_uuid AS server_uuid, CURRENT_USER() AS database_actor,
       @wp01_subjects AS original_subjects, @wp01_items AS original_items, 'T05_CHECKED' AS stage;

-- 结构阶段一。新字段暂时可空，半成品库不得启动任一版本的应用。
ALTER TABLE reference_warehouse_scope DROP CHECK ck_reference_scope_mode;
ALTER TABLE reference_warehouse_scope
    CHANGE COLUMN mode read_mode VARCHAR(12) COLLATE utf8mb4_0900_bin NOT NULL
        COMMENT '查看范围，NONE 无、SPECIFIED 指定、ALL 含未来仓库',
    ADD COLUMN write_mode VARCHAR(12) COLLATE utf8mb4_0900_bin NULL AFTER read_mode,
    MODIFY COLUMN version BIGINT NOT NULL COMMENT '首次写入为 1，任一范围实际变更、撤销或模型升级时统一递增',
    COMMENT='用户仓库查看和维护范围及统一版本';
ALTER TABLE reference_warehouse_scope_item ADD COLUMN can_write TINYINT NULL;

-- 仅改变资源表达和版本，保留业务操作者及实际业务变更时间。升级人、时间由部署记录追溯。
START TRANSACTION;
UPDATE reference_warehouse_scope SET write_mode = read_mode, version = version + 1 WHERE write_mode IS NULL;
SET @wp01_subjects_changed = ROW_COUNT();
UPDATE reference_warehouse_scope_item SET can_write = 1 WHERE can_write IS NULL;
SET @wp01_items_changed = ROW_COUNT();
INSERT INTO wp01_guard
SELECT 'WP01_incomplete_copy'
WHERE @wp01_subjects_changed <> @wp01_subjects OR @wp01_items_changed <> @wp01_items;
COMMIT;

-- 结构阶段二。类型、排序、非空、注释和约束与 V001 同步，原主键、索引及两条外键保留。
ALTER TABLE reference_warehouse_scope
    MODIFY COLUMN write_mode VARCHAR(12) COLLATE utf8mb4_0900_bin NOT NULL
        COMMENT '维护范围，NONE 无、SPECIFIED 指定、ALL 含未来仓库',
    ADD CONSTRAINT ck_reference_scope_modes CHECK (
        (read_mode = 'NONE' AND write_mode = 'NONE')
        OR (read_mode = 'SPECIFIED' AND write_mode IN ('NONE','SPECIFIED'))
        OR (read_mode = 'ALL' AND write_mode IN ('NONE','SPECIFIED','ALL')));
ALTER TABLE reference_warehouse_scope_item
    MODIFY COLUMN can_write TINYINT NOT NULL COMMENT '0 仅在查看范围内，1 同时在维护范围内，具体动作另行授权',
    ADD CONSTRAINT ck_reference_scope_item_write CHECK (can_write IN (0,1));

INSERT INTO wp01_guard
SELECT 'WP01_invalid_result'
WHERE (SELECT COUNT(*) FROM reference_warehouse_scope) <> @wp01_subjects
   OR (SELECT COUNT(*) FROM reference_warehouse_scope_item) <> @wp01_items
   OR EXISTS (
       SELECT 1 FROM wp01_original_scope o
       LEFT JOIN reference_warehouse_scope s ON s.subject_id = o.subject_id
       WHERE s.subject_id IS NULL OR s.read_mode <> o.mode OR s.write_mode <> o.mode OR s.version <> o.version + 1
          OR s.create_by <> o.create_by OR s.create_time <> o.create_time
          OR s.update_by <> o.update_by OR s.update_time <> o.update_time)
   OR EXISTS (
       SELECT 1 FROM wp01_original_item o
       LEFT JOIN reference_warehouse_scope_item i ON i.subject_id = o.subject_id AND i.warehouse_id = o.warehouse_id
       WHERE i.subject_id IS NULL OR i.can_write <> 1);

SELECT DATABASE() AS target_schema, @@server_uuid AS server_uuid, CURRENT_USER() AS database_actor,
       @wp01_subjects AS converted_subjects, @wp01_items AS converted_items,
       CURRENT_TIMESTAMP(6) AS checked_at_local, 'WP01_CHECKED' AS stage;
