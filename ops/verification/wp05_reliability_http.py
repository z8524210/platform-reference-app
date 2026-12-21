"""WP05 grant-v1 单管理员真实 HTTP 验证。仅运行指定发行物，每次创建独占临时 MySQL。"""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import secrets
import tempfile
from urllib.parse import urlencode

from t04_mysql import LOGIN, Lab, check, run, success
from t04_r02 import Browser, CAT, CONTEXT, FRESH, PAGE, ROLES, USERS, start
from t05 import deploy, pair, proposal, scope
from wp05_auth import DIRECTORY, READ, UPDATE, context, person, without_system_permission
from wp05_grant_cost import connections
from wp05_reliability_client import (
    OPS, check_receipt, check_registration, execution, lookup, lookup_request,
    preview, register, registration, request, review_path
)


def conflict(client, reason, *args):
    code = request(client, *args, expect=409)
    check(code == 'REFERENCE_GRANT_' + reason, '冲突原因不符，预期 ' + reason + '，实际 ' + str(code))


def counts(lab):
    return tuple(map(int, lab.query("""
        SELECT (SELECT COUNT(*) FROM permission_audit), (SELECT COUNT(*) FROM reference_grant_confirmation),
               (SELECT COUNT(*) FROM audit_event), (SELECT COUNT(*) FROM reference_grant_operation WHERE slot='R'),
               (SELECT COUNT(*) FROM reference_grant_operation WHERE slot='T')""", FRESH).split()))


def by_key(client, key, **options):
    return request(client, 'GET', OPS + '/result', headers={'X-Grant-Registration': key}, **options)


def search(endpoint, review):
    params = {k: v for k, v in review['target'].items() if v is not None}
    return OPS + '/' + endpoint + '?' + urlencode(dict(action=review['action'], **params))


def stop_body(client, pending):
    active = request(client, 'GET', search('active', pending))
    check(active['receipt'] == pending and active['credential'] and set(active) == {'receipt', 'credential'},
          '处置定位与原活动项不一致')
    client.web.secret_values.add(active['credential'])
    return dict(action=pending['action'], target=pending['target'], operationId=pending['operationId'],
                state=pending['state'], credential=active['credential'], reason='STOP')


def stop(client, pending, result='NOT_EXECUTED', *, discard=False):
    reply = request(client, 'POST', OPS + '/seal', stop_body(client, pending), discard=discard)
    receipt = lookup(client, pending)
    check_receipt(pending, receipt, 'CLOSED', result, pending['operationId'])
    check(discard or receipt == reply, '封存后回查不符')
    return receipt


def finish(client, review, envelope, expected, reply):
    pending = envelope['receipt']
    receipt = lookup(client, pending)
    check_receipt(review, receipt, 'CLOSED', expected, pending['operationId'])
    check(receipt == reply and receipt == by_key(client, envelope['registrationKey']),
          '按号、按登记键和即时回执不符')
    recent = request(client, 'GET', search('recent', review) + '&pageNumber=1')
    check(0 < len(recent) <= 20 and recent[0] == receipt
          and all(item['target'] == review['target'] for item in recent), '最近办理记录越界或次序不符')
    return receipt


def complete(client, path, kind, enable=True, *, expected=None, wrong_first=False):
    """真实执行。错误包与后续正确包是受控复制、篡改反例，正常客户端绝不重发业务。"""
    review = preview(client, path, enable)
    check(review['kind'] == kind, '预览风险等级不符 ' + review['action'])
    envelope = register(client, review)
    args = execution(path, review, envelope)
    if wrong_first:
        method, url, body, headers = args
        wrong = dict(answer='确认', fingerprint=review['fingerprint'] or secrets.token_hex(32))
        if path.endswith('/status'):
            wrong = dict(enabled=enable, confirmation=wrong)
        conflict(client, 'MISMATCH', method, url, wrong, headers)
        check(lookup(client, envelope['receipt']) == envelope['receipt'], '错误答案消耗了执行资格或续期')
    expected = expected or ('SAVED' if path.endswith('/status') else 'CHANGED')
    if wrong_first and kind in ('NOTICE', 'CHECK'):
        # S01 两个合法业务选项不能互换。同次登记即使错选先到也仅正确选择可生效。
        wrong_answer = dict(answer='CHECK' if kind == 'NOTICE' else 'NOTICE', fingerprint=review['fingerprint'])
        invalid = dict(enabled=enable, confirmation=wrong_answer) if path.endswith('/status') else wrong_answer
        csrf = client.call('GET', '/api/auth/csrf')['token']
        _, reply = pair(lambda: conflict_with_csrf(client, method, url, invalid, headers, csrf),
                        lambda: request(client, *args, csrf=csrf))
        return finish(client, review, envelope, expected, reply)
    return finish(client, review, envelope, expected, request(client, *args))


