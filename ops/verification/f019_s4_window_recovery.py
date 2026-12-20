"""保留期内的未决恢复。仅由本机独占库入口调用，回执和关联键仅在进程内核对。"""
import secrets

from f019_s4_facts import SEARCH, fixture
from role02_cost import PREFERENCE, host
from t04_mysql import check
from t04_r02 import FRESH, ROLES, USERS
from ux_r3_history import AFTER, HISTORY, RECENT, cursor, item
from wp05_auth import DIRECTORY, READ, without_system_permission
from wp05_reliability_client import (
    OPS, check_receipt, lookup, lookup_request, preview, register, registration, request
)
from wp05_reliability_http import by_key, conflict, counts, search, stop, stop_body


VIEW = 'X-Grant-View'
RETAINED = {VIEW: 'retained'}
PENDING = {VIEW: 'pending'}


def role_target(client, index, *, employee=None):
    """真实创建独立普通角色。反向收权登记不挤占正向授权配额。"""
    code = f'window-{index}'
    role = client.role(code, [])
    path = f'{USERS}/{employee}/roles/{role}' if employee else f'{ROLES}/{role}/status'
    return preview(client, path, False), dict(code=code, name=code)


def pending_items(lab, client):
    """一笔登记应答丢失，另一笔在受理后中断。只有时点及中断阶段在独占库内构造。"""
    review, label = role_target(client, 0)
    body = registration(review)
    key = body['registrationKey']
    client.web.secret_values.add(key)
    request(client, 'POST', OPS, body, discard=True)
    lab.assert_lab()
    initial = int(review['target']['roleId'])
    check(lab.query(f"""UPDATE reference_grant_operation SET created_at=created_at-INTERVAL 10 MINUTE
        WHERE actor_id=12344 AND scope_id=0 AND slot='R' AND family='ROLE_STATUS' AND key1={initial}
        AND active=1 AND claimed_at IS NULL; SELECT ROW_COUNT()""", FRESH) == '1', '过期未受理样本不符')
    rows = []
    for index in range(1, 22):
        action, role = role_target(client, index)
        envelope = register(client, action)
        rows.append(item(envelope['receipt'], role))
    pending = rows[-1]['receipt']
    stale = stop_body(client, pending)
    target = int(pending['target']['roleId'])
    check(lab.query(f"""UPDATE reference_grant_operation SET claimed_at=created_at
        WHERE actor_id=12344 AND scope_id=0 AND slot='R' AND family='ROLE_STATUS' AND key1={target}
        AND active=1 AND claimed_at IS NULL; SELECT ROW_COUNT()""", FRESH) == '1', '受理中断样本不符')
    claimed = lookup(client, pending)
    check_receipt(pending, claimed, 'CLAIMED', None, pending['operationId'])
    rows[-1]['receipt'] = claimed
    # 只有一笔未决涉及员工，不能借此把同页之外的已结目标带入目录。
    subject = client.create('window.agent', secrets.token_hex(20))
    check(subject.isdecimal() and subject != '330001', '待核员工与已结样本重复')
    employee, role = role_target(client, 22, employee=subject)
    rows.append(item(register(client, employee)['receipt'], role))
    rows.reverse()
    check(counts(lab)[3:] == (1023, 1000), '真实登记数量不符')
    return rows, (review, label, key), (claimed, envelope['registrationKey'], stale)


