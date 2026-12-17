-- L3 WP05，只读核对标准双范围库。停写后由获批 DBA 在单独连接运行，限授权人员保管结果。
-- 第一组用于定位当前实例及实际执行身份，不能直接拿本次查询结果替代部署批准记录。
SET NAMES utf8mb4;
START TRANSACTION READ ONLY;
SELECT DATABASE() AS target_schema, @@server_uuid AS server_uuid, CURRENT_USER() AS database_actor,
       CURRENT_TIMESTAMP(6) AS checked_at, @@session.time_zone AS session_zone,
       b.first_user_id, r.id AS system_role_id, s.read_mode, s.write_mode, s.version,
       (SELECT COUNT(*) FROM permission_subject_role WHERE subject_id = b.first_user_id) AS first_role_count,
       (SELECT COUNT(*) FROM permission_subject_role WHERE role_id = r.id) AS system_member_count,
       EXISTS (SELECT 1 FROM permission_subject_role
               WHERE scope_id = 0 AND subject_id = b.first_user_id AND role_id = r.id) AS first_is_system
FROM user_bootstrap b
LEFT JOIN permission_role r ON r.scope_id = 0 AND r.code = 'system-admin'
LEFT JOIN reference_warehouse_scope s ON s.subject_id = b.first_user_id
WHERE b.id = 1;

-- 所有权限逐码对照。两个 NULL 方向分别提示漏定义或漏策略。核对系统绑定、敏感标记和首次增量的审批归属。
WITH codes AS (
    SELECT code FROM permission_definition UNION SELECT permission_code FROM reference_permission_policy
)
SELECT c.code, d.id, d.name, d.enabled, p.delegable, p.additional_sensitive,
       d.create_by, d.update_by, d.create_time, p.create_by AS policy_creator, p.update_by AS policy_editor,
       p.create_time AS policy_created_at,
       EXISTS (SELECT 1 FROM permission_role_permission rp JOIN permission_role r ON r.id = rp.role_id
               WHERE rp.permission_id = d.id AND rp.scope_id = 0 AND r.code = 'system-admin') AS system_binding
FROM codes c LEFT JOIN permission_definition d ON d.code = c.code
LEFT JOIN reference_permission_policy p ON p.permission_code = c.code
ORDER BY c.code;

-- 全部角色含空角色和停用关系。先核对实际资格，再核对可能恢复的来源和禁止委派的普通绑定。
SELECT r.id AS role_id, r.code AS role_code, r.enabled AS role_on, d.code, d.enabled AS action_on,
       p.delegable AS configured_delegable, p.additional_sensitive, sr.subject_id, a.status
FROM permission_role r
LEFT JOIN permission_role_permission rp ON rp.role_id = r.id AND rp.scope_id = r.scope_id
LEFT JOIN permission_definition d ON d.id = rp.permission_id
LEFT JOIN reference_permission_policy p ON p.permission_code = d.code
LEFT JOIN permission_subject_role sr ON sr.role_id = r.id AND sr.scope_id = r.scope_id
LEFT JOIN user_account a ON a.id = sr.subject_id
ORDER BY r.id, d.code, sr.subject_id;

-- 以账户合并全部来源。当前只写缺读、潜在只写和保护分别列示，不推断客户实际调用或具体目标资格。
WITH facts AS (
    SELECT a.id, a.status, d.code,
           IF(a.status = 'NORMAL' AND r.enabled = 1 AND d.enabled = 1, 1, 0) AS active_now,
           IF(r.code = 'system-admin' OR p.additional_sensitive = 1
              OR d.code NOT IN ('user:directory:read','user:read','permission:read','role:read',
                                'organization:read','product:read','warehouse:read'), 1, 0) AS protected_source
    FROM user_account a
    LEFT JOIN permission_subject_role sr ON sr.subject_id = a.id AND sr.scope_id = 0
    LEFT JOIN permission_role r ON r.id = sr.role_id AND r.scope_id = 0
    LEFT JOIN permission_role_permission rp ON rp.role_id = r.id AND rp.scope_id = 0
    LEFT JOIN permission_definition d ON d.id = rp.permission_id
    LEFT JOIN reference_permission_policy p ON p.permission_code = d.code
)
SELECT id AS subject_id, status,
       MAX(IF(code = 'user:directory:read', active_now, 0)) AS directory_action,
       MAX(IF(code = 'user:read', active_now, 0)) AS full_read,
       MAX(IF(code = 'user:update', active_now, 0)) AS can_update,
       MAX(IF(code = 'user:update', active_now, 0)) AND NOT MAX(IF(code = 'user:read', active_now, 0)) AS update_without_read,
       MAX(IF(code = 'user:update', 1, 0)) AS configured_update,
       MAX(IF(code = 'user:read', 1, 0)) AS configured_full_read,
       MAX(protected_source) AS protected_by_configuration
FROM facts GROUP BY id, status ORDER BY id;
COMMIT;