def conflict_with_csrf(client, method, url, body, headers, csrf):
    """同一时点起跑，避免把准备请求的耗时算作受理竞争。"""
    check(request(client, method, url, body, headers, expect=409, csrf=csrf) == 'REFERENCE_GRANT_MISMATCH',
          '确认选项混用未被拒绝')


def require_bound(lab, role, permission, expected):
    actual = lab.query(f"""SELECT COUNT(*) FROM permission_role_permission WHERE scope_id=0
        AND role_id={int(role)} AND permission_id={int(permission)}""", FRESH)
    check(int(actual) == int(expected), '实际角色授权状态不正确')


def old_protocol(lab, admin, paths):
    """每个旧方向都必须在办理前停止，另从本批合成库核对配置本身。"""
    def state():
        return (counts(lab), lab.query("""
            SELECT role_id,permission_id FROM permission_role_permission ORDER BY role_id,permission_id;
            SELECT subject_id,role_id FROM permission_subject_role ORDER BY subject_id,role_id;
            SELECT id,enabled FROM permission_role ORDER BY id;
            SELECT id,enabled FROM permission_definition ORDER BY id
            """, FRESH))

    original = state()
    baseline = counts(lab)
    for path in paths:
        legacy = request(admin, 'GET', path + '/impact')
        review = preview(admin, path)
        check(legacy == review['preview'] and 'predecessor' not in legacy, '旧预览改变语义或携带办理资格')
        incomplete = registration(review)
        del incomplete['predecessor']
        request(admin, 'POST', OPS, incomplete, expect=400)
        if path.endswith('/status'):
            for value in (False, True):
                conflict(admin, 'PROTOCOL_REQUIRED', 'PUT', path, dict(enabled=value))
                check(state() == original, '旧状态写改变配置或流水')
        else:
            for method in ('PUT', 'DELETE'):
                conflict(admin, 'PROTOCOL_REQUIRED', method, path)
                check(state() == original, '旧关系写改变配置或流水')
    check(counts(lab) == baseline, '旧八方向发生写入')
    print('PASS 旧八向授权写均 409 PROTOCOL_REQUIRED，登记、确认、审计不变')


def expansion_authority(lab, admin, paths):
    """四种正向动作均在办理前和登记后分开失权。用完好的本次登记单独验证执行门禁。"""
    before = counts(lab)
    actions = ('role:permission:manage', 'user:role:manage', 'role:enable', 'permission:status:manage')
    for path, action in zip(paths, actions, strict=True):
        review = preview(admin, path)
        with without_system_permission(lab, action):
            request(admin, 'GET', review_path(path), expect=403)
            request(admin, 'POST', OPS, registration(review), expect=403)
        envelope = register(admin, review)
        pending = envelope['receipt']
        with without_system_permission(lab, action):
            request(admin, *execution(path, review, envelope), expect=403)
            request(admin, *lookup_request(pending), expect=403)
        check(lookup(admin, pending) == pending, '正向动作失权后被受理或办结')
        stop(admin, pending)
    check(counts(lab) == (*before[:3], before[3]+4, before[4]+4), '失权期间产生业务或缺少停止记录')
    print('PASS 正向四动作分别失权，预览、登记、已登记执行和查证均 403，恢复后本人核对原项并停止')


