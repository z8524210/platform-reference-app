"""只对已核对标签的 T04 临时容器中的专属矩阵库构造异常与增量夹具。"""
from concurrent.futures import ThreadPoolExecutor
import re
import time

from t03_mysql import check, success

DB = 't04matrix'
TABLES = ('permission_definition', 'permission_role', 'permission_role_permission',
          'permission_subject_role', 'permission_audit')


def deletion_comments(query):
    """核对列结构、默认值和注释中的标记。0、1 的实际行为由 T05 业务场景验证。"""
    rows = query("""
        SELECT table_name, column_comment FROM information_schema.columns WHERE table_schema=DATABASE()
          AND table_name IN ('reference_product','reference_warehouse') AND column_name='deleted'
          AND column_type='tinyint' AND is_nullable='NO' AND column_default='0'
        """).splitlines()
    check(len(rows) == 2, '商品、仓库删除列的类型、非空或默认值不符')
    comments = {}
    for row in rows:
        table, _, note = row.partition('\t')
        codes = re.findall(r'(?<!\d)[01](?!\d)', note)
        check('删' in note and {'0', '1'} <= set(codes), table + ' 删除列应说明 0 和 1 的含义')
        # 两组含义明确并列时可直接发现反标。其他自然语言仍按交付说明复核。
        labels = re.findall('未删|已删|正常', note)
        if len(codes) == len(labels) == 2 and '已删' in labels:
            check(codes[labels.index('已删')] == '1', table + ' 已删除应对应 1')
        comments[table] = note
    return comments


