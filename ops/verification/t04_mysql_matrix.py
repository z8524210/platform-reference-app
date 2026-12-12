"""只对已核对标签的 T04 临时容器中的专属矩阵库构造异常与增量夹具。"""
from concurrent.futures import ThreadPoolExecutor

from t03_mysql import check, success

DB = 't04matrix'
TABLES = ('permission_definition', 'permission_role', 'permission_role_permission',
          'permission_subject_role', 'permission_audit')


def verify(lab, jar):
    lab.assert_lab()

    def query(sql):
        return lab.query(sql, DB)

    def projection():
        # 本夹具只导出权限数据。逐行内容（含 UTC 审计）只在内存做相等判断。
        return tuple(query(f'SELECT * FROM {table} ORDER BY 1,2,3') for table in TABLES)

    def counts():
        return query('SELECT ' + ','.join(f'(SELECT COUNT(*) FROM {t})' for t in TABLES))

    def denied(label, expected, *, variables=''):
        before = projection()
        result = lab.initialize(DB, variables)
        check(result.returncode != 0 and expected in result.stderr and before == projection(),
              '拒绝原因或事务终态不符：' + label)
        print(f'{label}: rejected {expected}, permission state unchanged [{counts()}]', flush=True)

    def role(code, scope):
        query(f"""INSERT INTO permission_role
            (scope_id,code,name,enabled,create_time,create_by,update_time,update_by)
            VALUES ({scope},'{code}','验收角色',1,UTC_TIMESTAMP(6),73002,UTC_TIMESTAMP(6),73002)""")

    check(counts() == '0\t0\t0\t0\t0', '矩阵需使用空权限库')
    check(query('SELECT first_user_id FROM user_bootstrap WHERE id=1') == 'NULL', '矩阵需要首次开户前的库')
    denied('首次开户尚未提交', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH')
    lab.boot(jar, DB)
    check(query('SELECT first_user_id FROM user_bootstrap WHERE id=1') == '71', '需要真实非 1 首账户')
    denied('错误实例', 'WRONG_DATABASE_OR_INSTANCE', variables="SET @approved_server_uuid='other';")
    denied('错误数据库', 'WRONG_DATABASE_OR_INSTANCE', variables="SET @approved_schema='other';")
    denied('错误开户主体', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH', variables='SET @approved_boot_actor=999;')
    denied('错误审批登录名', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH', variables="SET @approved_username='qa.other';")
    denied('错误审批目标 ID', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH', variables='SET @approved_first_id=1;')
    denied('非法部署身份', 'INVALID_DEPLOYMENT_APPROVAL', variables="SET @deployment_actor='73002x';")
    denied('缺审批工单', 'INVALID_DEPLOYMENT_APPROVAL', variables='SET @change_id=NULL;')

    # 临时快照只保存在夹具私有连接输出的内存。仅操作程序自己创建的 t04matrix。
    closed = query('SELECT closed_at FROM user_bootstrap WHERE id=1')
    query('DELETE FROM user_bootstrap WHERE id=1')
    denied('缺门闩', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH')
    query('INSERT INTO user_bootstrap (id) VALUES (1)')
    denied('门闩未闭合', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH')
    query(f"UPDATE user_bootstrap SET first_user_id=71,closed_by=73001,closed_at='{closed}' WHERE id=1")

    # 正常约束禁止生成孤儿引用，只在一次 DBA 测试会话构造损坏旧库，其他连接保持外键校验。
    query('SET FOREIGN_KEY_CHECKS=0; UPDATE user_bootstrap SET first_user_id=999999 WHERE id=1')
    denied('孤儿首账户', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH', variables='SET @approved_first_id=999999;')
    query('UPDATE user_bootstrap SET first_user_id=71 WHERE id=1')
    query("UPDATE user_account SET status='DISABLED' WHERE id=71")
    denied('首账户已停用', 'FIRST_ACCOUNT_OR_APPROVAL_MISMATCH')
    query("UPDATE user_account SET status='NORMAL' WHERE id=71")

    for scope in (0, 99):
        role('system-admin', scope)
        denied(f'已有同名编码 scope={scope}', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
        query(f"DELETE FROM permission_role WHERE scope_id={scope} AND code='system-admin'")
    query("""INSERT INTO permission_definition (code,name,enabled,create_time,create_by,update_time,update_by)
             VALUES ('user:read','客户目录',0,UTC_TIMESTAMP(6),73002,UTC_TIMESTAMP(6),73002)""")
    denied('已存在客户权限目录', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query("DELETE FROM permission_definition WHERE code='user:read'")

    # 最后一条主体分配在真实权限检查处被拒绝，前面已经写入的全部业务 DML 随断开回滚。
    query('REVOKE INSERT ON t04matrix.permission_subject_role FROM deploy')
    try:
        denied('中途丢失最终分配 INSERT', '1142')
    finally:
        query('GRANT INSERT ON t04matrix.permission_subject_role TO deploy')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: lab.initialize(DB), range(2)))
    check(sorted(r.returncode for r in results) == [0, 1]
          and any('ALREADY_MATCHES_VERIFY_CHANGE_HISTORY' in r.stderr for r in results)
          and counts() == '14\t1\t14\t1\t0', '并发部署应只提交一次')
    check(query('SELECT subject_id FROM permission_subject_role') == '71', '错误关联首账户')
    print('并发部署：一笔 COMMITTED，另一笔一致停止；14/1/14/1，无应用审计，唯一主体 71。')
    check(query("SELECT COUNT(*) FROM permission_definition WHERE CHAR_LENGTH(TRIM(description))>0") == '14',
          '全部动作均应包含已登记的实际用途')
    denied('重复部署', 'ALREADY_MATCHES_VERIFY_CHANGE_HISTORY')
    original = query("SELECT description FROM permission_definition WHERE code='user:read'")
    query("UPDATE permission_definition SET description='客户维护说明' WHERE code='user:read'")
    denied('客户修改业务说明', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query(f"UPDATE permission_definition SET description='{original}' WHERE code='user:read'")
    role_id = query("SELECT id FROM permission_role WHERE scope_id=0 AND code='system-admin'")
    permission_id = query("SELECT id FROM permission_definition WHERE code='user:read'")
    query(f'UPDATE permission_role SET enabled=0 WHERE id={role_id}')
    denied('管理角色停用', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query(f'UPDATE permission_role SET enabled=1 WHERE id={role_id}')
    query(f'DELETE FROM permission_role_permission WHERE scope_id=0 AND role_id={role_id} AND permission_id={permission_id}')
    denied('已撤销角色权限', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query(f'DELETE FROM permission_subject_role WHERE scope_id=0 AND subject_id=71 AND role_id={role_id}')
    denied('已撤销管理主体', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')

    # V002 是验收专用增量，不进入正式目录。仅给明确批准的角色增加一个新动作。
    role('qa-reader', 0)
    regular = query("SELECT id FROM permission_role WHERE scope_id=0 AND code='qa-reader'")
    query(f'INSERT INTO permission_role_permission VALUES (0,{regular},{permission_id})')
    incremental = """START TRANSACTION;
        SELECT id FROM permission_write_lock WHERE id=1 FOR UPDATE;
        INSERT INTO permission_definition (code,name,enabled,create_time,create_by,update_time,update_by)
        VALUES ('fixture:read','增量验收夹具',1,UTC_TIMESTAMP(6),73002,UTC_TIMESTAMP(6),73002);
        INSERT INTO permission_role_permission (scope_id,role_id,permission_id)
        SELECT r.scope_id,r.id,p.id FROM permission_role r CROSS JOIN permission_definition p
        WHERE r.scope_id=0 AND r.code='system-admin' AND r.enabled=1 AND p.code='fixture:read';
        COMMIT;"""
    success(lab.sql(incremental, DB, 'deploy'), '矩阵 V002 增量')
    check(query(f'SELECT permission_id FROM permission_role_permission WHERE role_id={regular}') == permission_id
          and query(f"""SELECT COUNT(*) FROM permission_role_permission b JOIN permission_definition p ON p.id=b.permission_id
                        WHERE b.role_id={role_id} AND p.code='fixture:read'""") == '1'
          and query(f'SELECT COUNT(*) FROM permission_role_permission WHERE role_id={role_id} AND permission_id={permission_id}') == '0'
          and query('SELECT COUNT(*) FROM permission_subject_role') == '0'
          and query('SELECT COUNT(*) FROM user_account') == '1', '增量不得授予普通角色或恢复撤销状态')
    print('V002 fixture：只增加 1 个目录及 1 条获批角色绑定，普通角色、首账户、已撤销授权与主管主体保持。')

    for sql, expected in (
        ('CREATE TABLE t04_ddl_probe (id INT)', '1142'),
        ('UPDATE user_bootstrap SET closed_by=closed_by WHERE id=1', '1142'),
        ("UPDATE permission_definition SET enabled=enabled WHERE code='user:read'", '1142'),
        ('INSERT INTO permission_write_lock (id) VALUES (1)', '1142'),
        ('SELECT id FROM permission_write_lock WHERE id=1 FOR UPDATE', None),
        ('SELECT id FROM permission_definition FOR UPDATE', None),
    ):
        result = lab.sql(sql, DB, 'runtime')
        check((result.returncode == 0 if expected is None else result.returncode != 0 and expected in result.stderr),
              '运行账号权限与指南不符')
    print('运行账号：拒绝永久 DDL、门闩更新、目录更新、写锁插入；获准对写锁和目录做锁定读取。')