def races(lab, admin, other, path, alternate):
    """无历史初值、复制报文、伪造、不同会话、竞争及 ABA。"""
    second = Browser(admin.web, LOGIN, lab.s['first'])
    baseline = counts(lab)
    a, b = preview(admin, path), preview(admin, path)
    check(a['kind'] == b['kind'] == 'NONE', '普通绑定应为 NONE')
    body = registration(a)
    second_body = registration(b)
    wrong = dict(body, target={**a['target'], 'roleId': '01'})
    request(admin, 'POST', OPS, wrong, expect=400)
    request(admin, 'POST', OPS, dict(body, registrationKey='0' * 32), expect=400)
    for invalid in ('f' * 144, secrets.token_hex(72)):
        conflict(admin, 'STALE', 'POST', OPS, dict(body, predecessor=invalid))
    check(counts(lab) == baseline, '畸形或伪造的前序写入了数据')
    # 不同关联键竞争同一无历史资源。只有取得首次回执的一方才能继续。
    csrf = admin.call('GET', '/api/auth/csrf')['token']
    outcomes = pair(lambda: request(admin, 'POST', OPS, body, expect=(200, 409), csrf=csrf),
                    lambda: request(admin, 'POST', OPS, second_body, expect=(200, 409), csrf=csrf))
    created, = [i for i, value in enumerate(outcomes) if isinstance(value, dict)]
    review, sent = (a, body) if created == 0 else (b, second_body)
    check(outcomes[1-created] == 'REFERENCE_GRANT_ACTIVE', '同资源重复登记未阻断')
    envelope = outcomes[created]
    check_registration(review, sent, envelope)
    pending = envelope['receipt']
    admin.web.secret_values.update((sent['registrationKey'], envelope['proof'], pending['operationId']))
    check(by_key(admin, sent['registrationKey']) == pending, '待办按键查证失败')
    duplicate = request(admin, 'POST', OPS, sent)
    check(duplicate == dict(envelope, created=False, proof=None), '重复登记补发了执行资格或登记内容改变')
    alt = preview(admin, alternate)
    conflict(admin, 'MISMATCH', 'POST', OPS, registration(alt, sent['registrationKey']))
    for direction in (True, False):
        conflict(admin, 'ACTIVE', 'GET', review_path(path, direction))
    method, url, data, headers = execution(path, review, envelope)
    request(admin, method, url, data, expect=400)
    request(admin, 'GET', OPS + '/result', expect=400)
    request(admin, 'GET', OPS + '/recent?pageNumber=1&pageNumber=2', expect=400)
    request(admin, 'GET', OPS + '/recent?actorId=1', expect=400)
    request(admin, 'GET', OPS + '/active', expect=400)
    request(admin, method, url, data, headers, expect=403, csrf=secrets.token_hex(32))
    request(admin, 'GET', OPS + '/result', headers={**lookup_request(pending)[3],
                                                   'X-Grant-Registration': sent['registrationKey']}, expect=400)
    conflict(admin, 'UNAVAILABLE', 'GET', OPS + '/result', None, {'X-Grant-Operation': secrets.token_hex(16)})
    conflict(other, 'UNAVAILABLE', *lookup_request(pending))
    check(by_key(other, sent['registrationKey'], expect=409) == 'REFERENCE_GRANT_UNAVAILABLE'
          and request(other, 'GET', OPS + '/recent') == [], '异人凭关联键或最近列表获取本人资料')
    request(other, method, url, data, headers, expect=403)
    conflict(second, 'MISMATCH', method, url, data, headers)
    check(lookup(second, pending) == pending, '重登后禁止查本人原操作')
    conflict(admin, 'MISMATCH', method, url, data, {**headers, 'X-Grant-Proof': secrets.token_hex(32)})
    conflict(admin, 'MISMATCH', method, review_path(alternate).removesuffix('/impact'), data, headers)
    conflict(admin, 'MISMATCH', method, url, dict(answer='CHECK', fingerprint=secrets.token_hex(32)), headers)
    conflict(admin, 'MISMATCH', 'DELETE', url, data, headers)
    check(lookup(admin, pending) == pending, '无效执行包改变原登记')
    check(counts(lab) == (*baseline[:3], baseline[3] + 1, baseline[4]), '执行前应只有一条登记')
    stop_request = stop_body(admin, pending)
    request(other, 'POST', OPS + '/seal', stop_request, expect=403)
    args = (method, url, data, headers)
    first, repeated = pair(lambda: request(admin, *args, csrf=csrf), lambda: request(admin, *args, csrf=csrf))
    check(first == repeated, '同号竞争返回不同终态')
    changed = finish(admin, review, envelope, 'CHANGED', first)
    check(counts(lab) == (baseline[0] + 1, *baseline[1:3], baseline[3] + 1, baseline[4] + 1),
          '同号并发未保证唯一办理、唯一终态与唯一审计')
    conflict(admin, 'CHANGED', 'POST', OPS + '/seal', stop_request)
    complete(admin, path, 'NONE', expected='UNCHANGED')
    complete(admin, path, 'NONE', False)
    complete(admin, path, 'NONE', False, expected='UNCHANGED')
    conflict(admin, 'STALE', 'POST', OPS, registration(review))
    check(lookup(admin, pending) == changed and request(admin, *args) == changed, '迟到包改变原结果')
    check(counts(lab) == (baseline[0]+2, *baseline[1:3], baseline[3]+4, baseline[4]+4),
          '无变化或迟到包重复写入审计或终态')
    print('PASS 无历史双键并发、同键异参、伪造、重登、异人、同号重复执行、双向无变化及 ABA')