def verify(lab, jar):
    from t04_mysql import DDL, INIT, REFERENCE
    from t04_r03_sql import verify_initialization, audit_schema

    lab.assert_lab()
    script = INIT.read_text()
    first, actor = lab.s['first_id'], lab.s['actor']

    def query(sql):
        return lab.query(sql, DB)

    def projection():
        # 业务和授权逐行比对，只在内存保留结果，不读取凭据或打印明细。
        return query(';'.join(f'SELECT * FROM {table} ORDER BY ' +
                              ('1,2' if table == 'reference_warehouse_scope_item' else '1,2,3')
                              for table in TABLES + REFERENCE))

    def counts():
        return query('SELECT ' + ','.join(f'(SELECT COUNT(*) FROM {t})' for t in TABLES + REFERENCE))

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

    empty = '\t'.join('0' for _ in TABLES + REFERENCE)
    check(counts() == empty, '矩阵需使用空权限库')
    eligible = """SELECT b.first_user_id,b.closed_by FROM user_bootstrap b
        JOIN user_account a ON a.id=b.first_user_id JOIN user_credential c ON c.user_id=a.id
        WHERE b.id=1 AND b.closed_at IS NOT NULL AND b.first_user_id>0 AND b.closed_by>0
          AND a.status='NORMAL' AND a.eligibility_version>0 AND a.deleted=0 AND c.deleted=0"""
    check(not query(eligible), '开户前只读检查应无合格账户')
    print('开户前只读检查：无合格账户，部署应停止。以下在隔离库故意越过流程验证原生保护。')
    check(query('SELECT first_user_id FROM user_bootstrap WHERE id=1') == 'NULL', '矩阵需要首次开户前的库')
    # SELECT INTO 无匹配时可能保留先前的会话值。故意预置陈旧状态，不能因此放行。
    stale = "SET @locked_id=1,@actual_first_id=9,@deployment_actor=8,@role_id=2,@changed_at=NOW(6);\n"
    ineligible = '1048'  # 无符合条件的账户时部署主体保持 NULL，由 create_by 的非空约束拒绝。
    denied('首次开户尚未提交', ineligible, stale)
    lab.boot(jar, DB)
    check(first > 1 and actor > 0 and first != actor, '需要真实非 1 首账户与独立部署主体')
    check(query(eligible) == f'{first}\t{actor}', '开户后只读检查应与部署审批相符')
    query('DELETE FROM permission_write_lock WHERE id=1')
    denied('写锁缺失', ineligible, stale)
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
    # 专属空权限库逐一撤掉首账户、凭据的可见性。核对拒绝后仅还原本次夹具。
    for table, key in (('user_account', 'id'), ('user_credential', 'user_id')):
        query(f'UPDATE {table} SET deleted=1 WHERE {key}={first}')
        check(not query(eligible), '初始授权资格不应包含已删除记录')
        denied(table + ' 已逻辑删除', ineligible, stale)
        query(f'UPDATE {table} SET deleted=0 WHERE {key}={first}')
    for sql in ('UPDATE user_bootstrap SET closed_by=0 WHERE id=1',
                f'UPDATE user_account SET eligibility_version=0 WHERE id={first}'):
        invalid = lab.sql(sql, DB)
        check(invalid.returncode == 1 and '3819' in invalid.stderr, '非法审计主体或资格版本应被表约束拒绝')
    print('closed_by=0 和 eligibility_version=0 均被真实 CHECK 拒绝。')

    for scope in (0, 99):
        role('system-admin', scope)
        check(counts() != empty, '部署前发现其他作用域已有记录也必须停止')
        if scope == 0:
            denied('已有全局系统角色', '1062')
        else:
            print('非全局同名角色由部署前空目录检查阻止，唯一键只约束同一作用域。')
        query(f"DELETE FROM permission_role WHERE scope_id={scope} AND code='system-admin'")
    query("""INSERT INTO permission_definition (code,name,enabled,create_time,create_by,update_time,update_by)
             VALUES ('user:read','客户目录',0,CURRENT_TIMESTAMP(6),73002,CURRENT_TIMESTAMP(6),73002)""")
    denied('已存在客户权限目录', '1062')
    query("DELETE FROM permission_definition WHERE code='user:read'")

    query("INSERT INTO reference_permission_policy VALUES ('role:read',0,1,NOW(),2,NOW(),2)")
    denied('策略写入遇到已有策略', '1062')
    query("DELETE FROM reference_permission_policy WHERE permission_code='role:read'")
    # 批处理遇到真实写入错误立即停止并关闭连接，前面所有写入都应回滚。
    for table in ('permission_subject_role', 'reference_permission_policy', 'reference_warehouse_scope'):
        query(f'REVOKE INSERT ON {DB}.{table} FROM deploy')
        try:
            denied('缺少 INSERT ' + table, '1142')
        finally:
            query(f'GRANT INSERT ON {DB}.{table} TO deploy')

    # 仅在夹具违反空目录前提。模拟 DBA 在同一连接核对未提交结果后显式回滚。
    query("""INSERT INTO permission_definition (code,name,enabled,create_time,create_by,update_time,update_by)
             VALUES ('external:read','外部目录',1,NOW(),2,NOW(),2)""")
    before = projection()
    check(script.count('COMMIT;') == 1, '只允许一个显式提交点')
    inspect = script.split('COMMIT;')[0] + """
        SELECT COUNT(*),SUM(d.code='external:read') FROM permission_role_permission rp
        JOIN permission_definition d ON d.id=rp.permission_id;
        SELECT COUNT(*),SUM(permission_code='external:read') FROM reference_permission_policy;
        ROLLBACK;"""
    check(success(lab.sql(inspect, DB, 'deploy'), '核对外部权限') == '28\t0\n28\t0'
          and before == projection(), '外部权限被错误授予或回滚后状态不符')
    query("DELETE FROM permission_definition WHERE code='external:read'")
    print('外部编码未被授予或生成策略，同一连接显式回滚，原目录保持。')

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
        workers = [pool.submit(lab.sql, stale + script, DB, 'deploy') for _ in range(2)]
        wait_for_lock('WAITING', 2)
        holder.result()
        results = [worker.result() for worker in workers]
    committed, duplicate = sorted(results, key=lambda r: r.returncode)
    check(committed.returncode == 0 and duplicate.returncode == 1
          and '1062' in duplicate.stderr and not duplicate.stdout
          and counts() == '28\t1\t28\t1\t0\t28\t0\t0\t0\t0\t1\t0', '并发部署应只提交一次')
    receipt = verify_initialization(lab, DB, committed.stdout)
    role_id = receipt[5]
    check(int(role_id)>1 and int(query('SELECT MIN(id) FROM permission_definition'))>1, '须覆盖非 1 主键')
    print('并发等待 2 笔，1 笔 COMMITTED，1 笔唯一键冲突。动态主键、审计归属、策略及回执与实库一致。')
    # 在撤权测试前保留真实的首账户与角色绑定，便于发现增量误改授权。
    verify_catalog_upgrade(query, projection, DDL.parent.parent / 'upgrade')
    before = projection()
    repeated = lab.sql(DDL.read_text(), DB)
    check(repeated.returncode == 1 and '1050' in repeated.stderr and before == projection(), '重复建表应保护已有数据')
    print('误执行建表，1050 停止，业务数据保持。')
    denied('重复部署', '1062')
    original = query("SELECT description FROM permission_definition WHERE code='user:read'")
    query("UPDATE permission_definition SET description='客户维护说明' WHERE code='user:read'")
    denied('客户修改业务说明', '1062')
    query(f"UPDATE permission_definition SET description='{original}' WHERE code='user:read'")
    permission_id = query("SELECT id FROM permission_definition WHERE code='user:read'")
    query(f'UPDATE permission_role SET enabled=0 WHERE id={role_id}')
    denied('管理角色停用', '1062')
    query(f'UPDATE permission_role SET enabled=1 WHERE id={role_id}')
    query(f'DELETE FROM permission_role_permission WHERE scope_id=0 AND role_id={role_id} AND permission_id={permission_id}')
    denied('已撤销角色权限', '1062')
    # 分开验证两类撤销，防止缺少角色权限掩盖主体关系的误恢复。
    query(f'INSERT INTO permission_role_permission VALUES (0,{role_id},{permission_id})')
    query(f'DELETE FROM permission_subject_role WHERE scope_id=0 AND subject_id={first} AND role_id={role_id}')
    denied('已撤销管理主体', '1062')
    query(f'DELETE FROM permission_role_permission WHERE scope_id=0 AND role_id={role_id} AND permission_id={permission_id}')
    denied('两类授权均撤销', '1062')

    # 下列增量是验收专用夹具，不进入正式目录。仅给明确批准的角色增加一个新动作。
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
    success(lab.sql(incremental, DB, 'deploy'), '矩阵增量')
    check(query(f'SELECT permission_id FROM permission_role_permission WHERE role_id={regular}') == permission_id
          and query(f"""SELECT COUNT(*) FROM permission_role_permission b JOIN permission_definition p ON p.id=b.permission_id
                        WHERE b.role_id={role_id} AND p.code='fixture:read'""") == '1'
          and query(f'SELECT COUNT(*) FROM permission_role_permission WHERE role_id={role_id} AND permission_id={permission_id}') == '0'
          and query('SELECT COUNT(*) FROM permission_subject_role') == '0'
          and query('SELECT COUNT(*) FROM user_account') == '1', '增量不得授予普通角色或恢复撤销状态')
    print('增量夹具：只增加 1 个目录及 1 条获批角色绑定，普通角色、首账户、已撤销授权与主管主体保持。')

    audit_schema(lab, DB)
    for sql, expected in (
        ('CREATE TABLE t04_ddl_probe (id INT)', '1142'),
        ('UPDATE user_bootstrap SET closed_by=closed_by WHERE id=1', '1142'),
        ("UPDATE permission_definition SET code=code WHERE code='user:read'", '1143'),
        ('INSERT INTO permission_write_lock (id) VALUES (1)', '1142'),
        ('SELECT id FROM permission_write_lock WHERE id=1 FOR UPDATE', None),
        ('SELECT id FROM permission_definition FOR UPDATE', None),
    ):
        result = lab.sql(sql, DB, 'runtime')
        check((result.returncode == 0 if expected is None else result.returncode != 0 and expected in result.stderr),
              '运行账号权限与指南不符')
    print('运行账号：拒绝永久 DDL、门闩更新、目录编码更新、写锁插入；获准对写锁和目录做锁定读取。')

    # 最后才移除矩阵库的凭据，避免为了还原测试场景读取或复制散列。
    query(f'DELETE FROM user_credential WHERE user_id={first}')
    denied('首账户缺凭据', ineligible, stale)


