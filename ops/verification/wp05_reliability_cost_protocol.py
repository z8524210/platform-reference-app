"""WP05 修正 3.2 与 3.3 同协议诊断。在独占回环库分开核算前序、登记、业务、查证。只用合成身份。

使用 900 秒观察窗，超时即中止本组，禁止重试。登记与执行间的诊断查询不计入 HTTP。
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import platform
import re
import tempfile
import time

import wp05_reliability_client as client
from t04_mysql import DB, Lab, check, run, success
from t04_r02 import FRESH, ROLES
from t05 import deploy
from wp05_grant_cost import PATH, PRODUCTS, ROW, connections, fixture, milliseconds, request
from wp05_reliability_cost import classify, emit, fact_trace, host, launch, lock_metrics, sha


def digest_snapshot(lab, db):
    """对照旧分类并单列操作表和确认写，无原始参数。观察连接不选用业务库。"""
    check(db in (DB, FRESH), '未知规模库')
    rows = lab.query(f"""SELECT DIGEST_TEXT, COUNT_STAR, SUM_ROWS_SENT, SUM_TIMER_WAIT
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME='{db}' AND DIGEST_TEXT REGEXP '^(SELECT|INSERT|UPDATE|DELETE) '""")
    values = (Counter(), Counter(), Counter())
    for line in rows.splitlines():
        digest, *counters = line.split('\t')
        sql = re.sub(r'[`\s]', '', digest.lower())
        if 'reference_grant_operation' in sql:
            key = 'operationRead' if sql.startswith('select') else 'operationWrite'
        elif sql.startswith('insertintoreference_grant_confirmation'):
            key = 'confirmation'
        else:
            key = classify(digest)
        for field, count in zip(values, counters, strict=True):
            field[key] += int(count)
    return values


def ledger_writes(lab, db):
    """核对登记、确认及实际业务写语句的事件位置。摘要无参数，原文已从数据库层关闭。"""
    data = lab.query(f"""SELECT THREAD_ID,EVENT_ID,NESTING_EVENT_ID,DIGEST_TEXT,ROWS_AFFECTED
        FROM performance_schema.events_statements_history_long
        WHERE CURRENT_SCHEMA='{db}'
        AND (DIGEST_TEXT LIKE '%reference_grant_operation%' OR DIGEST_TEXT LIKE '%reference_grant_confirmation%'
             OR DIGEST_TEXT LIKE '%permission_role%')
        AND DIGEST_TEXT REGEXP '^(INSERT|UPDATE|DELETE) ' ORDER BY TIMER_START""")
    result = {}
    for line in data.splitlines():
        thread, event, parent, text, affected = line.split('\t')
        sql = re.sub(r'[`\s]', '', text.lower())
        if sql.startswith('insertintoreference_grant_confirmation'):
            key = 'confirmation'
        elif sql.startswith('insertintoreference_grant_operation'):
            key = 'insert'
        elif sql.startswith('updatereference_grant_operationsetclaimed_at='):
            key = 'claim'
        elif sql.startswith('updatereference_grant_operationsetclosed_at='):
            key = 'close'
        elif sql.startswith(('insertintopermission_role_permission', 'deletefrompermission_role_permission',
                             'updatepermission_roleset')):
            key = 'business'
        else:
            raise RuntimeError('出现未分类的操作表写入')
        check(affected == '1' and key not in result, '单个请求的登记、受理、办结写入次数不正确')
        result[key] = [int(thread), int(parent), int(event)]
    return result


def committed(lab, triple):
    """取该物理连接的精确事务。仅合并同一主库计时，不能同客户端时钟相减。"""
    thread, txn, event = triple
    query = f"""SELECT END_EVENT_ID,STATE,ACCESS_MODE,ISOLATION_LEVEL,TIMER_START,TIMER_END
        FROM performance_schema.events_transactions_history_long
        WHERE THREAD_ID={thread} AND EVENT_ID={txn}"""
    # 可能已完成 T2 条件更新但尚未提交。这里只等历史可见，不重放任何业务。
    for _ in range(8):
        values = lab.query(query).split('\t')
        if len(values) == 6:
            break
        time.sleep(.05)
    check(len(values) == 6 and values[1:3] == ['COMMITTED', 'READ WRITE']
          and txn < event < int(values[0]), '操作登记或业务写未匹配到已提交的读写事务')
    begin, end = map(int, values[-2:])
    return dict(thread=thread, transaction=txn, firstEvent=event, endEvent=int(values[0]), state=values[1],
                isolation=values[3], beginPs=begin, endPs=end, ms=round((end - begin) / 1e9, 3))


def read_claim(lab, db):
    # 慢路径复算可能超过历史环容量。只取已提交的 T2，末尾再独立核实 T3。
    values = ledger_writes(lab, db)
    if 'claim' in values:
        return committed(lab, values['claim'])
    return None


def transaction_proof(lab, db, step, claim, members):
    writes = ledger_writes(lab, db)
    if step == 'register':
        check(set(writes) == {'insert'}, '登记只能插入一行')
        return dict(T1=committed(lab, writes['insert']))
    if step != 'execute':
        check(not writes, '只读请求不能改变操作记录')
        return {}
    claim = claim or read_claim(lab, db)
    check(claim and 'close' in writes and 'insert' in writes, '未找到单次受理或成功终态')
    closed, terminal = writes['close'], writes['insert']
    check('business' in writes and writes['business'][:2] == closed[:2] == terminal[:2],
          '实际授权、关闭登记与终态未同事务')
    if 'confirmation' in writes:
        check(writes['confirmation'][:2] == closed[:2], '确认与成功终态不在同一事务')
    business = committed(lab, terminal)
    check(claim['endPs'] <= business['beginPs'], '业务早于受理提交')
    facts = fact_trace(lab, db)
    check([facts['thread'], facts['transaction']] == closed[:2], '权限实际写与登记终态不同事务')
    check(facts['phases'] == [members // 100] * 3, '缺少三个时点的完整主体批读')
    return dict(T2=claim, T3=business, phases=facts['phases'], businessEvents=facts['queryEvents'],
                operationEvents=writes)


def companions(actors, label):
    _, reader, writer = actors
    return (request(reader, 'GET', PATH + '?userId=12345&pageNumber=1&pageSize=20'),
            request(writer, 'POST', PRODUCTS, {'name': '测试', 'code': label, 'unit': '个'}))


def verify_companions(lab, db, label, page, product, start):
    check(page[0]['totalItems'] == len(page[0]['items']) == 1 and set(page[0]['items'][0]) == ROW
          and page[0]['items'][0]['id'] == '12345', '伴随目录应只返回非成员 12345')
    check(re.fullmatch('[A-Z0-9-]+', label)
          and lab.query(f"SELECT id FROM reference_product WHERE code='{label}'", db) == product[0]['id'],
          '伴随商品未唯一落库')
    return dict(readMs=milliseconds(page[2] - page[1]), writeMs=milliseconds(product[2] - product[1]),
                readStartMs=milliseconds(page[1] - start), writeStartMs=milliseconds(product[1] - start))


def call_window(lab, db, fd, actors, name, step, members, send=None, baseline=None):
    """主请求先获锁再发伴随。单列主事务与全窗摘要；扣除伴随的差分只作估计。"""
    label = name + '-' + step.upper()
    pair = baseline is not None or send is None
    if pair:
        read, write = companions(actors, label)
    lab.query('TRUNCATE TABLE performance_schema.events_statements_history_long')
    before = digest_snapshot(lab, db)
    samples = [connections(lab)]
    offset = os.fstat(fd).st_size
    claim = None
    with ThreadPoolExecutor(max_workers=3) as pool:
        target = pool.submit(send) if send else None
        if pair:
            while target and not target.done() and b'event=acquired ' not in os.pread(fd, 16384, offset):
                time.sleep(.0005)
            side, edit = pool.submit(read), pool.submit(write)
        while target and not target.done():
            samples.append(connections(lab))
            if step == 'execute' and claim is None:
                claim = read_claim(lab, db)
            time.sleep(.15)
        if pair:
            page, product = side.result(), edit.result()
        response, start, end = target.result() if target else (
            None, min(page[1], product[1]), max(page[2], product[2]))
    after = digest_snapshot(lab, db)
    samples.append(connections(lab))
    check(samples[-1][1:] == (0, 0), '业务返回后有未结束事务或执行中的语句')
    calls, rows, cost = [endset - beginset for beginset, endset in zip(before, after)]
    details = dict(label=label, start=start, stop=end, mainMs=milliseconds(end - start),
                   peak=list(map(max, zip(*samples))), idle=samples[-1], samples=len(samples),
                   calls=dict(calls), rows=dict(rows), sqlMs={k: round(v / 1e9, 3) for k, v in cost.items()})
    if pair:
        details.update(verify_companions(lab, db, label, page, product, start))
    if baseline:
        diff = calls.copy()
        diff.subtract(baseline['calls'])
        details['estimatedMainCalls'] = dict(diff)
    emit(**details)
    expected = (2 if pair else 0) + int(send is not None)
    details['locks'] = lock_metrics(fd, offset, expected)
    emit(window=label, locks=details['locks'])
    tx = transaction_proof(lab, db, step, claim, members)
    details.update(tx)
    if tx:
        emit(window=label, **tx)
    return response, details


def measured(operation, *args, **kwargs):
    def run_once():
        start = time.perf_counter()
        result = operation(*args, **kwargs)
        return result, start, time.perf_counter()
    return run_once


def verify_state(lab, db, review, receipt, previous):
    """只让验证进程核实操作与业务。数据库不接受来自客户端的任意 SQL 片段。"""
    # 只比对摘要，连测试库观察命令也不拼操作号。每次都查唯一最新的闭合配对。
    actual = lab.query("""SELECT SHA2(r.operation_id,256), r.action, t.result, r.actor_id=t.actor_id,
             r.active IS NULL AND r.created_at<=r.claimed_at AND r.claimed_at<=r.closed_at,
             r.key1, r.key2, r.expected
        FROM reference_grant_operation r JOIN reference_grant_operation t ON t.operation_id=r.operation_id
        WHERE r.slot='R' AND t.slot='T' ORDER BY r.row_seq DESC LIMIT 1""", db).split('\t')
    expected = [hashlib.sha256(bytes.fromhex(receipt['operationId'])).hexdigest(), review['action'],
                receipt['result'], '1', '1', review['target']['roleId'],
                review['target']['permissionId'] or '0', str(int(review['expected']))]
    check(actual == expected, '审计对象和本次结果不匹配')
    history = lab.query('SELECT COUNT(*), COUNT(active) FROM reference_grant_operation', db)
    check(history == f'{previous + 2}\t0', '登记、终态或活动项数量错误')


def check_batches(name, step, window, members, scan):
    """单角色、无其他来源、无仓库配置。主样本每个成员在 P1 和仓库各返回一行，P3 单列探尾。"""
    calls, rows = Counter(window['calls']), Counter(window['rows'])
    pair = int('estimatedMainCalls' in window)
    check(calls['page'] == 0 and calls['directory'] == calls['userOther'] == pair,
          '出现完整账户页、额外账户查询或双伴随目录及其计数不符')
    check(calls['scopeRevision'] == pair, '除伴随商品外不应有逐人仓库读取')
    # 管理资格及本次伴随目录仍会有固定单读。角色停用及恢复的写锁内配置也单独保留。
    check(calls['memberRoles'] < 20 and calls['permissions'] <= 1, '疑似逐人读取旧配置')
    batches = members // 100 if scan else 0
    for key in ('p1', 'p3', 'userBatch', 'scopeBatch'):
        check(calls[key] == batches, f'{name} {step} {key} 数据批数不符')
        expected = members if scan else 0
        if key == 'p3' and scan:
            expected += batches - 1
        check(rows[key] == expected, f'{name} {step} {key} 返回行数不符')
    # 恢复时目标角色已持有 R，绑定前为空。P2 的角色存在性 SQL 不计作另一次权限批读。
    target = name in ('D', 'DPAIR', 'FULL', 'RESTORE', 'FIXED') and step in ('review', 'execute')
    check(calls['p2Roles'] == rows['p2Roles'] == calls['p2'] == int(target)
          and rows['p2'] == int(target and name == 'RESTORE'), f'{name} {step} 目标角色或权限未按唯一来源读取')


def confirm_costs(name, windows, members, kind, version):
    for step in ('review', 'csrf1', 'register', 'csrf2', 'execute', 'result'):
        stats = Counter(windows[step]['calls'])
        check(stats['operationWrite'] == {'register': 1, 'execute': 3}.get(step, 0), '操作记录变更计数不符')
        scan = kind != 'NONE' and step in ('review', 'execute')
        if version == '3.2':
            check(stats['page'] == (members // 2 if scan else 0), '原分页路径与真实受影响范围不符')
            warehouse = int('estimatedMainCalls' in windows[step]) + (members if scan else 0)
            check(stats['scopeRevision'] == warehouse, '仓库范围没有按实际成员读取或伴随基线不符')
            if scan:
                check(stats['memberRoles'] >= members * 10, '没有逐户检查旧配置')
        else:
            check_batches(name, step, windows[step], members, scan)
        if step == 'execute':
            check(stats['confirmation'] == int(kind != 'NONE')
                  and ('confirmation' in windows[step]['operationEvents']) == (kind != 'NONE'),
                  '确认事件与实际动作不符')
            check(stats['guardBatch'] == 3 * (members // 100) and stats['guardCode'] == 3
                  and stats['writeLock'] == stats['audit'] == 1
                  and windows[step]['rows']['members'] == members, '写入核验或审计计数不正确')
    check(windows['register']['T1']['endPs'] <= windows['execute']['T2']['beginPs'], '登记提交必须早于受理')
    elapsed = {step: entry['mainMs'] for step, entry in windows.items()}
    total = sum(elapsed[step] for step in ('csrf1', 'register', 'csrf2', 'execute'))
    emit(finished=name, reviewMs=elapsed['review'], registerMs=elapsed['register'], executeMs=elapsed['execute'],
         submitHttpSumMs=round(total, 2), verificationMs=elapsed['result'], auditDelta=1,
         confirmationDelta=int(kind != 'NONE'), closed=1, active=0, subjects=members)


def operation(lab, db, fd, actors, members, name, path, enable, kind, version, baseline=None):
    """每次显式核对到查证，客户只发出一次业务包。核实全流程后才准下一操作。"""
    admin = actors[0]
    windows = {}
    prior = int(lab.query('SELECT COUNT(*) FROM reference_grant_operation', db))
    audits = int(lab.query('SELECT COUNT(*) FROM permission_audit', db))
    confirms = int(lab.query('SELECT COUNT(*) FROM reference_grant_confirmation', db))

    def record(step, send):
        data, windows[step] = call_window(lab, db, fd, actors, name, step, members, send,
                                         None if step.startswith('csrf') else baseline)
        return data

    def send(step, *args, csrf=None):
        return record(step, measured(client.request, admin, *args, timeout=900, csrf=csrf))

    def token(step):
        return record(step, measured(admin.call, 'GET', '/api/auth/csrf'))['token']

    review = send('review', 'GET', client.review_path(path, enable))
    client.check_review(path, review, enable, version=version)
    admin.web.secret_values.add(review['predecessor'])
    check(review['kind'] == kind, '确认类型不正确')
    if enable:
        preview = review['preview']
        check(preview['accounts'] == (0 if kind == 'NONE' else members)
              and preview['effective'] == (0 if kind == 'NONE' else members * 9 // 10), '成员或生效人数错误')
    body = client.registration(review)
    envelope = send('register', 'POST', client.OPS, body, csrf=token('csrf1'))
    client.check_registration(review, body, envelope)
    operation_id = envelope['receipt']['operationId']
    admin.web.secret_values.update((body['registrationKey'], envelope['proof'], operation_id))
    check(lab.query('SELECT COUNT(*) FROM reference_grant_operation WHERE active=1', db) == '1'
          and int(lab.query('SELECT COUNT(*) FROM permission_audit', db)) == audits, '登记已触发实际授权')
    receipt = send('execute', *client.execution(path, review, envelope), csrf=token('csrf2'))
    result = 'SAVED' if path.endswith('/status') else 'CHANGED'
    client.check_receipt(review, receipt, 'CLOSED', result, operation_id)
    evidence = send('result', *client.lookup_request(receipt))
    client.check_receipt(review, evidence, 'CLOSED', result, operation_id)
    check(evidence == receipt, '已提交的终态回执不一致')
    verify_state(lab, db, review, receipt, prior)
    check(int(lab.query('SELECT COUNT(*) FROM permission_audit', db)) == audits + 1, '权限审计应仅一条')
    rows = lab.query("""SELECT action,confirmation_type,account_count,effective_count
        FROM reference_grant_confirmation ORDER BY id""", db).splitlines()
    check(len(rows) == confirms + (kind != 'NONE'), '确认流水数量错误')
    if kind != 'NONE':
        check(rows[-1].split('\t') == [review['action'], kind, str(members), str(members * 9 // 10)],
              '确认影响范围错误')
    confirm_costs(name, windows, members, kind, version)


def distribution(lab, db, rid, size):
    check(rid.isdecimal() and db in (DB, FRESH), '未知样本')
    actual = lab.query(f"""SELECT s.subject_id,a.status FROM permission_subject_role s
             JOIN user_account a ON a.id=s.subject_id WHERE s.role_id={rid} ORDER BY s.subject_id""", db)
    expected = [str(12343 + i) + '\t' + ('DISABLED' if i % 100 == 0 else 'NORMAL')
                for i in range(10, size + 1, 10)]
    check(actual.splitlines() == expected, '实际人员或资格分布不符')
    return hashlib.sha256(actual.encode()).hexdigest()


def canonical(value):
    """独立实现冻结类型的子集，只在此合成样本内核对持久确认值。"""
    if value is None:
        return b'n'
    if value is Ellipsis:
        return b'x'
    if type(value) is bool:
        return b'b1' if value else b'b0'
    if isinstance(value, list):
        return b'[' + b''.join(map(canonical, value)) + b']'
    check(type(value) in (str, int), '核对值类型无效')
    data = str(value).encode()
    return (b'i' if type(value) is int else b's') + str(len(data)).encode() + b':' + data


def verify_confirmation(lab, db, rid, pid, size):
    """按独立种子、完整主库事实复算，不能从应用给出的人数或摘要反推集合。"""
    def digest(value):
        return hashlib.sha256(canonical(value)).hexdigest()

    rid, pid = int(rid), int(pid)
    role, name = lab.query(f'SELECT code,name FROM permission_role WHERE id={rid}', db).split('\t')
    title = lab.query(f'SELECT name FROM permission_definition WHERE id={pid}', db)
    label = f'{name}（{role}）'
    description = f'{title}（user:read）'
    ids = [12343 + i for i in range(10, size+1, 10)]
    expected = [(id_, 'DISABLED' if i % 10 == 0 else 'NORMAL', 2 if i % 10 == 0 else 1)
                for i, id_ in enumerate(ids, 1)]
    rows = lab.query(f"""SELECT b.subject_id,u.status,u.eligibility_version FROM permission_subject_role b
        JOIN user_account u ON u.id=b.subject_id
        WHERE b.scope_id=0 AND b.role_id={rid} ORDER BY b.subject_id""", db)
    check(rows.splitlines() == ['\t'.join(map(str, row)) for row in expected], '独立对照与逐人资格或归属不符')
    code = 'user:read'
    rule = [code, True, True]
    people = [[i, [rid], status, version, ['NONE', 'NONE', 0], [code] if version == 1 else ...,
               ..., ...] for i, status, version in expected]
    hashes = [[rid, digest(['role-members-v4', rid, ids])]]
    common = [[rule], people, hashes]
    result = []
    for binding in (True, False):
        action = 'BIND_PERMISSION' if binding else 'ENABLE_ROLE'
        target = [action, None, rid, pid if binding else None]
        definition = [code, True] if binding else None
        definitions = [] if binding else [[pid, code, True, rule]]
        roles = [[rid, role, name, binding, definitions]]
        text = label + (' → ' + description if binding else ' · 已停用')
        impact = ['GRANT' if binding else 'RESTORE', True, [code], False, *target[1:]]
        data = ['grant-account-v4', 12344, target, definition, roles, *common, text,
                'TEXT' if binding else 'CHECK', [code], [description], False, impact, size // 10, size * 9 // 100]
        result.append(digest(data))
    check(lab.query('SELECT scope_hash FROM reference_grant_confirmation ORDER BY id', db).splitlines() == result,
          '成员、来源、资格、范围或规范字节与独立期望不一致')
    emit(verifiedMembers=len(ids), independentRoleHashes=1, independentConfirmations=2)


def fixed_preview(lab, fd, actors, permission, baseline):
    """14 笔全部核清后才补独立样本。另取未关联的 100 人，避免原 R 来源改变本次增量。"""
    lab.assert_lab()
    admin = actors[0]
    rid = admin.role('wp05-fixed', [])
    check(rid.isdecimal() and permission.isdecimal(), '固定成员样本角色或权限无效')
    # 每十人的第九位与主组第十位互斥。只在专用合成库把其中 10 个未关联的普通账户设为停用。
    ids = [12342 + 10 * i for i in range(1, 101)]
    actual = lab.query("""SELECT a.id FROM user_account a LEFT JOIN permission_subject_role b ON b.subject_id=a.id
        WHERE a.id BETWEEN 12352 AND 13342 AND MOD(a.id-12342,10)=0 AND a.status='NORMAL'
          AND a.eligibility_version=1 AND b.role_id IS NULL ORDER BY a.id""", FRESH)
    check(list(map(int, actual.splitlines())) == ids, '固定成员候选已有角色或资格分布不符')
    changes = lab.query(f"""UPDATE user_account SET status='DISABLED',eligibility_version=2
        WHERE id BETWEEN 12352 AND 13342 AND MOD(id-12342,100)=0 AND status='NORMAL' AND eligibility_version=1;
        SELECT ROW_COUNT();
        INSERT INTO permission_subject_role(scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
        SELECT 0,id,{rid},NOW(6),12344,NOW(6),12344 FROM user_account
        WHERE id BETWEEN 12352 AND 13342 AND MOD(id-12342,10)=0;
        SELECT ROW_COUNT()""", FRESH)
    check(changes.splitlines() == ['10', '100'], '固定成员样本行数错误')
    actual = lab.query(f"""SELECT a.id,a.status FROM permission_subject_role b
        JOIN user_account a ON a.id=b.subject_id WHERE b.role_id={rid} ORDER BY a.id""", FRESH)
    expected = [str(uid) + '\t' + ('DISABLED' if i % 10 == 0 else 'NORMAL') for i, uid in enumerate(ids, 1)]
    check(actual.splitlines() == expected, '固定成员样本实际归属与资格错误')
    path = f'{ROLES}/{rid}/permissions/{permission}'
    read = measured(client.request, admin, 'GET', client.review_path(path), timeout=900)
    review, window = call_window(lab, FRESH, fd, actors, 'FIXED', 'review', 100, read, baseline)
    client.check_review(path, review, True, version='3.3')
    admin.web.secret_values.add(review['predecessor'])
    check(review['kind'] == 'TEXT' and review['preview']['accounts'] == 100
          and review['preview']['effective'] == 90, '固定成员影响不符')
    check_batches('FIXED', 'review', window, 100, True)
    check(lab.query('SELECT COUNT(*),COUNT(active) FROM reference_grant_operation', FRESH) == '14\t0',
          '独立读样本产生额外登记或未决')
    emit(fixedUsers=10000, fixedMembers=100, disabled=10, fixedSeed=hashlib.sha256(actual.encode()).hexdigest())


def run_size(lab, db, jar, size, version):
    with host(lab, jar, db) as (actors, fd):
        admin = actors[0]
        rid = fixture(lab, db, admin, size)
        items = admin.catalog()
        d, r = items['user:directory:read'], items['user:read']
        check(not d['sensitive'] and r['sensitive'], '新装策略错误')
        members = size // 10
        role = f'{ROLES}/{rid}'
        directory = role + '/permissions/' + d['id']
        full = role + '/permissions/' + r['id']
        seed = distribution(lab, db, rid, size)
        emit(users=size, members=members, disabled=members // 10, seed=seed)
        _, baseline = call_window(lab, db, fd, actors, 'CONTROL', 'pair', members)
        check(baseline['calls'].get('scopeRevision') == 1, '双伴随应有一次独立仓库读取')
        # 每次都用可靠协议复原，没有额外删除、清空历史和未决记录的步骤。
        for label, path, enable, kind, pair in (
                ('D', directory, True, 'NONE', False),
                ('UNDO', directory, False, 'NONE', False),
                ('DPAIR', directory, True, 'NONE', True),
                ('UNBIND', directory, False, 'NONE', True),
                ('FULL', full, True, 'TEXT', True),
                ('DISABLE', role + '/status', False, 'NONE', False),
                ('RESTORE', role + '/status', True, 'CHECK', True)):
            emit(begin=label, users=size)
            operation(lab, db, fd, actors, members, label, path, enable, kind, version, baseline if pair else None)
            held = admin.call('GET', role + '/permissions')
            expected = [r['code']] if path != directory else [d['code']] if enable else []
            check([p['code'] for p in held] == expected, '目标角色实际权限不正确')
            check(lab.query(f'SELECT enabled FROM permission_role WHERE id={rid}', db)
                  == ('0' if label == 'DISABLE' else '1'), '角色状态与预期不符')
            check(seed == distribution(lab, db, rid, size), '操作前后角色成员或资格不相符')
        if version == '3.3':
            verify_confirmation(lab, db, rid, r['id'], size)
        emit(verified=size, grants=7, terminals=7, confirmations=2)
        if version == '3.3' and size == 10000:
            fixed_preview(lab, fd, actors, r['id'], baseline)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('--version', choices=['3.2', '3.3'], required=True, help='实包版本，分别核旧分页或新批读')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    java = run(['java', '-version'])
    success(java, '核对 Java')
    emit(phase=args.version, app=sha(args.jar), bootstrap=sha(args.tool), manifest=sha(args.delivery / 'manifest.txt'),
         driver=sha(Path(__file__)), harness=sha(Path(__file__).with_name('wp05_reliability_cost.py')),
         client=sha(Path(client.__file__)), python=platform.python_version(), arch=platform.machine(),
         jvm=java.stderr.splitlines()[0])
    with tempfile.TemporaryDirectory(prefix='wp05-grant-op-') as work:
        lab = Lab(work)
        try:
            launch(lab)
            lab.s['first_id'] = 12344
            lab.save()
            lab.provision(args.delivery)
            deploy(lab, args)
            lab.query("""UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME IN
                      ('events_statements_history_long','events_transactions_current','events_transactions_history_long')""")
            for db, size in ((DB, 1000), (FRESH, 10000)):
                run_size(lab, db, args.jar, size, args.version)
                check(connections(lab) == (0, 0, 0), 'JVM 退出后仍持有连接')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                emit(cleanup=True)


if __name__ == '__main__':
    main()