def authority(lab, admin, uid, role, catalog, links):
    """独立关系读取、角色收回与可选披露分开。四个收权动作各自丢失后均不得先登记再补权。"""
    user = f'{USERS}/{uid}'
    bound, assigned, role_state, permission_state = links
    candidate = admin.role('candidate', [])
    candidate_binding = f"{ROLES}/{candidate}/permissions/{catalog[DIRECTORY]['id']}"
    complete(admin, candidate_binding, 'NONE')
    additional = f'{user}/roles/{candidate}'
    system, = [row['id'] for row in admin.call('GET', ROLES + PAGE)['items'] if row['protectedRole']]
    for forbidden in (f'{ROLES}/{system}/status', f'{user}/roles/{system}',
                      f"{USERS}/{lab.s['first_id']}/roles/{candidate}",
                      f"{CAT}/{catalog[READ]['id']}/status", f"{CAT}/{catalog[DIRECTORY]['id']}/status"):
        request(admin, 'GET', review_path(forbidden, False), expect=403)
    for path, code in zip(links, ('role:permission:manage', 'user:role:manage', 'role:disable',
                                  'permission:status:manage'), strict=True):
        review = preview(admin, path, False)
        with without_system_permission(lab, code):
            request(admin, 'GET', review_path(path, False), expect=403)
            request(admin, 'POST', OPS, registration(review), expect=403)
        envelope = register(admin, review)
        pending = envelope['receipt']
        seal_request = stop_body(admin, pending)
        with without_system_permission(lab, code):
            request(admin, *lookup_request(pending), expect=403)
            request(admin, 'GET', search('active', review), expect=403)
            request(admin, 'POST', OPS + '/seal', seal_request, expect=403)
            request(admin, *execution(path, review, envelope), expect=403)
            check(pending not in request(admin, 'GET', OPS + '/recent'), '最近办理泄露已失权记录')
        check(lookup(admin, pending) == pending, '失去动作权限后仍被受理或已被封存')
        stop(admin, pending)

    # 先登记扩权，后失去 R，必须按现权拒绝。真实仓库申请只留原合法前态。
    review = preview(admin, additional)
    envelope = register(admin, review)
    pending = envelope['receipt']
    application = proposal(admin, uid, 'ALL', risk=True)
    warehouse = admin.call('GET', scope(uid))
    before = counts(lab)
    with without_system_permission(lab, READ):
        permissions = set(admin.call('GET', CONTEXT)['permissions'])
        check({DIRECTORY, 'user:role:manage', 'warehouse:read'} <= permissions
              and not {READ, 'warehouse:scope:manage'} & permissions, '独立角色资格或仓库资格错误')
        for denied in (USERS + PAGE, user, scope(uid), review_path(additional)):
            admin.call('GET', denied, expect=403)
        admin.call('POST', scope(uid) + '/impact', {k: application[k] for k in ('read', 'write', 'version')}, 403)
        admin.call('PUT', scope(uid), application, 403)
        request(admin, *execution(additional, review, envelope), expect=403)
        request(admin, *lookup_request(pending), expect=403)
        check(counts(lab) == before, '缺完整读取仍扩大授权、增加审计或登记')
        # 不读取完整人员、仓库或预览，也不以临时补权替代授权。四种反向操作各自取最小前序。
        with ExitStack() as missing:
            for code in (DIRECTORY, 'role:read', 'permission:read', 'warehouse:read'):
                missing.enter_context(without_system_permission(lab, code))
            operator = Browser(admin.web, LOGIN, lab.s['first'])
            for denied in ('/api/admin/user-directory' + PAGE, ROLES + PAGE, CAT + PAGE):
                operator.call('GET', denied, expect=403)
            complete(operator, role_state, 'NONE', False)
            held, = admin.call('GET', user + '/roles')
            check(held['id'] == role and held['enabled'] is False, '已停用配置读取失败')
            complete(operator, assigned, 'NONE', False)
            check(not admin.call('GET', user + '/roles'), '未收回失效角色')
            complete(operator, permission_state, 'NONE', False)
            complete(operator, bound, 'NONE', False)
    check(counts(lab) == (before[0]+4, *before[1:3], before[3]+4, before[4]+4),
          '独立收权每次只应增加一条撤回审计和一对登记')
    check(admin.call('GET', scope(uid)) == warehouse and not admin.call('GET', user)['protectedAccount'],
          '收权后原仓库范围或人员保护错误')
    check(lookup(admin, pending) == pending, '恢复资格后找回原扩权状态不正确')
    stop(admin, pending)
    complete(admin, permission_state, 'CHECK')
    complete(admin, role_state, 'NONE')
    print('PASS F03 四向动作失权，重授权找回，缺 R 拒绝扩权及仓库读写，'
          '独立停用、撤销已停用角色、停用目录项、解绑共四笔审计')