def verify_catalog_upgrade(query, projection, upgrade):
    """对比新装和逐跳升级，核对表结构、存量内容、原授权及数据库列权。"""
    query("""
        INSERT INTO reference_product(code,name,unit,enabled,version,create_by,update_by,create_time,update_time)
        VALUES ('P01','轴承','个',1,2,1,2,NOW(6),NOW(6));
        INSERT INTO reference_warehouse(code,name,organization_id,enabled,version,create_by,update_by,create_time,update_time)
        VALUES ('W01','一号仓',1,0,3,1,2,NOW(6),NOW(6))
        """)
    tables = ('reference_product', 'reference_warehouse')

    def state():
        from t04_mysql import CURRENT_REFERENCE, PERMISSION
        # 只隔离已单独核验的标记注释，其余列、索引、约束等比较 MySQL 实际建表定义。
        notes = deletion_comments(query)
        definitions = query(';'.join('SHOW CREATE TABLE ' + table for table in CURRENT_REFERENCE + PERMISSION))
        for note in notes.values():
            definitions = definitions.replace("COMMENT '" + note.replace("'", "''") + "'", "COMMENT '<删除标记>'")
        grants = query('SHOW GRANTS FOR runtime; SHOW GRANTS FOR bootstrap; SHOW GRANTS FOR deploy')
        controls = query('SELECT id FROM permission_write_lock ORDER BY id; SELECT COUNT(*) FROM reference_grant_operation')
        return definitions, projection(), grants, controls

    fresh = state()
    for table in tables:
        query('ALTER TABLE ' + table + ' DROP COLUMN deleted')
    query((upgrade / 'SD01__add_audited_deleted.sql').read_text(encoding='utf-8'))
    query((upgrade / 'SD01R__allow_logical_delete.sql').read_text(encoding='utf-8'))
    check(state() == fresh, 'SD01 升级后结构、业务记录或原有授权与新装不符')
    print('SD01 和 SD01R 逐跳执行，商品、仓库结构和数据、角色授权和运行列权一致')
