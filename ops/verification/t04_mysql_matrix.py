"""只对已核对标签的 T04 临时容器中的专属矩阵库构造异常与增量夹具。"""
from concurrent.futures import ThreadPoolExecutor
import time

from t03_mysql import check, success

DB = 't04matrix'
TABLES = ('permission_definition', 'permission_role', 'permission_role_permission',
          'permission_subject_role', 'permission_audit')


def verify(lab, jar):
    from t04_mysql import INIT, LOGIN

    lab.assert_lab()
    script = INIT.read_text()
    first, actor = lab.s['first_id'], lab.s['actor']

    def query(sql):
        return lab.query(sql, DB)

    def projection():
        # 本夹具只导出权限数据。逐行内容（含当地时间审计）只在内存做相等判断。
        return tuple(query(f'SELECT * FROM {table} ORDER BY 1,2,3') for table in TABLES)

    def counts():
        return query('SELECT ' + ','.join(f'(SELECT COUNT(*) FROM {t})' for t in TABLES))

    def denied(label, expected, prefix=''):
        before = projection()
        result = lab.sql(prefix + script, DB, 'deploy')
        check(result.returncode == 1 and expected in result.stderr and 'COMMITTED' not in result.stdout
              and before == projection(), '拒绝原因或事务终态不符：' + label)
        print(f'{label}: rejected {expected}, permission state unchanged [{counts()}]', flush=True)

    def role(code, scope):
        query(f"""INSERT INTO permission_role
            (scope_id,code,name,enabled,create_time,create_by,update_time,update_by)
            VALUES ({scope},'{code}','验收角色',1,CURRENT_TIMESTAMP(6),73002,CURRENT_TIMESTAMP(6),73002)""")

    check(counts() == '0\t0\t0\t0\t0', '矩阵需使用空权限库')
    check(query('SELECT first_user_id FROM user_bootstrap WHERE id=1') == 'NULL', '矩阵需要首次开户前的库')
    # SELECT INTO 无匹配时可能保留先前的会话值。故意预置陈旧状态，不能因此放行。
    stale = "SELECT 1,9,8,'qa.stale' INTO @locked_id,@actual_first_id,@deployment_actor,@actual_username;\n"
    ineligible = 'FIRST_ACCOUNT_NOT_ELIGIBLE'
    denied('首次开户尚未提交', ineligible, stale)
    lab.boot(jar, DB)
    check(first > 1 and actor > 0 and first != actor, '需要真实非 1 首账户与独立部署主体')
    query('DELETE FROM permission_write_lock WHERE id=1')
    denied('写锁缺失', 'PERMISSION_LOCK_MISSING', stale)
    query('INSERT INTO permission_write_lock (id) VALUES (1)')

    closed = query('SELECT closed_at FROM user_bootstrap WHERE id=1')
    query('DELETE FROM user_bootstrap WHERE id=1')
    denied('缺门闩', ineligible)
    query('INSERT INTO user_bootstrap (id) VALUES (1)')
    denied('门闩未闭合', ineligible)
    query(f"UPDATE user_bootstrap SET first_user_id={first},closed_by={actor},closed_at='{closed}' WHERE id=1")

    # 外键异常仅在矩阵库的单独 DBA 会话构造。部署连接始终启用约束。
    query('SET FOREIGN_KEY_CHECKS=0; UPDATE user_bootstrap SET first_user_id=999999 WHERE id=1')
    denied('孤儿首账户', ineligible)
    query(f'UPDATE user_bootstrap SET first_user_id={first} WHERE id=1')
    query(f"UPDATE user_account SET status='DISABLED' WHERE id={first}")
    denied('首账户已停用', ineligible, stale)
    query(f"UPDATE user_account SET status='NORMAL' WHERE id={first}")
    for sql in ('UPDATE user_bootstrap SET closed_by=0 WHERE id=1',
                f'UPDATE user_account SET eligibility_version=0 WHERE id={first}'):
        invalid = lab.sql(sql, DB)
        check(invalid.returncode == 1 and '3819' in invalid.stderr, '非法审计主体或资格版本应被表约束拒绝')
    print('closed_by=0 和 eligibility_version=0 均被真实 CHECK 拒绝。')

    for scope in (0, 99):
        role('system-admin', scope)
        denied(f'已有同名编码 scope={scope}', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
        query(f"DELETE FROM permission_role WHERE scope_id={scope} AND code='system-admin'")
    query("""INSERT INTO permission_definition (code,name,enabled,create_time,create_by,update_time,update_by)
             VALUES ('user:read','客户目录',0,CURRENT_TIMESTAMP(6),73002,CURRENT_TIMESTAMP(6),73002)""")
    denied('已存在客户权限目录', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query("DELETE FROM permission_definition WHERE code='user:read'")

    # 最后一条主体分配在真实权限检查处被拒绝，前面已经写入的全部业务 DML 随断开回滚。
    query('REVOKE INSERT ON t04matrix.permission_subject_role FROM deploy')
    try:
        denied('中途丢失最终分配 INSERT', '1142')
    finally:
        query('GRANT INSERT ON t04matrix.permission_subject_role TO deploy')
    # 每条连接均保留两张旧临时表和一笔未提交的写入。末尾同名创建成功才能证明显式清理。
    retry = """CREATE TEMPORARY TABLE t04_assert (old_id INT);
        CREATE TEMPORARY TABLE t04_catalog (old_id INT);
        START TRANSACTION;
        INSERT INTO permission_role (scope_id,code,name,enabled,create_time,create_by,update_time,update_by)
        VALUES (0,'pending','未提交',1,CURRENT_TIMESTAMP(6),9,CURRENT_TIMESTAMP(6),9);
        """ + script + """
        CREATE TEMPORARY TABLE t04_assert (probe INT);
        CREATE TEMPORARY TABLE t04_catalog (probe INT);"""

    # 先在第三个会话短暂持锁，实际观察两个执行者同时等待该行，避免串行运行误报并发。
    def wait_for_lock(status, number):
        for _ in range(40):
            if int(query(f"""SELECT COUNT(DISTINCT THREAD_ID) FROM performance_schema.data_locks
                    WHERE OBJECT_SCHEMA='t04matrix' AND OBJECT_NAME='permission_write_lock'
                    AND LOCK_TYPE='RECORD' AND LOCK_STATUS='{status}'""")) == number:
                return
            time.sleep(0.1)
        raise RuntimeError('未观察到预期的写锁状态：' + status)

    with ThreadPoolExecutor(max_workers=3) as pool:
        holder = pool.submit(query, 'START TRANSACTION; SELECT id FROM permission_write_lock '
                             'WHERE id=1 FOR UPDATE; DO SLEEP(6); ROLLBACK')
        wait_for_lock('GRANTED', 1)
        workers = [pool.submit(lab.sql, retry, DB, 'deploy') for _ in range(2)]
        wait_for_lock('WAITING', 2)
        holder.result()
        results = [worker.result() for worker in workers]
    committed, duplicate = sorted(results, key=lambda r: r.returncode)
    check(committed.returncode == 0 and duplicate.returncode == 1
          and 'ALREADY_MATCHES_VERIFY_CHANGE_HISTORY' in duplicate.stderr and not duplicate.stdout
          and counts() == '14\t1\t14\t1\t0', '并发部署应只提交一次')
    role_id, changed = query("""SELECT id,create_time FROM permission_role WHERE scope_id=0
        AND code='system-admin' AND enabled=1 AND name='系统管理员' AND description IS NULL""").split('\t')
    check(committed.stdout.strip().split('\t') == ['deploy@%', str(actor), DB, query('SELECT @@server_uuid'),
          str(first), LOGIN, role_id, changed, 'COMMITTED'], '提交回执不符')
    for table in ('permission_definition', 'permission_role', 'permission_subject_role'):
        check(query(f"""SELECT COUNT(*) FROM {table} WHERE create_by<>{actor} OR update_by<>{actor}
              OR create_time<>'{changed}' OR update_time<>'{changed}'""") == '0', '业务审计字段不符：' + table)
    check(query(f"""SELECT COUNT(*) FROM permission_subject_role s
          JOIN permission_role_permission rp ON rp.scope_id=s.scope_id AND rp.role_id=s.role_id
          JOIN permission_definition d ON d.id=rp.permission_id
          WHERE s.scope_id=0 AND s.role_id={role_id} AND s.subject_id={first}
          AND s.membership_id IS NULL AND s.tenant_version IS NULL AND d.enabled=1
          AND CHAR_LENGTH(TRIM(d.description))>0""") == '14', '首账户有效授权或目录说明不完整')
    print(f'并发等待 2 笔，1 笔 COMMITTED、1 笔一致停止；14/1/14/1，应用审计 0，主体 {first}，审计 {actor}。')
    print('同连接旧事务已回滚，两张临时表均可复建，九列提交回执与实库一致。')
    denied('重复部署', 'ALREADY_MATCHES_VERIFY_CHANGE_HISTORY')
    original = query("SELECT description FROM permission_definition WHERE code='user:read'")
    query("UPDATE permission_definition SET description='客户维护说明' WHERE code='user:read'")
    denied('客户修改业务说明', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query(f"UPDATE permission_definition SET description='{original}' WHERE code='user:read'")
    permission_id = query("SELECT id FROM permission_definition WHERE code='user:read'")
    query(f'UPDATE permission_role SET enabled=0 WHERE id={role_id}')
    denied('管理角色停用', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query(f'UPDATE permission_role SET enabled=1 WHERE id={role_id}')
    query(f'DELETE FROM permission_role_permission WHERE scope_id=0 AND role_id={role_id} AND permission_id={permission_id}')
    denied('已撤销角色权限', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    # 分开验证两类撤销，防止缺少角色权限掩盖主体关系的误恢复。
    query(f'INSERT INTO permission_role_permission VALUES (0,{role_id},{permission_id})')
    query(f'DELETE FROM permission_subject_role WHERE scope_id=0 AND subject_id={first} AND role_id={role_id}')
    denied('已撤销管理主体', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')
    query(f'DELETE FROM permission_role_permission WHERE scope_id=0 AND role_id={role_id} AND permission_id={permission_id}')
    denied('两类授权均撤销', 'EXISTING_PERMISSION_OR_ROLE_CONFLICT')

    # V002 是验收专用增量，不进入正式目录。仅给明确批准的角色增加一个新动作。
    role('qa-reader', 0)
    regular = query("SELECT id FROM permission_role WHERE scope_id=0 AND code='qa-reader'")
    query(f'INSERT INTO permission_role_permission VALUES (0,{regular},{permission_id})')
    incremental = """START TRANSACTION;
        SELECT id FROM permission_write_lock WHERE id=1 FOR UPDATE;
        INSERT INTO permission_definition (code,name,enabled,create_time,create_by,update_time,update_by)
        VALUES ('fixture:read','增量验收夹具',1,CURRENT_TIMESTAMP(6),73002,CURRENT_TIMESTAMP(6),73002);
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

    # 最后才移除矩阵库的凭据，避免为了还原测试场景读取或复制散列。
    query(f'DELETE FROM user_credential WHERE user_id={first}')
    denied('首账户缺凭据', ineligible, stale)