def faults(lab, admin, path, role, permission):
    """仅限独占容器，撤销应用的单项写权，对照真实回滚和只能封存的未决。"""
    lab.assert_lab()
    for table in ('reference_grant_confirmation', 'permission_audit', 'reference_grant_operation'):
        review = preview(admin, path)
        check(review['kind'] in ('TEXT', 'NOTICE'), '回滚对照必须经过敏感确认')
        envelope = register(admin, review)
        pending = envelope['receipt']
        before = counts(lab)
        # T 无法写入时只收回一列 INSERT 权限。R 已写、可查，其他授权不因夹具扩大。
        privilege = 'INSERT (result)' if table == 'reference_grant_operation' else 'INSERT'
        lab.query(f'REVOKE {privilege} ON {FRESH}.{table} FROM runtime')
        try:
            request(admin, *execution(path, review, envelope), expect=503)
        finally:
            lab.query(f'GRANT {privilege} ON {FRESH}.{table} TO runtime')
        state = lookup(admin, pending)
        require_bound(lab, role, permission, False)
        if table == 'reference_grant_operation':
            check_receipt(review, state, 'CLAIMED', None, pending['operationId'])
            check(counts(lab) == before, '终态不可写时提交了关系、成功审计或确认')
            conflict(admin, 'ACTIVE', 'GET', review_path(path, False))
            stop(admin, state, 'SEALED')
        else:
            check_receipt(review, state, 'CLOSED', 'ROLLED_BACK', pending['operationId'])
        check(counts(lab) == (*before[:4], before[4]+1), '回滚后应仅增加一个非成功终态')
    print('PASS 确认、权限审计写故障分别回滚，终态列不可写保持已受理，恢复后仅能核对并封存')


