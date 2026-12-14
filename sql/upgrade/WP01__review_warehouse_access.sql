-- L3 WP01，部署窗口内由获批 DBA 执行。升级前和升级后切换前各执行一次，仅用于标准 GLOBAL 模型。
-- 跨表读取只用于本次停写对账，不是应用授权接口。输出含账户标识和配置，应限制查阅与保存。
-- 在独立连接执行，两个兼容分支中的 SQL 均为常量，只写本连接的临时表。
SET NAMES utf8mb4;
SET @wp01_t05 = EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'reference_warehouse_scope' AND column_name = 'mode');
SET @wp01_source = IF(@wp01_t05,
    'CREATE TEMPORARY TABLE wp01_review AS SELECT subject_id, mode AS read_mode, mode AS write_mode, version FROM reference_warehouse_scope',
    'CREATE TEMPORARY TABLE wp01_review AS SELECT subject_id, read_mode, write_mode, version FROM reference_warehouse_scope');
PREPARE wp01_collect FROM @wp01_source;
EXECUTE wp01_collect;
DEALLOCATE PREPARE wp01_collect;

-- 多个角色可以共同提供建档所需动作。区分保存的关系、角色和动作是否启用、账户实际正常三个层次。
WITH role_facts AS (
    SELECT a.id AS subject_id, a.status AS account_status,
           MAX(IF(r.code = 'system-admin', 1, 0)) AS system_member,
           MAX(IF(r.code = 'system-admin' AND r.enabled = 1, 1, 0)) AS system_active,
           COUNT(DISTINCT IF(r.enabled = 0, r.id, NULL)) AS disabled_roles,
           MAX(IF(p.code = 'warehouse:create', 1, 0)) AS has_create_binding,
           MAX(IF(p.code IN ('warehouse:update','warehouse:status'), 1, 0)) AS has_maintain_binding,
           MAX(IF(r.enabled AND p.enabled AND p.code = 'warehouse:read', 1, 0)) AS read_action,
           MAX(IF(r.enabled AND p.enabled AND p.code = 'warehouse:create', 1, 0)) AS create_action,
           MAX(IF(r.enabled AND p.enabled AND p.code = 'warehouse:update', 1, 0)) AS edit_action,
           MAX(IF(r.enabled AND p.enabled AND p.code = 'warehouse:status', 1, 0)) AS status_action,
           MAX(IF(r.enabled AND p.enabled AND p.code = 'warehouse:scope:manage', 1, 0)) AS scope_action
    FROM user_account a
    LEFT JOIN permission_subject_role sr ON sr.scope_id = 0 AND sr.subject_id = a.id
    LEFT JOIN permission_role r ON r.id = sr.role_id AND r.scope_id = sr.scope_id
    LEFT JOIN permission_role_permission rp ON rp.scope_id = r.scope_id AND rp.role_id = r.id
    LEFT JOIN permission_definition p ON p.id = rp.permission_id
    GROUP BY a.id, a.status
), scope_facts AS (
    SELECT f.*, IFNULL(s.read_mode, 'NONE') AS read_mode, IFNULL(s.write_mode, 'NONE') AS write_mode,
           IFNULL(s.version, 0) AS version, f.account_status = 'NORMAL' AS active_account
    FROM role_facts f LEFT JOIN wp01_review s ON s.subject_id = f.subject_id
)
SELECT f.subject_id, f.account_status, f.subject_id = b.first_user_id AS first_account, f.system_member,
       f.read_mode, f.write_mode, f.version, f.disabled_roles, f.has_create_binding, f.has_maintain_binding,
       f.active_account AND f.read_action AND f.read_mode <> 'NONE' AS can_view,
       f.active_account AND f.edit_action AND f.write_mode <> 'NONE' AS can_edit,
       f.active_account AND f.status_action AND f.write_mode <> 'NONE' AS can_toggle,
       f.active_account AND f.create_action AND f.read_mode = 'ALL' AS t05_create,
       f.active_account AND f.create_action AND f.read_action AND f.read_mode = 'ALL' AS wp01_create,
       f.active_account AND f.system_active AND f.scope_action AND f.read_mode = 'ALL' AS can_govern,
       f.write_mode <> 'NONE' AND NOT (f.active_account AND (f.edit_action OR f.status_action)) AS latent_write,
       f.read_mode = 'ALL' AND f.has_create_binding AND NOT f.read_action AS review_create
FROM scope_facts f JOIN user_bootstrap b ON b.id = 1
ORDER BY f.subject_id;

-- 分别核对指定仓库集合和维护成员，包含已停用仓库。升级前每个指定成员均按兼容方案预测为可维护范围成员。
SET @wp01_source = IF(@wp01_t05,
    'SELECT subject_id, warehouse_id, 1 AS can_write FROM reference_warehouse_scope_item ORDER BY subject_id, warehouse_id',
    'SELECT subject_id, warehouse_id, can_write FROM reference_warehouse_scope_item ORDER BY subject_id, warehouse_id');
PREPARE wp01_items FROM @wp01_source;
EXECUTE wp01_items;
DEALLOCATE PREPARE wp01_items;
