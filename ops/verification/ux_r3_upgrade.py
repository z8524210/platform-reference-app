"""UX-R3 登记信息增量。由实库升级入口调用，仅操作它新建的隔离 MySQL，回执与备份只在内存。"""
from t04_mysql import APP, DB, check, success
from t04_r02 import ROLES, start
from wp01_upgrade import snapshot
from wp05_reliability_client import OPS, lookup, request
from wp05_reliability_http import complete, stop
from wp05_upgrade_state import TABLES, digest

OP = 'reference_grant_operation'
ADD = APP / 'sql/upgrade/UXR3__upgrade_grant_labels.sql'
REVIEW = ADD.with_name('UXR3__review_grant_labels.sql')
LABELS = ('role_name', 'role_code', 'permission_name', 'permission_code')


def inspection(lab, db, phase='FRESH', rows=0, **overrides):
    """审批批次和外部在途核对独立于上一次 WP05R，显式传入停写基准行数。"""
    fields = dict(runtime_user='runtime', runtime_host='%', phase=phase, ledger_rows=str(rows),
                  batch='LAB-R3-' + db, approval='LAB-R3-approval-' + db, disposition='LAB-R3-cleared-' + db)
    return lab.request(db, **(fields | overrides)).replace('@wp05_', '@uxr3_') + REVIEW.read_text()


def review(lab, db, phase='FRESH', rows=0):
    lab.assert_lab()
    receipt = success(lab.sql(inspection(lab, db, phase, rows), db), 'UXR3 列定义和运行授权检查')
    check(receipt.splitlines()[-1].split('\t')[4] == str(rows)
          and receipt.endswith('UXR3_' + phase + '_CHECKED'), '版本、登记数量或检查回执不符')


def reject(lab, db, sql, reason):
    result = lab.sql(sql, db)
    check(result.returncode and 'UXR3_' + reason in result.stderr, '未拦截 UX-R3 ' + reason)


def ledger(lab, db):
    """独立保留旧表逐列字节比对，含局部顺序、全部二进制列、两个生成列和微秒时间。"""
    return lab.query(f"""SELECT row_seq,HEX(operation_id),slot,scope_id,family,key1,key2,actor_id,
        HEX(registration_key),protocol,action,expected,confirmation_type,HEX(parameter_hash),
        HEX(confirmation_hash),HEX(predecessor),result,reason,HEX(basis_hash),created_at,claimed_at,
        closed_at,expires_at,active FROM {OP} ORDER BY row_seq""", db)


def migrate(lab, db, rows):
    """原文件完整执行。DDL 与附加授权分离，回执之外独立比对所有旧字段及其余 26 表。"""
    lab.assert_lab()
    review(lab, db, 'WP05R', rows)
    former = ledger(lab, db)
    tables, grants, point = snapshot(lab, db, TABLES), lab.grants(db), lab.position()
    sql = inspection(lab, db, 'WP05R', rows) + '\n' + ADD.read_text()
    receipt = success(lab.sql(sql, db), 'UXR3 一次增量').splitlines()[-1].split('\t')
    check(receipt == ['LAB-R3-' + db, 'LAB-R3-approval-' + db, 'LAB-DBA', 'LAB-R3-cleared-' + db,
                      lab.operator, lab.actor_login, lab.instance, db, str(rows), 'UXR3_LABELS_ADDED'],
          'UXR3 增量回执不符')
    check(lab.position() != point and lab.grants(db) == grants, '增量无提交依据或提前授予列权限')
    reject(lab, db, inspection(lab, db, 'UPGRADED', rows), 'privileges')
    columns = ','.join(LABELS)
    lab.query(f'GRANT SELECT ({columns}), INSERT ({columns}) ON {db}.{OP} TO runtime')
    review(lab, db, 'UPGRADED', rows)
    end = lab.position()
    reject(lab, db, sql, 'table')
    check(lab.position() == end and snapshot(lab, db, TABLES) == tables and ledger(lab, db) == former
          and lab.query(f'SELECT COUNT(role_name),COUNT(role_code),COUNT(permission_name),COUNT(permission_code) '
                        f'FROM {OP}', db) == '0\t0\t0\t0', '旧数据变化、历史被回填或重复升级有提交')
    print('UXR3', db, 'preserved rows', rows, '26 tables', digest(tables),
          '24 original columns', digest(former.encode()), 'no backfill; partial grants and rerun rejected')