def changes(lab, admin, role, path, target, permission):
    """同一角色 2→3 人，原 TEXT 在受理后必须被复算拦截。"""
    def add(index):
        uid = admin.create('qa.change' + str(index), secrets.token_hex(20))
        link = f'{USERS}/{uid}/roles/{role}'
        complete(admin, link, 'CHECK')
        return link

    second = add(2)
    review = preview(admin, path)
    check(review['preview']['accounts'] == 2 and review['kind'] == 'TEXT', '敏感范围应为两人')
    envelope = register(admin, review)
    third = add(3)
    baseline = counts(lab)
    check(request(admin, *execution(path, review, envelope), expect=409) == 'REFERENCE_POLICY_CONFLICT',
          '范围变化未按同协议真实冲突拒绝')
    failed = lookup(admin, envelope['receipt'])
    check_receipt(review, failed, 'CLOSED', 'NOT_EXECUTED', envelope['receipt']['operationId'])
    check(failed['claimedAt'] and counts(lab) == (*baseline[:4], baseline[4]+1), '拒绝应发生于受理后且无业务写')
    require_bound(lab, role, permission, False)
    updated = preview(admin, path)
    check(updated['preview']['accounts'] == 3 and updated['fingerprint'] != review['fingerprint'],
          '重办前须按三人重新确认')
    complete(admin, path, 'TEXT', wrong_first=True)
    require_bound(lab, role, permission, True)
    complete(admin, third, 'NONE', False)
    complete(admin, second, 'NONE', False)
    context(target, {READ, UPDATE})
    print('PASS 2→3 成员变化，旧 TEXT 受理后 409 POLICY_CONFLICT，独立终态 NOT_EXECUTED，三人重办')


def recovery(lab, admin, role, permission):
    """失去响应时只按号查证；超期仅改变本轮未受理 R 的主库起始时间。"""
    path = f'{ROLES}/{role}/permissions/{permission}'
    before = counts(lab)
    review = preview(admin, path)
    registration_body = registration(review)
    key = registration_body['registrationKey']
    admin.web.secret_values.add(key)
    check(by_key(admin, key, expect=409) == 'REFERENCE_GRANT_UNAVAILABLE', '登记尚未到达应只反馈不可用')
    request(admin, 'POST', OPS, registration_body, discard=True)
    pending = by_key(admin, key)
    check_receipt(review, pending, 'PENDING', None)
    admin.web.secret_values.add(pending['operationId'])
    check(counts(lab) == (*before[:3], before[3]+1, before[4]), '登记无响应仍发业务或写终态')
    require_bound(lab, role, permission, False)
    seal_request = stop_body(admin, pending)
    request(admin, 'POST', OPS + '/seal', dict(seal_request, reason='EMERGENCY'), expect=403)
    conflict(admin, 'STALE', 'POST', OPS + '/seal', dict(seal_request, credential=secrets.token_hex(72)))
    conflict(admin, 'CHANGED', 'POST', OPS + '/seal', dict(seal_request, state='CLAIMED'))
    closed = stop(admin, pending, discard=True)
    check(by_key(admin, key) == closed, '停止回执丢失后无法查找')
    conflict(admin, 'STALE', 'POST', OPS, registration(review))

    review = preview(admin, path)
    envelope = register(admin, review)
    args = execution(path, review, envelope)
    conflict(admin, 'CHANGED', 'POST', OPS + '/seal', seal_request)
    lab.assert_lab()
    check(lab.query("""UPDATE reference_grant_operation SET created_at=created_at-INTERVAL 5 MINUTE
        WHERE slot='R' AND active=1 AND claimed_at IS NULL; SELECT ROW_COUNT()""", FRESH) == '1', '超期对照数量异常')
    conflict(admin, 'EXPIRED', *args)
    pending = lookup(admin, envelope['receipt'])
    check_receipt(review, pending, 'PENDING', None, envelope['receipt']['operationId'])
    conflict(admin, 'ACTIVE', 'GET', review_path(path))
    closed = stop(admin, pending)
    check(request(admin, *args) == closed, '封存未阻断迟到执行')
    require_bound(lab, role, permission, False)

    review = preview(admin, path)
    envelope = register(admin, review)
    request(admin, *execution(path, review, envelope), discard=True)
    changed = lookup(admin, envelope['receipt'])
    check_receipt(review, changed, 'CLOSED', 'CHANGED', envelope['receipt']['operationId'])
    require_bound(lab, role, permission, True)
    check(counts(lab) == (before[0]+1, *before[1:3], before[3]+3, before[4]+3), '丢回执期间重复办理或缺终态')
    print('PASS 登记未到、登记/封存/执行业务丢回执后只读查证，伪造处置失败，过期占用直至本人停止')
    return changed