def move_boundary(lab, client, old, unknown):
    """将千条合成已结移至更近的同一微秒，原 A 定位仍然有效，未决不能被更新的终态挤出。"""
    before = request(client, 'GET', HISTORY, headers=RETAINED)
    check(before == dict(view='retained', position='first', items=old[:20], hasNext=True), '未决排序错误')
    anchor = cursor(old[19])
    second = request(client, 'GET', HISTORY, headers={**RETAINED, AFTER: anchor})
    check(second['items'][:2] == old[20:] and second['position'] == 'after', '原 A 定位未覆盖余项')
    lab.assert_lab()
    shifted = lab.query("""SET @new_time=NOW(6);
        UPDATE reference_grant_operation SET created_at=@new_time, closed_at=IF(slot='R',@new_time,NULL)
        WHERE scope_id=0 AND actor_id=12344 AND family='SUBJECT_ROLE' AND key1=330001 AND key2=400001;
        SELECT ROW_COUNT()""", FRESH)
    check(shifted == '2000', '合成登记及终态未整体移至真实未决之后')
    review, label, key = unknown
    receipt = by_key(client, key)
    check_receipt(review, receipt, 'PENDING', None)
    client.web.secret_values.add(receipt['operationId'])
    check(lookup(client, receipt) == receipt, '丢失登记响应后按号与按键不一致')
    old.append(item(receipt, label))
    for path in (HISTORY, SEARCH+'mode=fast&position=after'):
        for headers in ({}, RETAINED):
            page = request(client, 'GET', path, headers={**headers, AFTER: anchor})
            echo = dict(view='retained', position='after') if headers else {}
            if path != HISTORY:
                echo.update(mode='fast', position='after')
            matches = page['items']
            check(page == dict(items=matches, hasNext=True, **echo) and len(matches) == 20
                  and matches[:3] == old[20:] and all(r['receipt']['state'] == 'CLOSED' for r in matches[3:])
                  and [cursor(r) for r in matches] == [cursor(r) for r in second['items']],
                  '已结日期变化破坏待核优先、原定位或续页回显')
    return receipt


def pending_pages(client, rows, *, directory=True):
    """所有未决单独续查，当前人员仅能出现在有权且入页的那一页。"""
    for start in range(0, max(1, len(rows)), 20):
        headers = {**PENDING, **PREFERENCE}
        if start:
            headers[AFTER] = cursor(rows[start-1])
        page = rows[start:start+20]
        users = []
        if directory:
            for row in page:
                subject = row['receipt']['target']['subjectId']
                if subject:
                    users.append(dict(userId=subject, username='window.agent', nickname='window.agent'))
        actual = request(client, 'GET', HISTORY, headers=headers)
        check(actual == dict(view='pending', position='after' if start else 'first', items=page,
                             hasNext=len(rows) > start+20, currentUsers=users),
              '待核顺序、状态、目录或回显不符')
    if rows:
        end = request(client, 'GET', HISTORY, headers={**PENDING, AFTER: cursor(rows[-1])})
        check(end == dict(view='pending', position='after', items=[], hasNext=False), '待核列表不得带入已结')


def primary(lab, rows):
    """用不同于接口的主库事实逐一核对所有未决，包含最早的过期记录。"""
    facts = lab.query("""SELECT LOWER(HEX(operation_id)),IF(claimed_at IS NULL,'PENDING','CLAIMED')
        FROM reference_grant_operation WHERE scope_id=0 AND actor_id=12344 AND slot='R' AND active=1
        ORDER BY created_at DESC,row_seq DESC""", FRESH).splitlines()
    check([line.split('\t') for line in facts] ==
          [[r['receipt']['operationId'], r['receipt']['state']] for r in rows], '主库未决或次序不符')