def invalid(lab, db):
    """在本次新装空表验证四类登记及终态。每次插入均独立回滚，非法组合指定命中新增约束。"""
    lab.assert_lab()
    inspect = inspection(lab, db)
    for right in ('SELECT', 'INSERT'):
        lab.query(f'REVOKE {right} (role_code) ON {db}.{OP} FROM runtime')
        reject(lab, db, inspect, 'privileges')
        lab.query(f'GRANT {right} (role_code) ON {db}.{OP} TO runtime')
    lab.query(f'GRANT UPDATE (permission_code) ON {db}.{OP} TO runtime')
    reject(lab, db, inspect, 'privileges')
    lab.query(f'REVOKE UPDATE (permission_code) ON {db}.{OP} FROM runtime')
    role = ('研发角色', 'lab-role', None, None)
    permission = (None, None, '读取商品', 'product:read')
    both = role[:2] + permission[2:]
    valid = [
        ('ROLE_PERMISSION', 'BIND_PERMISSION', 2, both),
        ('SUBJECT_ROLE', 'ASSIGN_ROLE', 2, role),
        ('ROLE_STATUS', 'ENABLE_ROLE', 0, role),
        ('PERMISSION_STATUS', 'ENABLE_PERMISSION', 0, permission),
    ]
    denied = 0
    for family, action, key, correct in valid:
        # 只用本地常量。登记和终态的其他字段分别满足原三项检查。
        base = f"""INSERT INTO {OP} (operation_id,scope_id,family,key1,key2,actor_id,protocol,action,expected,
            slot,registration_key,confirmation_type,parameter_hash,predecessor,result,reason,{','.join(LABELS)})
            VALUES (RANDOM_BYTES(16),0,'{family}',1,{key},1,'grant-v1','{action}',1,"""
        reg = base + "'R',RANDOM_BYTES(16),'NONE',RANDOM_BYTES(32),UNHEX(REPEAT('0',32)),NULL,NULL,"
        end = base + "'T',NULL,NULL,NULL,NULL,'NOT_EXECUTED','REJECT',"
        cases = [(reg, correct, True), (reg, (None,) * 4, True), (end, (None,) * 4, True),
                 (end, correct, False), (reg, role if correct != role else both, False)]
        for i, name in enumerate(correct):
            if name:
                for invalid_name in (None, ' '):
                    cases.append((reg, correct[:i] + (invalid_name,) + correct[i+1:], False))
        for insert, names, valid_row in cases:
            values = ','.join('NULL' if name is None else "'" + name + "'" for name in names)
            result = lab.sql(f'START TRANSACTION;{insert}{values});ROLLBACK;', db, 'runtime')
            if valid_row:
                success(result, '合法登记或终态被拒绝 ' + family)
            else:
                check(result.returncode and '3819' in result.stderr and 'ck_grant_labels' in result.stderr,
                      '非法名称组合未被新约束拒绝 ' + family)
                denied += 1
    check(lab.query(f'SELECT COUNT(*) FROM {OP}', db) == '0', '回滚后留有记录')
    print('UXR3 four families: 12 allowed,', denied, 'CHECK rejects, 3 privilege rejects, no persisted rows')


def history(admin, name):
    """新装和每跳升级后，真实服务应保存两次登记当时的原始名称与编号。"""
    reply = request(admin, 'GET', OPS + '/history')
    rows = reply['items']
    check(reply['hasNext'] is False and len(rows) == 2
          and [r['receipt']['action'] for r in rows] == ['UNBIND_PERMISSION', 'BIND_PERMISSION']
          and all((r['roleName'], r['roleCode'], r['permissionName'], r['permissionCode'])
                  == ('upgrade-proof', 'upgrade-proof', name, 'product:read') for r in rows), '新登记信息不符')


def populated(lab, previous, new, contract, expected):
    """原版实办后以整库备份建立独立回退副本。原库升级保留两种活动项、已提交及已封存项。"""
    from wp05_reliability_restore import fixture
    lab.assert_lab()
    before, after = expected
    role, committed, sealed, claimed, pending = fixture(lab, previous)
    records = committed, sealed, claimed, pending
    point = lab.position()
    backup = snapshot(lab, DB)
    tables = TABLES | {OP}
    data = snapshot(lab, DB, tables)
    check(contract(lab, DB) == before and not lab.query('SELECT 1 FROM information_schema.innodb_trx'),
          '旧结构不符或仍有活动事务')
    for reason, values in [('target_or_session', {'instance': 'wrong'}), ('approval', {'approval': None}),
                           ('open_work', {'unresolved': '1'}), ('ledger', {'ledger_rows': '0'})]:
        reject(lab, DB, inspection(lab, DB, 'WP05R', 6, **values) + '\n' + ADD.read_text(), reason)
    check(lab.position() == point and snapshot(lab, DB, tables) == data, '升级拒绝产生提交')
    partial = lab.restore('wp05rpartial', backup, runtime=True)
    lab.query(f'ALTER TABLE {OP} ADD COLUMN role_name VARCHAR(120)', partial)
    reject(lab, partial, inspection(lab, partial, 'WP05R', 6) + '\n' + ADD.read_text(), 'table')
    restored = lab.restore('wp05rrollback', backup, runtime=True)
    check(contract(lab, restored) == before and snapshot(lab, restored, tables) == data, '旧版本恢复不符')
    migrate(lab, DB, 6)
    check(contract(lab, DB) == after, '带记录升级后与新装 DDL、授权不一致')
    # 旧服务只能访问隔离回退副本。原库升级启用后不得回滚这些会话、终态或授权。
    with start(lab, previous / 'server.jar', restored) as (_, admin):
        check(all(lookup(admin, r) == r for r in records), '匹配旧服务恢复后回执变化')
    with start(lab, new / 'server.jar', DB) as (_, admin):
        check(all(lookup(admin, r) == r for r in records), '新服务读取旧回执变化')
        page = request(admin, 'GET', OPS + '/history')
        check(page['hasNext'] is False and len(page['items']) == 4
              and all(r in [item['receipt'] for item in page['items']] for r in records)
              and all(row[key] is None for row in page['items']
                      for key in ('roleName', 'roleCode', 'permissionName', 'permissionCode')), '旧记录缺失或被填入现名')
        stop(admin, pending)
        stop(admin, claimed, result='SEALED')
        check(lookup(admin, committed) == committed and lookup(admin, sealed) == sealed, '旧终态被更改')
        key = admin.catalog()['product:read']['id']
        complete(admin, f'{ROLES}/{role}/permissions/{key}', 'NONE', False)
        check(lab.query(f"""SELECT COUNT(*),COUNT(active),COUNT(role_name),COUNT(permission_name),
            SUM(IF(slot='R' AND role_code='recover-ledger' AND permission_code='product:read',1,0))
            FROM {OP}""", DB) == '10\t0\t1\t1\t1', '旧资源接续办理信息或终态不符')
    print('UXR3 populated: 4 old receipts matched in rollback copy and new service, active cases closed by owner, '
          'new withdrawal used old predecessor, no historical labels inferred')