def capacity(admin, role, catalog, existing):
    """十项待核扩权不得挤占独立收权及查证。"""
    pending = []
    for definition in [d for d in catalog.values() if d['delegable']][:11]:
        path = f"{ROLES}/{role}/permissions/{definition['id']}"
        review = preview(admin, path)
        if len(pending) < 10:
            pending.append(register(admin, review)['receipt'])
        else:
            conflict(admin, 'LIMIT', 'POST', OPS, registration(review))
    recent = request(admin, 'GET', OPS + '/recent')
    check(len(pending) == 10 and len(recent) == 20 and recent[:10] == pending[::-1], '未决优先及每页上限失效')
    complete(admin, existing, 'NONE', False)
    for receipt in pending:
        stop(admin, receipt)
    print('PASS 未决优先每页最多 20，扩权上限 10 拦截第 11 项，独立收权和查证仍可办')


def run_scenario(lab, jar):
    with start(lab, jar, FRESH) as (web, admin):
        catalog = admin.catalog()
        role = admin.role('grant-sample', [])
        uid, other, _ = person(web, admin, 'qa.member')
        directory, read, update = [catalog[code]['id'] for code in (DIRECTORY, READ, UPDATE)]
        d = f'{ROLES}/{role}/permissions/{directory}'
        r = f'{ROLES}/{role}/permissions/{read}'
        u = f'{ROLES}/{role}/permissions/{update}'
        assigned = f'{USERS}/{uid}/roles/{role}'
        role_state = f'{ROLES}/{role}/status'
        permission_state = f'{CAT}/{update}/status'
        old_protocol(lab, admin, (d, assigned, role_state, permission_state))
        races(lab, admin, other, d, r)
        expansion_authority(lab, admin, (r, assigned, role_state, permission_state))
        require_bound(lab, role, directory, False)
        faults(lab, admin, r, role, read)
        complete(admin, r, 'NOTICE', wrong_first=True)
        complete(admin, assigned, 'CHECK', wrong_first=True)
        context(other, {READ})
        changes(lab, admin, role, u, other, update)
        for state, enabled in ((role_state, set()), (permission_state, {READ})):
            complete(admin, state, 'NONE', False)
            context(other, enabled)
            complete(admin, state, 'CHECK', wrong_first=True)
            context(other, {READ, UPDATE})
        print('PASS grant-v1 八向及 NONE、NOTICE、CHECK、TEXT 错答先到保护，状态按 SAVED 及同令牌实权核对')
        authority(lab, admin, uid, role, catalog, (u, assigned, role_state, permission_state))
        context(other, set())
        changed = recovery(lab, admin, role, directory)
        capacity(admin, admin.role('pending-quota', []), catalog, d)
        late = registration(preview(admin, d))
        queue = preview(admin, r, False)
        envelope = register(admin, queue)
        pending = envelope['receipt']
        args = execution(r, queue, envelope)
        old_stop = stop_body(admin, pending)
        protected = web.secret_values.copy()
        original = admin
    check(connections(lab) == (0, 0, 0), '后端退出后仍持有连接')

    with start(lab, jar, FRESH) as (web, admin):
        web.secret_values.update(protected)
        # 原客户端保持自己的登录上下文，只更新同一测试服务重启后的回环地址。
        original.web = web
        check(lookup(original, pending) == pending and lookup(admin, changed) == changed, '重启损坏持久状态')
        check(request(admin, 'GET', OPS + '/recent')[0] == pending, '无号找回未决失败')
        conflict(original, 'MISMATCH', *args)
        conflict(original, 'STALE', 'POST', OPS + '/seal', old_stop)
        conflict(original, 'STALE', 'POST', OPS, late)
        check(lookup(admin, pending) == pending, '重启后旧凭据仍可受理或处置')
        stop(admin, pending)
        require_bound(lab, role, read, True)
        require_bound(lab, role, directory, False)
        totals = counts(lab)
        check(totals[3] == totals[4] and lab.query("""SELECT COUNT(*) FROM reference_grant_operation r
          LEFT JOIN reference_grant_operation t ON r.operation_id=t.operation_id AND t.slot='T'
          WHERE r.slot='R' AND (r.active IS NOT NULL OR t.result IS NULL OR t.action<>r.action
          OR r.actor_id<>t.actor_id OR r.key1<>t.key1 OR r.key2<>t.key2)""", FRESH) == '0',
              '未终结或同号审计归属错误')
        print('PASS 重启保护旧前序、旧执行和旧处置，仅可按现权找回；登记及配对终态各', totals[3], '笔')


