"""仅在 t04_mysql start/provision 的临时容器执行新装、重启、真实业务及并发验证。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request

from t03_http import server
from t04_r03_sql import READS, USER_WRITES, WRITES, CORE, audit_schema, initialize
from t04_mysql import APP, DB, LOGIN, Lab, check, success, write_private

FRESH = 't04matrix'
USERS = '/api/admin/users'
ROLES = '/api/admin/roles'
CAT = '/api/admin/permissions'
PAGE = '?pageNumber=1&pageSize=50'
CONTEXT = '/api/auth/access-context'
ADMIN = 'system-admin'


class Browser:
    """只使用独立 Cookie 及本次真实登录所得的内存令牌，不自动重试写操作或刷新。"""
    def __init__(self, web, name, password, status=200):
        self.web = web
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self.token = None
        credentials = {'username': name, 'password': password}
        web.secret_values.add(password)
        reply = self.call('POST', '/api/auth/login', credentials, status)
        if status == 200:
            self.token = web.access({'data': reply})

    def call(self, method, path, data=None, expect=200):
        headers = {}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if method != 'GET':
            headers.update({'Origin': self.web.origin, 'X-XSRF-TOKEN': self.call('GET', '/api/auth/csrf')['token']})
        if data is not None:
            headers['Content-Type'] = 'application/json'
        url = f'http://127.0.0.1:{self.web.port}' + path
        request = Request(url, method=method, headers=headers, data=None if data is None else json.dumps(data).encode())
        try:
            response = self.opener.open(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            result = json.loads(response.read() or b'{}')
            if expect is None:
                return response.status
            check(response.status == expect, f'{method} {path} expected {expect}, got {response.status} {result.get("code")}')
            if expect >= 400:
                check(result.get('data') is None, '错误响应不应携带业务数据')
                return result.get('message')
            check(expect == 204 or result.get('code') == '0', '成功响应协议')
            return result.get('data')

    def create(self, name, password):
        self.web.secret_values.add(password)
        return self.call('POST', USERS, {'username': name, 'password': password,
            'profile': {'nickname': name, 'avatar': 'existing.png'}})['id']

    def role(self, code, permissions):
        role = self.call('POST', ROLES, {'code': code, 'name': code})['id']
        for item in permissions:
            check(self.grant(ROLES + '/' + role + '/permissions/' + item), '首次绑定')
        return role

    def confirm(self, path, kind=None):
        impact = self.call('GET', path + '/impact')
        if kind:
            check(impact['kind'] == kind, '风险确认等级 ' + path)
        if impact['kind'] == 'NONE':
            return None
        return {'answer': '我已了解该风险' if impact['kind'] == 'TEXT' else impact['kind'],
                'fingerprint': impact['fingerprint']}

    def grant(self, path, kind=None, status=200):
        body = self.confirm(path, kind)
        if path.endswith('/status'):
            body = {'enabled': True, 'confirmation': body}
        return self.call('PUT', path, body, status)

    def catalog(self):
        return {item['code']: item for item in self.call('GET', CAT + PAGE)['items']}


@contextmanager
def start(lab, jar, db):
    # 复用 T03 的进程退出和日志脱敏检查；补齐该夹具原有的随机检查标记。
    for field in ('second', 'changed', 'reset'):
        lab.s.setdefault(field, secrets.token_hex(20))
    with server(lab, str(jar.resolve()), db, PLATFORM_AUTH_ACCESS_TTL='20m') as web:
        yield web, Browser(web, LOGIN, lab.s['first'])


def prepare(lab, jar):
    """两个独立新库分别用于重启和全新业务验证。"""
    for db in (DB, FRESH):
        lab.boot(jar, db)
        initialize(lab, db)
        audit_schema(lab, db)
    for account in ('bootstrap', 'deploy'):
        lab.query(f"ALTER USER '{account}'@'%' ACCOUNT LOCK")
        check('3118' in lab.sql('SELECT 1', DB, account).stderr, '临时身份锁定')


def compatibility(lab, jar):
    """普通用户和角色经业务入口建立，重启后核验凭据、绑定、策略审计归属不变。"""
    with start(lab, jar, DB) as (web, admin):
        uid = admin.create('existing.reader', lab.s['second'])
        rid = admin.role('existing-reader', [admin.catalog()['user:read']['id']])
        admin.grant(f'{USERS}/{uid}/roles/{rid}')
        lab.save()
    with start(lab, jar, DB) as (web, admin):
        reader = Browser(web, 'existing.reader', lab.s['second'])
        check(set(reader.call('GET', CONTEXT)['permissions']) == {'user:read'}, '存量用户登录及授权')
        role = next(r for r in admin.call('GET', ROLES + PAGE)['items'] if r['code'] == 'existing-reader')
        path = f"{ROLES}/{role['id']}/permissions/" + admin.catalog()['user:update']['id']
        check(admin.grant(path, 'TEXT'), '存量角色增权')
        check('user:update' in reader.call('GET', CONTEXT)['permissions'], '存量会话')
        admin.call('DELETE', path)
        check(lab.query(f"SELECT COUNT(*) FROM reference_permission_policy WHERE create_by={lab.s['actor']}", DB)
              == '28', '新装全部权限策略仍归原开户主体')
    print('重启后原凭据、关系和新增交互通过')


def account_state(query, ids):
    """只比较资格版本、凭据更新时间和会话状态，不读出密码、摘要或会话标识。"""
    values = ','.join(ids)
    return query(f"""SELECT a.id,a.eligibility_version,c.update_time FROM user_account a
        JOIN user_credential c ON a.id=c.user_id WHERE a.id IN ({values}) ORDER BY a.id;
        SELECT user_id,account_version,revoked_at,COUNT(*) FROM auth_session WHERE user_id IN ({values})
        GROUP BY user_id,account_version,revoked_at ORDER BY user_id,account_version,revoked_at""")


def profile_policy_roundtrip(lab, db, admin, permission, initial):
    """新装和已升级的存量库从各自实际策略开始。只统计本轮新增的审计，保留既有流水。"""
    lab.assert_lab()
    check(db in (DB, FRESH) and permission.isdecimal(), '策略回归只使用隔离库的真实权限')
    path = f'{CAT}/{permission}/policy'
    first = int(lab.s['first_id'])
    start_id = int(lab.query('SELECT COALESCE(MAX(id),0) FROM reference_permission_policy_audit', db))

    def update(expected, status):
        admin.call('PUT', path, {'additionalSensitive': not expected, 'expected': expected}, status)

    check(admin.catalog()['user:read']['sensitive'] is initial, '完整读取初始策略与新装或继承基线不符')
    update(not initial, 409)
    lab.query(f'REVOKE INSERT ON {db}.reference_permission_policy_audit FROM runtime')
    try:
        update(initial, 503)
        check(admin.catalog()['user:read']['sensitive'] is initial, '完整读取审计失效时策略未回滚')
    finally:
        lab.query(f'GRANT INSERT ON {db}.reference_permission_policy_audit TO runtime')
    update(initial, 204)
    check(admin.catalog()['user:read']['sensitive'] is not initial, '完整读取策略未改变')
    update(initial, 409)
    update(not initial, 204)
    check(admin.catalog()['user:read']['sensitive'] is initial, '未恢复原策略')
    changes = lab.query(f"""SELECT permission_code,attribute,old_value,new_value,operator_id
        FROM reference_permission_policy_audit WHERE id>{start_id} ORDER BY id""", db)
    check(changes.splitlines() == [
        f'user:read\tadditional_sensitive\t{int(value)}\t{int(not value)}\t{first}'
        for value in (initial, not initial)], '策略原值、回滚或审计归属不符')
    print(f'完整读取附加敏感 {int(initial)} → {int(not initial)} → {int(initial)}，原值冲突 409、审计故障 503 回滚、有效流水两条')


def business(lab, jar):
    """在全新路径上验证管理业务，生成仅在隔离实例存活期可用的浏览器输入。"""
    suffix = secrets.token_hex(3)
    with start(lab, jar, FRESH) as (web, admin):
        catalog = admin.catalog()
        ids = {code: item['id'] for code, item in catalog.items()}
        system = str(lab.s['first_id'])
        def query(sql):
            return lab.query(sql, FRESH)

        def policy(code, field, value, status=204, client=admin):
            return client.call('PUT', CAT + '/' + ids[code] + '/policy', {field: value, 'expected': not value}, status)

        def toggle(code, value, status=204):
            path = CAT + '/' + ids[code] + '/status'
            if value:
                admin.grant(path, 'CHECK', status)
            else:
                admin.call('PUT', path, {'enabled': False}, status)

        def role(name, codes):
            return admin.role(name + '-' + suffix, [ids[code] for code in sorted(codes)])

        def reset(by, uid, status, password=None):
            return by.call('POST', f'{USERS}/{uid}/reset-password',
                           {'newPassword': password or secrets.token_hex(18)}, status)

        def create(name, by=admin):
            login, password = name + '.' + suffix, secrets.token_hex(18)
            return by.create(login, password), login, password

        check(set(catalog) == READS | WRITES | CORE and {c for c,v in catalog.items() if v['delegable']} == READS | WRITES
              and len(catalog) == 28 and {c for c,v in catalog.items() if not v['sensitive']} == READS - {'user:read'}
              and {c for c,v in catalog.items() if v['statusMutable']} == WRITES, '新装 28 项有效策略')
        check(set(admin.call('GET', CONTEXT)['permissions']) == set(ids), '首次登录应获得完整系统权限')
        toggle('user:restore', False)
        check(set(admin.call('GET', CONTEXT)['permissions']) == set(ids) - {'user:restore'}, '停用后仍有权限')
        toggle('user:restore', True)
        check(set(admin.call('GET', CONTEXT)['permissions']) == set(ids), '系统权限受控恢复')
        protected = next(r['id'] for r in admin.call('GET', ROLES + PAGE)['items'] if r['code'] == ADMIN)
        admin.call('PUT', f'{ROLES}/{protected}/status', {'enabled': False}, 403)
        admin.call('DELETE', f'{ROLES}/{protected}/permissions/' + ids['permission:policy:manage'], expect=403)
        admin.call('DELETE', f'{USERS}/{system}/roles/{protected}', expect=403)
        admin.call('PUT', f'{USERS}/{system}/status', {'status': 'DISABLED'}, 403)
        admin.call('PUT', CAT + '/' + ids['role:read'] + '/policy',
                   {'operatorId': system, 'expected': True, 'delegable': False}, 400)
        hr_role = role('hr', USER_WRITES - {'user:reset-password'} | {'user:read'})
        it_role = role('it', {'user:read', 'user:reset-password'})
        role('delegable', READS | WRITES)
        read_role = role('reader', {'role:read'})
        admin.call('PUT', ROLES + '/' + read_role + '/status', {'enabled': False})
        hr, hr_login, hr_old = create('hr')
        it, it_login, it_old = create('it')
        old = Browser(web, hr_login, hr_old)
        path = f'{USERS}/{hr}/roles/{hr_role}'
        grant = admin.confirm(path, 'CHECK')
        admin.call('PUT', path, expect=409)
        admin.call('PUT', path, {**grant, 'answer': 'yes'}, 409)
        admin.call('PUT', path, {'username': hr_login, 'newPassword': secrets.token_hex(18)}, 400)
        admin.call('PUT', f'{USERS}/{it}/roles/{hr_role}', grant, 409)
        admin.call('PUT', f'{USERS}/{system}/roles/{hr_role}', grant, 403)
        admin.call('PUT', f'{USERS}/{hr}/roles/{protected}', grant, 403)
        admin.call('PUT', f'{ROLES}/{it_role}/permissions/' + ids['role:create'], grant, 403)
        before = account_state(query, [hr])
        counts = 'SELECT COUNT(*) FROM permission_audit; SELECT COUNT(*) FROM reference_grant_confirmation'
        initial_counts = query(counts)
        for table in ('permission_audit', 'reference_grant_confirmation'):
            query(f'REVOKE INSERT ON {FRESH}.{table} FROM runtime')
            try:
                admin.call('PUT', path, grant, 503)
            finally:
                query(f'GRANT INSERT ON {FRESH}.{table} TO runtime')
            check(not old.call('GET', CONTEXT)['permissions'] and not admin.call('GET', f'{USERS}/{hr}/roles')
                  and query(counts) == initial_counts, '授权和双审计回滚')
        check(admin.call('PUT', path, grant), '敏感角色授予')
        check(before == account_state(query, [hr]) and admin.call('GET', USERS + '/' + hr)['protectedAccount'],
              '资格、凭据、会话不变且受保护')
        check('user:create' in old.call('GET', CONTEXT)['permissions'], '原访问令牌生效')
        old.token = None
        web.access({'data': old.call('POST', '/api/auth/refresh')})
        h = Browser(web, hr_login, hr_old)
        it_password = it_old
        check(admin.grant(f'{USERS}/{it}/roles/{it_role}', 'CHECK'), 'IT 授予')
        ops = Browser(web, it_login, it_password)
        h.call('PUT', f'{USERS}/{it}/roles/{hr_role}', grant, 403)
        check(query(f"""SELECT COUNT(*) FROM reference_grant_confirmation WHERE operator_id={system}
            AND subject_id={hr} AND role_id={hr_role} AND action='ASSIGN_ROLE' AND confirmation_type='CHECK'
            AND scope_hash='{grant["fingerprint"]}' AND confirmed_at IS NOT NULL AND account_count=1
            AND FIND_IN_SET('user:create',sensitive_codes)""") == '1', '确认审计')
        print('两类审计故障同库回滚，原密码、资格、令牌、刷新可用，强制保护有效')
        uid, uname, initial = create('staff', h)
        user = USERS + '/' + uid
        original = h.call('GET', user)['profile']
        profile = {'nickname': '新资料', 'original': original, 'avatar': None}
        check(h.call('PUT', user + '/profile', profile)['profile']['avatar'] == 'existing.png', '保留已有头像')
        h.call('PUT', user + '/profile', profile, 409)
        for status in ('DISABLED', 'NORMAL'):
            h.call('PUT', user + '/status', {'status': status}, 204)
        current = Browser(web, uname, initial)
        changed = secrets.token_hex(18)
        reset(ops, uid, 204, changed)
        web.rejected_before_expiry(current.token)
        staff = Browser(web, uname, changed)
        for target in (system, hr, it):
            reset(ops, target, 403)
            h.call('PUT', f'{USERS}/{target}/status', {'status': 'DISABLED'}, 403)
        for target in (system, it):
            h.call('PUT', f'{USERS}/{target}/status', {'status': 'NORMAL'}, 403)
            h.call('PUT', f'{USERS}/{target}/profile', {'nickname': '不可写'}, 403)
        reset(admin, system, 403)
        reset(h, uid, 403)
        ops.call('PUT', user + '/status', {'status': 'DISABLED'}, 403)
        for action in (CAT + PAGE, ROLES + PAGE, user + '/roles', ROLES + '/' + it_role + '/permissions',
                       user + '/roles/' + it_role + '/impact'):
            h.call('GET', action, expect=403)
        h.call('PUT', f'{USERS}/{hr}/roles/{it_role}', expect=403)
        h.call('PUT', f'{ROLES}/{it_role}/permissions/' + ids['role:read'], expect=403)
        policy('user:read', 'additionalSensitive', True, 403, h)
        admin.call('PUT', f'{ROLES}/{hr_role}/permissions/' + ids['user:reset-password'], expect=409)
        check(not ops.call('GET', f'{USERS}/{hr}')['actions'], '受保护目标无重置入口')
        check(set(h.call('GET', user)['actions']) == {'user:update','user:disable'}, '人事普通目标操作')
        admin.call('PUT', f'{USERS}/{hr}/profile', {'nickname':'人事管理员'})
        print('人事、IT、系统管理员和普通账户，目标资格、内部读隔离、头像保留与陈旧资料冲突通过')
        for code in set(ids) - WRITES:
            toggle(code, False, 403)
        policy('role:create', 'delegable', True, 403)
        policy('user:create', 'additionalSensitive', False, 403)
        query("UPDATE reference_permission_policy SET delegable=1 WHERE permission_code='role:create'")
        try:
            check(not admin.catalog()['role:create']['delegable'], '核心强制禁止')
            admin.call('PUT', f'{ROLES}/{read_role}/permissions/' + ids['role:create'], expect=403)
        finally:
            query("UPDATE reference_permission_policy SET delegable=0 WHERE permission_code='role:create'")
        conflict = policy('role:read', 'delegable', False, 409)
        check('reader-' + suffix in conflict and '停用' in conflict, '冲突需包含停用角色')
        all_roles = admin.call('GET', ROLES + PAGE)['items']
        delegable = next(r['id'] for r in all_roles if r['code'] == 'delegable-' + suffix)
        for rid in (read_role, delegable):
            check(admin.call('DELETE', f'{ROLES}/{rid}/permissions/' + ids['role:read']), '解除冲突')
        policy('role:read', 'delegable', False)
        binding = f'{ROLES}/{read_role}/permissions/' + ids['role:read']
        admin.call('PUT', binding, expect=403)
        admin.call('PUT', binding, grant, 403)
        policy('role:read', 'delegable', True)
        policy('role:read', 'delegable', True, 409)
        admin.call('PUT', binding)
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': True})
        admin.call('PUT', user + '/roles/' + read_role)
        check(set(staff.call('GET', CONTEXT)['permissions']) == {'role:read'}, '原令牌读新授权')
        query(f'REVOKE INSERT ON {FRESH}.reference_permission_policy_audit FROM runtime')
        try:
            policy('role:read', 'additionalSensitive', True, 503)
            check(not admin.catalog()['role:read']['sensitive'], '审计故障必须回滚')
        finally:
            query(f'GRANT INSERT ON {FRESH}.reference_permission_policy_audit TO runtime')
        policy('role:read', 'additionalSensitive', True)
        check(set(staff.call('GET', CONTEXT)['permissions']) == {'role:read'}, '增加保护不改变权限')
        reset(ops, uid, 403)
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': False})
        reset(ops, uid, 403)
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': True}, 409)
        admin.grant(f'{ROLES}/{read_role}/status', 'CHECK')
        admin.call('DELETE', user + '/roles/' + read_role)
        admin.call('PUT', user + '/roles/' + read_role, expect=409)
        admin.grant(user + '/roles/' + read_role, 'CHECK')
        reset(ops, uid, 403)
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': False})
        policy('role:read', 'additionalSensitive', False)
        reset(ops, uid, 204)
        profile_policy_roundtrip(lab, FRESH, admin, ids['user:read'], True)
        reset(ops, hr, 403)
        check(query(f"""SELECT COUNT(*) FROM reference_permission_policy_audit WHERE operator_id={int(system)}
            AND old_value<>new_value AND changed_at IS NOT NULL""") == '6', '逐项可信变更审计')
        query(f'REVOKE SELECT ON {FRESH}.reference_permission_policy FROM runtime')
        try:
            reset(ops, uid, 503)
            admin.call('GET', CAT + PAGE, expect=503)
        finally:
            query(f'GRANT SELECT ON {FRESH}.reference_permission_policy TO runtime')
        print('核心约束、停用角色冲突、解除后取消分配、额外保护、6 条审计、故障拒绝与回滚通过')
        toggle('user:reset-password', False)
        reset(ops, uid, 403)
        reset(admin, uid, 403)
        ops.call('GET', user)
        check('user:reset-password' in {p['code'] for p in admin.call('GET', f'{ROLES}/{it_role}/permissions')},
              '停用不解绑')
        # 人事的全部强制敏感动作停用，角色也停用，仍不能由普通运维管理。
        toggle('user:reset-password', True)
        staff_password = secrets.token_hex(18)
        reset(ops, uid, 204, staff_password)
        for code in sorted(WRITES - {'user:reset-password'}):
            toggle(code, False)
        reset(ops, hr, 403)
        admin.call('PUT', f'{ROLES}/{hr_role}/status', {'enabled': False})
        reset(ops, hr, 403)
        for code in sorted(WRITES - {'user:reset-password'}):
            toggle(code, True)
        admin.grant(f'{ROLES}/{hr_role}/status', 'CHECK')
        h.call('PUT', user + '/profile', {'nickname': '普通账户'})
        hr_password = secrets.token_hex(18)
        reset(admin, hr, 204, hr_password)
        web.rejected_before_expiry(h.token)
        # 本人必须使用当前密码。独立账户不参与后续浏览器验证。
        _, login, original = create('personal')
        personal = Browser(web, login, original)
        replacement = secrets.token_hex(18)
        personal.call('PUT', '/api/account/password', {'currentPassword': original, 'newPassword': replacement}, 204)
        web.rejected_before_expiry(personal.token)
        Browser(web, login, replacement)
        Browser(web, hr_login, hr_password)
        print('11 项全局启停、停用配置保护、原令牌权限恢复、管理员管理敏感账户通过')
        races(lab, admin, ops, web, ids, it_role, suffix, create)
        write_private(lab.work / 'r02-browser.json', json.dumps({
            'hr': [hr_login, hr_password], 'it': [it_login, it_password], 'staff': uname, 'staffPassword': staff_password,
            'reader': 'reader-' + suffix, 'itRole': 'it-' + suffix}))


def races(lab, admin, ops, web, ids, it_role, suffix, create):
    """同时放行两个独立客户端，验证合法串行终态，绝不把线程启动顺序当成提交顺序。"""
    def pair(left, right):
        barrier = Barrier(2)
        def run(action):
            barrier.wait(timeout=10)
            return action()
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.submit(run, left), pool.submit(run, right)
            return a.result(), b.result()

    uid, name, initial = create('race')
    final_password = secrets.token_hex(18)
    target = USERS + '/' + uid
    grant = admin.confirm(target + '/roles/' + it_role, 'CHECK')
    a, b = pair(lambda: ops.call('POST', target + '/reset-password', {'newPassword': final_password}, None),
                lambda: admin.call('PUT', target + '/roles/' + it_role,
                                   grant, None))
    check((a,b) in ((403,200),(204,409)), '凭据版本变化须重新确认')
    if b == 409:
        admin.grant(target + '/roles/' + it_role, 'CHECK')
    password = initial if a == 403 else final_password
    check('user:reset-password' in Browser(web, name, password).call('GET', CONTEXT)['permissions'], '授予终态')
    other = Browser(web, LOGIN, lab.s['first'])
    role = admin.role('race-' + suffix, [])
    bind = f'{ROLES}/{role}/permissions/' + ids['role:read']
    policy_path = CAT + '/' + ids['role:read'] + '/policy'
    # 角色查询已由停用角色配置，先显式解除再进行竞争。
    reader = next(r['id'] for r in admin.call('GET', ROLES + PAGE)['items'] if r['code'] == 'reader-' + suffix)
    admin.call('DELETE', f'{ROLES}/{reader}/permissions/' + ids['role:read'])
    c, d = pair(lambda: admin.call('PUT', bind, expect=None),
                lambda: other.call('PUT', policy_path, {'delegable': False, 'expected': True}, None))
    check((c,d) in ((200,409),(403,204)), '取消委派与绑定竞争')
    check(bool(admin.call('GET', f'{ROLES}/{role}/permissions')) == admin.catalog()['role:read']['delegable'],
          '不允许出现禁止分配且已绑定的状态')
    if d == 204:
        admin.call('PUT', policy_path, {'delegable': True, 'expected': False}, 204)
    admin.call('PUT', f'{ROLES}/{reader}/permissions/' + ids['role:read'])
    uid, _, _ = create('safety')
    subject = USERS + '/' + uid
    admin.call('PUT', subject + '/roles/' + reader)
    e, f = pair(lambda: ops.call('POST', subject + '/reset-password', {'newPassword': secrets.token_hex(18)}, None),
                lambda: admin.call('PUT', policy_path, {'additionalSensitive': True, 'expected': False}, None))
    check(e in (204,403) and f == 204, '重置与额外保护竞争')
    ops.call('POST', subject + '/reset-password', {'newPassword': secrets.token_hex(18)}, 403)
    admin.call('PUT', policy_path, {'additionalSensitive': False, 'expected': True}, 204)
    print('并发 HTTP 终态通过：重置/授予、绑定/取消分配、重置/扩展保护', (a,b), (c,d), (e,f))


def batch_grants(lab, jar):
    """同一客户端始终持有原访问令牌。成员摘要必须覆盖等量替换、角色变化及操作者失权。"""
    suffix = secrets.token_hex(3)
    def query(sql):
        return lab.query(sql, FRESH)

    with start(lab, jar, FRESH) as (web, admin):
        ids = {code: item['id'] for code, item in admin.catalog().items()}
        # 普通目录组保留普通授予、失效确认和成员变更。新装完整读取改为独立受保护样本。
        rid = admin.role('batch-' + suffix, [ids['user:directory:read']])
        role = f'{ROLES}/{rid}'
        bind = role + '/permissions/' + ids['user:update']
        other = role + '/permissions/' + ids['user:create']
        names = ['member' + str(i) + '.' + suffix for i in range(3)]
        password = secrets.token_hex(18)
        a, b, c = [admin.create(name, password) for name in names]
        paths = [f'{USERS}/{uid}/roles/{rid}' for uid in (a,b,c)]
        client = Browser(web, names[0], password)
        check(admin.grant(paths[0], 'NONE'), '普通授予')
        check(admin.call('GET', USERS + '/' + a)['protectedAccount'] is False, '仅目录不受保护')
        one = admin.confirm(bind, 'TEXT')
        admin.call('PUT', paths[1])
        admin.call('PUT', bind, one, 409)
        two = admin.confirm(bind, 'TEXT')
        admin.call('DELETE', paths[1])
        admin.call('PUT', paths[2])
        admin.call('PUT', bind, two, 409)
        replaced = admin.confirm(bind, 'TEXT')
        admin.call('PUT', other, replaced, 409)
        admin.grant(other, 'TEXT')
        admin.call('PUT', bind, replaced, 409)
        assign = admin.confirm(paths[1], 'CHECK')
        admin.call('DELETE', other)
        admin.call('PUT', paths[1], assign, 409)
        valid = admin.confirm(bind, 'TEXT')
        for answer in ('', '已知悉', '我已了解该风险 '):
            admin.call('PUT', bind, {**valid, 'answer': answer}, 409)
        admin.call('PUT', bind, expect=409)
        admin.call('PUT', bind, {**valid, 'operatorId': a}, 400)
        # 在受控空闲窗口模拟系统管理员动作资格被撤销，随后恢复原关联。
        action = ids['role:permission:manage']
        system = query("SELECT id FROM permission_role WHERE code='system-admin'")
        query(f'DELETE FROM permission_role_permission WHERE role_id={system} AND permission_id={action}')
        try:
            admin.call('PUT', bind, valid, 403)
        finally:
            query(f'INSERT INTO permission_role_permission(scope_id,role_id,permission_id) VALUES(0,{system},{action})')
        members = f'SELECT * FROM permission_subject_role WHERE role_id={rid} ORDER BY subject_id'
        before = query(members)
        state = account_state(query, [a,c])
        profile = f'{USERS}/{b}/profile'
        client.call('PUT', profile, {'nickname':'尚未获权'}, 403)
        check(admin.call('PUT', bind, valid), '文字确认')
        check(query(members) == before and state == account_state(query, [a,c]), '关系及资格不变')
        check(query(f"""SELECT COUNT(*) FROM reference_grant_confirmation WHERE action='BIND_PERMISSION'
            AND role_id={rid} AND scope_hash='{valid["fingerprint"]}' AND account_count=2 AND effective_count=2
            AND sensitive_codes='user:update' AND confirmation_type='TEXT'""") == '1', '成员影响审计')
        client.call('PUT', profile, {'nickname':'仅目录与修改'}, 403)
        check(admin.call('GET', USERS + '/' + a)['protectedAccount'], '敏感标志')
        status = CAT + '/' + ids['user:update'] + '/status'
        admin.call('PUT', status, {'enabled':False}, 204)
        client.call('PUT', profile, {'nickname':'已停用'}, 403)
        admin.call('PUT', status, {'enabled':True}, 409)
        admin.grant(status, 'CHECK', 204)
        client.call('PUT', profile, {'nickname':'恢复修改仍无完整读取'}, 403)
        admin.call('DELETE', bind)
        client.call('PUT', profile, {'nickname':'已撤销'}, 403)
        check(not admin.call('GET', USERS + '/' + a)['protectedAccount'], '解除后保护状态')
        Browser(web, names[0], password)
        Browser(web, names[2], password)
        print('普通目录组成员增加、等量替换、敏感集合、错误文字、失权拒绝通过，双成员关系保持，编辑始终 403')
        full = admin.role('full-' + suffix, [ids['user:read']])
        path = f'{USERS}/{a}/roles/{full}'
        # 先解除目录角色，确保完整读取单独生效。回到浏览器夹具前恢复原普通关系。
        check(admin.call('DELETE', paths[0]) and admin.grant(path, 'CHECK'), '单独授予完整读取')
        update = f"{ROLES}/{full}/permissions/" + ids['user:update']
        check(admin.call('GET', USERS + '/' + a)['protectedAccount'], '完整读取应受保护')
        client.call('PUT', profile, {'nickname':'未获修改'}, 403)
        check(admin.grant(update, 'TEXT'), '完整读取组增授修改')
        client.call('PUT', profile, {'nickname':'已获权'})
        admin.call('PUT', status, {'enabled':False}, 204)
        client.call('PUT', profile, {'nickname':'已停用'}, 403)
        admin.call('PUT', status, {'enabled':True}, 409)
        admin.grant(status, 'CHECK', 204)
        client.call('PUT', profile, {'nickname':'已恢复'})
        check(admin.call('DELETE', update), '完整读取组撤销修改')
        client.call('PUT', profile, {'nickname':'已撤销'}, 403)
        check(admin.call('GET', USERS + '/' + a)['protectedAccount'], '仍持完整读取，不得解除保护')
        check(admin.call('DELETE', path) and admin.grant(paths[0], 'NONE'), '恢复原普通成员')
        check(admin.call('GET', USERS + '/' + a)['protectedAccount'] is False, '最后敏感来源解除后不再保护')
        print('仅完整读取 CHECK，同一令牌编辑 403/200/403/200/403，移除末项敏感配置才解除保护')
        return 'batch-' + suffix


@contextmanager
def preview_server(lab, jar, dist, evidence, *, db=FRESH, **server_options):
    """同源预览默认连接隔离新装库，连续升级验证可指定同一夹具的旧库恢复点。"""
    lab.assert_lab()
    check(db in (DB, FRESH, 'wp05restored'), '预览只允许本轮隔离实例')
    evidence.mkdir(parents=True, exist_ok=False)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    with server(lab, str(jar.resolve()), db, REFERENCE_AUTH_ORIGIN=origin,
                PLATFORM_AUTH_ACCESS_TTL='20m', **server_options) as web:
        command = ['node', 'node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--strictPort',
                   '--port', str(port), '--outDir', str(dist.resolve())]
        preview = subprocess.Popen(command, cwd=APP / 'web',
            env={**os.environ, 'L3_API_PROXY_TARGET': f'http://127.0.0.1:{web.port}'})
        try:
            for _ in range(70):
                check(preview.poll() is None, '预览服务提前退出')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=1):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('预览服务未就绪')
            yield web, Browser(web, LOGIN, lab.s['first'])
        finally:
            preview.terminate()
            preview.wait(timeout=10)


def browser(lab, jar, dist, evidence, batch):
    """只给浏览器进程传递本次测试输入的目录。"""
    with preview_server(lab, jar, dist, evidence) as (web, admin):
        # 留出无绑定的查询项，浏览器可以实际取消并恢复分配。
        permission = admin.catalog()['permission:read']['id']
        for role in admin.call('GET', ROLES + PAGE)['items']:
            if role['code'].startswith('delegable-'):
                admin.call('DELETE', f"{ROLES}/{role['id']}/permissions/{permission}")
        subprocess.run(['node', 'tests/t04-r02-browser.mjs'], cwd=APP / 'web', check=True, timeout=150,
            env={**os.environ, 'R03_BATCH': batch, 'R02_ORIGIN': web.origin, 'R02_WORK': str(lab.work),
                 'R02_EVIDENCE': str(evidence.resolve())})


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path, help='本次独占且已 provision 的 T04 夹具目录')
    parser.add_argument('jar', type=Path, help='本次候选 JAR')
    parser.add_argument('--dist', type=Path, help='可选的本次前端生产目录，须同时指定截图目录')
    parser.add_argument('--evidence', type=Path, help='不存在的浏览器截图输出目录')
    args = parser.parse_args()
    if bool(args.dist) != bool(args.evidence):
        parser.error('浏览器验证须同时提供 --dist 和 --evidence')
    instance = Lab(args.work)
    instance.assert_lab()
    prepare(instance, args.jar)
    compatibility(instance, args.jar)
    business(instance, args.jar)
    batch = batch_grants(instance, args.jar)
    if args.dist:
        browser(instance, args.jar, args.dist, args.evidence, batch)