def check_retained(client, unresolved, total, latest=None):
    """普通列表首读待核优先。全部有权登记计入统计，旧协议仍不增字段。"""
    first = dict(items=unresolved[:20], hasNext=True)
    check(request(client, 'GET', HISTORY) == first, '未选视图的旧协议或顺序变化')
    check(request(client, 'GET', HISTORY, headers=RETAINED) ==
          dict(**first, view='retained', position='first'), '首读待核优先或回显错误')
    check(request(client, 'GET', SEARCH+'mode=fast&position=first', headers=RETAINED) ==
          dict(**first, view='retained', mode='fast', position='first'), '快速查询首读不符')
    check(request(client, 'GET', SEARCH+'mode=exact&page=1', headers=RETAINED) ==
          dict(**first, view='retained', mode='exact', page='1', total=str(total),
               totalPages=str((total+19)//20), outOfRange=False), '精确页首读或完整计数不符')
    if latest:
        page = request(client, 'GET', HISTORY, headers={**RETAINED, AFTER: cursor(unresolved[19])})
        check(page['items'][:len(unresolved)-19] == [*unresolved[20:], latest],
              '最新已结项未紧跟在最后一笔未决之后')


def authority(lab, client, old, inside, unknown_key):
    """在同一会话撤回动作、目录资格再恢复。待核定位和单笔查证各自复核。"""
    with without_system_permission(lab, READ), without_system_permission(lab, DIRECTORY):
        pending_pages(client, [inside, *old], directory=False)
    with without_system_permission(lab, 'role:disable'):
        pending_pages(client, old[:1])
        page = request(client, 'GET', HISTORY, headers=RETAINED)
        check(page['items'][0] == old[0] and len(page['items']) == 20
              and all(r['receipt']['action'] == 'REVOKE_ROLE' for r in page['items']), '失权后披露原动作')
        check(request(client, 'GET', SEARCH+'mode=exact&page=1', headers=RETAINED)['total'] == '1001',
              '失权后的统计仍包含停用角色')
        conflict(client, 'CHANGED', 'GET', HISTORY, None, {**PENDING, AFTER: cursor(old[1])})
        for args in (lookup_request(old[-1]['receipt']), ('GET', search('active', old[-1]['receipt']))):
            check(request(client, *args, expect=403) == 'PERMISSION_ACCESS_DENIED', '失权仍能找回原申请')
        check(by_key(client, unknown_key, expect=403) == 'PERMISSION_ACCESS_DENIED', '登记键未重新核权')
        with without_system_permission(lab, 'user:role:manage'):
            pending_pages(client, [])
            check(request(client, 'GET', HISTORY, headers=RETAINED) ==
                  dict(view='retained', position='first', items=[], hasNext=False), '失权后仍披露列表')
    pending_pages(client, [inside, *old])


def recovery(lab, service, result):
    closed = fixture(lab, 'same', 1000)
    result['checks'] = []
    with host(lab, service, lab.s['first']) as client:
        old, unknown, interrupted = pending_items(lab, client)
        expired = move_boundary(lab, client, old, unknown)
        claimed, claim_key, stale = interrupted
        primary(lab, old)
        check_retained(client, old, len(closed)+len(old))
        first = request(client, 'GET', HISTORY, headers={**RETAINED, **PREFERENCE})
        employee = old[0]['receipt']['target']['subjectId']
        user = dict(userId=employee, username='window.agent', nickname='window.agent')
        check(first == dict(view='retained', position='first', items=old[:20], hasNext=True,
                            currentUsers=[user]), '未决首页目录投影与当前页不符')
        check(request(client, 'GET', search('recent', expired)) == [expired], '指定资源未找回更早未决')
        check(by_key(client, claim_key) == claimed, '受理中断后登记键未找回原申请')
        result['checks'].append('retained-receipt-and-key')
        review, role = role_target(client, 23)
        inside = item(register(client, review)['receipt'], role)
        review, role = role_target(client, 24)
        latest = item(stop(client, register(client, review)['receipt']), role)
        baseline = counts(lab)
        check(baseline[3:] == (1025, 1001), '登记和终态基数不符')
        check_retained(client, [inside, *old], baseline[3], latest)
        primary(lab, [inside, *old])
        pending_pages(client, [inside, *old])
        authority(lab, client, old, inside, unknown[2])
        check_retained(client, [inside, *old], baseline[3], latest)
        conflict(client, 'CHANGED', 'POST', OPS+'/seal', stale)
        check(counts(lab) == baseline and lookup(client, claimed) == claimed, '原阶段冲突或查证改写了事实')
        result.update(ledgerBefore=baseline, pendingBefore=1+len(old), originalPending=len(old))
        result['checks'].append('pending-pages-revocation-restoration-and-stale-stop')
        # 仅发一次正式停止，分别核对未执行与已封存。丢失停止响应时只用原号及登记键找回。
        for original, key, expected in [(expired, unknown[2], 'NOT_EXECUTED'), (claimed, claim_key, 'SEALED')]:
            final = stop(client, original, expected, discard=expected == 'NOT_EXECUTED')
            check(by_key(client, key) == final, '停止后回执与登记键结果不一致')
            conflict(client, 'CHANGED', 'GET', HISTORY, None, {**PENDING, AFTER: 'A'+original['operationId']})
        remaining = [r for r in old if r['receipt'] not in (expired, claimed)]
        primary(lab, [inside, *remaining])
        pending_pages(client, [inside, *remaining])
        check_retained(client, [inside, *remaining], baseline[3], latest)
        results = lab.query("""SELECT t.result,COUNT(*) FROM reference_grant_operation t
            JOIN reference_grant_operation r ON r.operation_id=t.operation_id AND r.slot='R'
            WHERE t.slot='T' AND t.reason='STOP' AND r.actor_id=12344 AND r.closed_at IS NOT NULL
              AND r.active IS NULL AND t.actor_id=r.actor_id AND t.family=r.family AND t.key1=r.key1
              AND t.key2=r.key2 AND t.action=r.action AND t.basis_hash IS NOT NULL
            GROUP BY t.result ORDER BY t.result""", FRESH)
        check(results.split() == ['NOT_EXECUTED', '2', 'SEALED', '1'], '停止终态与主库登记不匹配')
        check(lab.query("""SELECT COUNT(*) FROM permission_role WHERE scope_id=0 AND enabled=1
            AND code LIKE 'window-%'""", FRESH) == '25', '停止或封存不应实际停用角色')
        check(counts(lab) == (*baseline[:4], baseline[4]+2), '停止或封存发生额外登记、写入或审计')
        result.update(ledgerAfter=counts(lab), pendingAfter=1+len(remaining), notExecuted=2, sealed=1)
        result['checks'].append('actual-stops-receipts-and-primary')


def pending_prefix(lab, closed, original):
    """在独占新库对千个不同资源各追加一条反向登记，原已结 R/T 不变。真实申请排在未决末位。"""
    lab.assert_lab()
    check(counts(lab)[3:] == (1001, 1000), '批量未决需要单笔真实登记和千笔已结')
    added = lab.query("""
        SET @stamp=NOW(6);
        INSERT INTO reference_grant_operation
          (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,protocol,action,expected,
           confirmation_type,parameter_hash,predecessor,created_at,claimed_at)
          SELECT RANDOM_BYTES(16),'R',0,family,key1,key2,actor_id,RANDOM_BYTES(16),'grant-v1','REVOKE_ROLE',0,
                 'NONE',RANDOM_BYTES(32),operation_id,@stamp,IF(MOD(key1,2)=0,@stamp,NULL)
            FROM reference_grant_operation
           WHERE actor_id=12344 AND scope_id=0 AND slot='R' AND family='SUBJECT_ROLE'
             AND key1 BETWEEN 330001 AND 331000 AND key2=key1+70000 AND closed_at IS NOT NULL
           ORDER BY row_seq;
        SELECT ROW_COUNT()""", FRESH)
    check(added == '1000', '未决前缀构造数量不符')
    records = lab.query("""SELECT LOWER(HEX(operation_id)),key1,key2,
            IF(claimed_at IS NULL,'PENDING','CLAIMED'),LOWER(HEX(predecessor))
        FROM reference_grant_operation WHERE actor_id=12344 AND scope_id=0 AND slot='R' AND active=1
        ORDER BY created_at DESC,row_seq DESC""", FRESH).splitlines()
    rows = [line.split('\t') for line in records]
    check(len(rows) == 1001 and rows[-1][0] == original['operationId'] and rows[-1][3] == 'PENDING',
          '真实申请未排在第 1001 位')
    for (_, subject, role, state, predecessor), (op, _, uid, rid) in zip(rows[:-1], closed, strict=True):
        check((subject, role, predecessor) == (uid, rid, op)
              and state == ('CLAIMED' if int(uid) % 2 == 0 else 'PENDING'), '登记前序、资源或状态不符')
    return rows


def pending_edge(client, rows, rank, pending, more):
    """第 980 笔仍能定位 20 项。第 21 笔仅决定是否有后续，不能据此取第 51 页。"""
    headers = (PENDING if pending else RETAINED).copy()
    if rank:
        headers[AFTER] = 'A'+rows[rank-1][0]
    data = request(client, 'GET', HISTORY, headers=headers)
    items = data['items']
    check(data == dict(view=headers[VIEW], position='after' if rank else 'first', items=items, hasNext=more)
          and len(items) == 20, '未决页形状、后续事实或回显不符')
    for actual, (op, subject, role, state, _) in zip(items, rows[rank:rank+20], strict=True):
        receipt = actual['receipt']
        target = dict(subjectId=subject, roleId=role, permissionId=None)
        check_receipt(dict(action='REVOKE_ROLE', target=target), receipt, state, None, op)
        check(actual == item(receipt), '旧登记无目标快照，不能补入当前名称')
    return items


def pending_limit(lab, service, result):
    """单独核验千笔未决之外仍可按号、按键及同资源找回和停止，绝不在列表重放提交。"""
    closed = fixture(lab, 'both', 1000)
    with host(lab, service, lab.s['first']) as client:
        review, label = role_target(client, 0)
        envelope = register(client, review)
        real, key = envelope['receipt'], envelope['registrationKey']
        rows = pending_prefix(lab, closed, real)
        ledger = counts(lab)
        check(ledger[3:] == (2001, 1000), '独立未决库登记或终态异常')
        pending_edge(client, rows, 0, True, True)
        pending_edge(client, rows, 979, True, True)
        tail = pending_edge(client, rows, 980, True, True)
        check(pending_edge(client, rows, 980, False, True) == tail, '普通页末与未决页末不一致')
        check(request(client, 'GET', RECENT+'?pageNumber=50') == [r['receipt'] for r in tail]
              and request(client, 'GET', RECENT+'?pageNumber=51') == [], '旧物理页跨过第 50 页')
        for page in (50, 51):
            data = request(client, 'GET', SEARCH+'mode=exact&page='+str(page), headers=RETAINED)
            check(data == dict(view='retained', mode='exact', page=str(page), total='2001', totalPages='101',
                               hasNext=page == 50, outOfRange=page == 51, items=tail if page == 50 else []),
                  '未决与已结完整总数、可跳范围或后续事实不符')
        for rank in (981, 999, 1000, 1001):
            anchor = 'A'+rows[rank-1][0]
            for view in (PENDING, RETAINED, {}):
                conflict(client, 'CHANGED', 'GET', HISTORY, None, {**view, AFTER: anchor})
            conflict(client, 'CHANGED', 'GET', SEARCH+'mode=fast&position=after', None,
                     {**RETAINED, AFTER: anchor})
        with without_system_permission(lab, 'role:disable'):
            pending_edge(client, rows, 980, True, False)
            check(by_key(client, key, expect=403) == 'PERMISSION_ACCESS_DENIED', '原键失权仍披露')
        with without_system_permission(lab, 'user:role:manage'):
            # 原第 1001 项升至第 1 项。相反，原第 980 项虽然存在，已经无权用作锚。
            pending_pages(client, [item(real, label)])
            conflict(client, 'CHANGED', 'GET', HISTORY, None, {**PENDING, AFTER: 'A'+rows[979][0]})
        pending_edge(client, rows, 980, True, True)
        check(lookup(client, real) == by_key(client, key) == real
              and request(client, 'GET', search('recent', real)) == [real]
              and counts(lab) == ledger, '页外原号、登记键、资源查证或只读账目不符')
        final = stop(client, real, discard=True)
        check(by_key(client, key) == final, '停止应答丢失后无法按键恢复')
        pending_edge(client, rows, 980, True, False)
        conflict(client, 'CHANGED', 'GET', HISTORY, None, {**PENDING, AFTER: 'A'+real['operationId']})
        facts = lab.query("""SELECT COUNT(*),SUM(claimed_at IS NOT NULL) FROM reference_grant_operation
            WHERE actor_id=12344 AND scope_id=0 AND slot='R' AND active=1;
            SELECT COUNT(*) FROM reference_grant_operation r JOIN reference_grant_operation t
              ON t.operation_id=r.operation_id AND t.slot='T' AND t.actor_id=r.actor_id AND t.key1=r.key1
             AND t.scope_id=r.scope_id AND t.family=r.family AND t.key2=r.key2 AND t.action=r.action
            WHERE r.slot='R' AND r.scope_id=0 AND r.actor_id=12344 AND r.family='ROLE_STATUS'
              AND r.closed_at IS NOT NULL AND t.reason='STOP' AND t.result='NOT_EXECUTED' AND t.basis_hash IS NOT NULL;
            SELECT COUNT(*) FROM permission_role WHERE scope_id=0 AND enabled=1 AND code='window-0'""", FRESH)
        check(facts.split() == ['1000', '500', '1', '1'] and counts(lab) == (*ledger[:4], 1001),
              '页外停止后未决数、停止终态、审计或角色状态不符')
        result.update(ledgerBefore=ledger, ledgerAfter=counts(lab), pendingBefore=1001, pendingAfter=1000,
                      claimed=500, acceptedRanks=[979, 980], rejectedRanks=[981, 999, 1000, 1001],
                      checks=['physical-exact-fast-pending', 'denial-restoration', 'lookup-key-active-stop'])