def governance(lab, args):
    """显式选择新协议，复用原岗位、最终权限、审计和独立实库 IT 断言。"""
    from t04_mysql import DB
    from t05 import fixed_queries, integration
    from wp05_auth import fresh
    from wp05_reliability_client import GrantBrowser

    if args.it_repo:
        args.scenario = 'wp05'
        with start(lab, args.jar, DB) as (_, operator):
            target = operator.create('it.ordinary', secrets.token_hex(20))
            integration(lab, args, operator=operator, target=target)
    with start(lab, args.jar, FRESH) as (web, _):
        admin = GrantBrowser(web, LOGIN, lab.s['first'])
        fixed_queries(admin, lambda sql: lab.query(sql, FRESH), admin.catalog())
        fresh(lab, web, admin)
        audit, confirmations, _, registrations, terminals = counts(lab)
        check(registrations == terminals and registrations > confirmations, '岗位验证存在未决项或缺终态')
        print('PASS grant-v1 原岗位断言；权限审计、确认、登记、终态', audit, confirmations, registrations, terminals)


# 原入口和独立业务入口共用相同的业务方法。IT 仍须通过有隔离仓库的原入口运行。
BUSINESS = {'WP05-GOV': 'governance', 'WP05-SCOPE': 'scope', 'WP05-DENSE': 'dense'}


def business(lab, args, scenario):
    if scenario == 'governance':
        governance(lab, args)
    elif scenario == 'scope':
        from wp05_reliability_scope import exercise
        exercise(lab, args.jar)
    elif scenario == 'dense':
        from wp05_reliability_dense import exercise
        exercise(lab, args.jar)
    else:
        raise ValueError('未知 WP05 业务专项')


def main():
    from time_01 import comments
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dense", action="store_true", help="高关联主体及独立收权")
    group.add_argument("--scope", action="store_true", help="仓库披露、批读与多来源")
    group.add_argument("--queue", action="store_true", help="受控排队及获锁重核，单独取证")
    group.add_argument('--governance', action='store_true', help='改跑原 WP05 岗位授权验证的新协议发行版')
    parser.add_argument('--it-repo', type=lambda p: Path(p).resolve(strict=True), help='新协议岗位验证另跑原三项隔离 IT')
    args = parser.parse_args()
    if args.it_repo and not args.governance:
        parser.error('--it-repo 仅适用于 --governance')
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-grant-http-') as work:
        lab = Lab(work)
        try:
            lab.start_lab('+08:00')
            lab.assert_lab()
            lab.s['first_id'] = 12344
            lab.save()
            lab.provision(args.delivery)
            comments(lab)
            deploy(lab, args)
            scenario = next((flag for flag in BUSINESS.values() if getattr(args, flag)), None)
            if scenario:
                business(lab, args, scenario)
            elif args.queue:
                from wp05_reliability_queue import exercise
                exercise(lab, args.jar, stop, counts)
            else:
                run_scenario(lab, args.jar)
            check(connections(lab) == (0, 0, 0), '进程关闭后后端仍持有连接')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                print('已回收本轮 MySQL')


if __name__ == '__main__':
    main()
