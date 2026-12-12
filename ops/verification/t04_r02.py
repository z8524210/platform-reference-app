"""仅在 t04_mysql start/provision 的临时容器执行 R02 增量、真实业务及并发验证。"""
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
from t04_mysql import APP, DB, LOGIN, Lab, check, success, write_private

FRESH = 't04matrix'
USERS = '/api/admin/users'
ROLES = '/api/admin/roles'
CAT = '/api/admin/permissions'
PAGE = '?pageNumber=1&pageSize=50'
CONTEXT = '/api/auth/access-context'
ADMIN = 'system-admin'
DDL = APP / 'sql/upgrade/V002__permission_policy_schema.sql'
DML = APP / 'sql/upgrade/V003__init_permission_policy.sql'
READS = {'role:read', 'permission:read', 'user:read'}
WRITES = {'user:create', 'user:update', 'user:disable', 'user:restore', 'user:reset-password'}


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
            check(self.call('PUT', ROLES + '/' + role + '/permissions/' + item), '首次绑定')
        return role

    def catalog(self):
        return {item['code']: item for item in self.call('GET', CAT + PAGE)['items']}


@contextmanager
def start(lab, jar, db):
    # 复用 T03 的进程退出和日志脱敏检查；补齐该夹具原有的随机检查标记。
    for field in ('second', 'changed', 'reset'):
        lab.s.setdefault(field, secrets.token_hex(20))
    with server(lab, str(jar.resolve()), db, PLATFORM_AUTH_ACCESS_TTL='20m') as web:
        yield web, Browser(web, LOGIN, lab.s['first'])


def baseline(lab, old):
    """用旧版正式 API 建立存量数据，离线模拟已撤销的一项系统授权和已停用的权限。"""
    lab.boot(old, DB)
    success(lab.initialize(DB), '存量 V001')
    with start(lab, old, DB) as (web, admin):
        catalog = admin.catalog()
        check(len(catalog) == 14, '旧目录')
        uid = admin.create('existing.reader', lab.s['second'])
        role = admin.role('existing-reader', [catalog['user:read']['id']])
        admin.call('PUT', f'{USERS}/{uid}/roles/{role}')
        admin.call('PUT', f'{ROLES}/{role}/status', {'enabled': False})
        Browser(web, 'existing.reader', lab.s['second']).call('GET', USERS + PAGE, expect=403)
    lab.query("""UPDATE permission_definition SET enabled=0 WHERE code='user:restore';
        DELETE rp FROM permission_role_permission rp JOIN permission_definition p ON p.id=rp.permission_id
        WHERE p.code='role:update'""", DB)
    lab.save()
    print('存量 T04 账户、角色、两种绑定和停用状态就绪')


def upgrade(lab, db, jar):
    """在全新库及已停服的存量库中核对原始行、DDL、回滚、真实分权和新制品。"""
    if db == FRESH:
        lab.boot(jar, db)
        success(lab.initialize(db), '全新 V001')
    def query(sql):
        return lab.query(sql, db)

    before = query("""SELECT id,username,status,eligibility_version FROM user_account ORDER BY id;
        SELECT id,code,enabled FROM permission_role ORDER BY id;
        SELECT scope_id,subject_id,role_id FROM permission_subject_role ORDER BY subject_id,role_id;
        SELECT code,enabled FROM permission_definition ORDER BY code;
        SELECT role_id,permission_id FROM permission_role_permission ORDER BY role_id,permission_id""")
    success(lab.sql(DDL.read_text(), db), '执行 V002')
    check(query("""SELECT COUNT(*),COUNT(NULLIF(column_comment,'')) FROM information_schema.columns
        WHERE table_schema=database() AND table_name LIKE 'reference_permission_policy%'""") == '14\t14', '列注释')
    query(f'GRANT SELECT,INSERT ON {db}.reference_permission_policy TO deploy;'
          f'GRANT SELECT ON {db}.reference_permission_policy_audit TO deploy')
    actor = lab.s['actor'] + 17
    dml = f'SET @upgrade_actor={actor};\n' + DML.read_text()
    check('INVALID_UPGRADE_ACTOR' in lab.sql(DML.read_text(), db, 'deploy').stderr, '拒绝缺少审计身份')
    query(f'REVOKE INSERT ON {db}.reference_permission_policy FROM deploy')
    check('1142' in lab.sql(dml, db, 'deploy').stderr and query('SELECT COUNT(*) FROM permission_definition') == '14'
          and query('SELECT COUNT(*) FROM permission_role_permission') == '14', 'V003 末段写失败须整笔回滚')
    query(f'GRANT INSERT ON {db}.reference_permission_policy TO deploy')
    result = lab.sql(dml, db, 'deploy')
    check(result.returncode == 0 and 'COMMITTED' in result.stdout, 'V003 失败 ' + result.stderr[:180])
    check('CHECK_T04_BASELINE' in lab.sql(dml, db, 'deploy').stderr, '拒绝重跑')
    original = "code NOT IN ('permission:status:manage','permission:policy:manage')"
    after = query(f"""SELECT id,username,status,eligibility_version FROM user_account ORDER BY id;
        SELECT id,code,enabled FROM permission_role ORDER BY id;
        SELECT scope_id,subject_id,role_id FROM permission_subject_role ORDER BY subject_id,role_id;
        SELECT code,enabled FROM permission_definition WHERE {original} ORDER BY code;
        SELECT role_id,permission_id FROM permission_role_permission JOIN permission_definition ON id=permission_id
        WHERE {original} ORDER BY role_id,permission_id""")
    check(before == after, '旧数据与状态必须保留')
    check(query(f'SELECT COUNT(*),SUM(delegable),SUM(additional_sensitive) FROM reference_permission_policy '
                f'WHERE create_by={actor} AND update_by={actor}') == '16\t8\t0', '默认策略与审计主体')
    query(f"""GRANT UPDATE (name,description,enabled,update_time,update_by) ON {db}.permission_definition TO runtime;
        GRANT SELECT,UPDATE (delegable,additional_sensitive,update_time,update_by) ON {db}.reference_permission_policy TO runtime;
        GRANT INSERT ON {db}.reference_permission_policy_audit TO runtime""")
    for sql in ('UPDATE user_bootstrap SET id=id WHERE 0', 'DELETE FROM permission_definition WHERE 0',
                'UPDATE permission_definition SET code=code WHERE 0', 'DELETE FROM reference_permission_policy_audit WHERE 0',
                'UPDATE reference_permission_policy_audit SET operator_id=1 WHERE 0',
                'INSERT INTO permission_definition (code) SELECT code FROM permission_definition WHERE 0',
                'CREATE TABLE unexpected_table(id INT)'):
        denied = lab.sql(sql, db, 'runtime')
        check(denied.returncode and any(code in denied.stderr for code in ('1142','1143')), '运行账号越界 ' + sql)
    with start(lab, jar, db) as (web, admin):
        catalog = admin.catalog()
        check(len(catalog) == 16 and {c for c,v in catalog.items() if v['delegable']} == READS | WRITES
              and {c for c,v in catalog.items() if not v['sensitive']} == READS
              and {c for c,v in catalog.items() if v['statusMutable']} == WRITES, '16 项有效策略')
        granted = set(admin.call('GET', CONTEXT)['permissions'])
        check(granted == set(catalog) - (set() if db == FRESH else {'role:update','user:restore'}), '系统权限增量')
        if db == DB:
            reader = Browser(web, 'existing.reader', lab.s['second'])
            check(not reader.call('GET', CONTEXT)['permissions'], '原账户保留，停用角色无有效授权')
            admin.call('PUT', CAT + '/' + catalog['user:restore']['id'] + '/status', {'enabled': True}, 204)
            check('user:restore' in admin.call('GET', CONTEXT)['permissions'], '存量账户受控恢复')
    print(db, 'V002/V003，回滚与重跑拒绝，原行一致，7 项运行权限拒绝，16/8/13 策略，实际登录通过')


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
            admin.call('PUT', CAT + '/' + ids[code] + '/status', {'enabled': value}, status)

        def role(name, codes):
            return admin.role(name + '-' + suffix, [ids[code] for code in sorted(codes)])

        def reset(by, uid, status, password=None):
            return by.call('POST', f'{USERS}/{uid}/reset-password',
                           {'newPassword': password or secrets.token_hex(18)}, status)

        def create(name, by=admin):
            login, password = name + '.' + suffix, secrets.token_hex(18)
            return by.create(login, password), login, password

        protected = next(r['id'] for r in admin.call('GET', ROLES + PAGE)['items'] if r['code'] == ADMIN)
        admin.call('PUT', f'{ROLES}/{protected}/status', {'enabled': False}, 403)
        admin.call('DELETE', f'{ROLES}/{protected}/permissions/' + ids['permission:policy:manage'], expect=403)
        admin.call('DELETE', f'{USERS}/{system}/roles/{protected}', expect=403)
        admin.call('PUT', f'{USERS}/{system}/status', {'status': 'DISABLED'}, 403)
        admin.call('PUT', CAT + '/' + ids['role:read'] + '/policy',
                   {'operatorId': system, 'expected': True, 'delegable': False}, 400)
        hr_role = role('hr', WRITES - {'user:reset-password'} | {'user:read'})
        it_role = role('it', {'user:read', 'user:reset-password'})
        role('all-eight', READS | WRITES)
        read_role = role('reader', {'role:read'})
        admin.call('PUT', ROLES + '/' + read_role + '/status', {'enabled': False})
        hr, hr_login, hr_old = create('hr')
        it, it_login, it_old = create('it')
        old = Browser(web, hr_login, hr_old)
        path = f'{USERS}/{hr}/roles/{hr_role}'
        hr_password, it_password = secrets.token_hex(18), secrets.token_hex(18)
        grant = {'username': hr_login, 'newPassword': hr_password}
        admin.call('PUT', path, expect=409)
        admin.call('PUT', path, {**grant, 'username': it_login}, 409)
        admin.call('PUT', path, {**grant, 'newPassword': hr_old}, 400)
        # Permission 审计失败发生在 User 重置之后。确认资格、原凭据、会话及绑定同步回滚。
        query(f'REVOKE INSERT ON {FRESH}.permission_audit FROM runtime')
        try:
            admin.call('PUT', path, grant, 503)
        finally:
            query(f'GRANT INSERT ON {FRESH}.permission_audit TO runtime')
        check(not old.call('GET', CONTEXT)['permissions'] and not admin.call('GET', f'{USERS}/{hr}/roles'),
              '跨模块回滚失败')
        Browser(web, hr_login, hr_old)
        check(admin.call('PUT', path, grant), '人事交接')
        web.rejected_before_expiry(old.token)
        old.token = None
        old.call('POST', '/api/auth/refresh', expect=401)
        Browser(web, hr_login, hr_old, 401)
        h = Browser(web, hr_login, hr_password)
        check(admin.call('PUT', f'{USERS}/{it}/roles/{it_role}', {'username': it_login, 'newPassword': it_password}), 'IT 交接')
        ops = Browser(web, it_login, it_password)
        print('敏感授权缺交接、错目标、原密码拒绝，审计故障同库回滚，旧密码及未过期会话和刷新均失效')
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
                       ROLES + '/' + it_role + '/handover-required'):
            h.call('GET', action, expect=403)
        h.call('PUT', f'{USERS}/{hr}/roles/{it_role}', expect=403)
        h.call('PUT', f'{ROLES}/{it_role}/permissions/' + ids['role:read'], expect=403)
        policy('user:read', 'additionalSensitive', True, 403, h)
        admin.call('PUT', f'{ROLES}/{hr_role}/permissions/' + ids['user:reset-password'], expect=403)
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
        all_eight = next(r['id'] for r in all_roles if r['code'] == 'all-eight-' + suffix)
        for rid in (read_role, all_eight):
            check(admin.call('DELETE', f'{ROLES}/{rid}/permissions/' + ids['role:read']), '解除冲突')
        policy('role:read', 'delegable', False)
        binding = f'{ROLES}/{read_role}/permissions/' + ids['role:read']
        admin.call('PUT', binding, expect=403)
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
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': True}, 403)
        admin.call('DELETE', user + '/roles/' + read_role)
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': True})
        admin.call('PUT', user + '/roles/' + read_role, expect=409)
        admin.call('PUT', user + '/roles/' + read_role, {'username': uname, 'newPassword': secrets.token_hex(18)})
        reset(ops, uid, 403)
        admin.call('PUT', f'{ROLES}/{read_role}/status', {'enabled': False})
        policy('role:read', 'additionalSensitive', False)
        reset(ops, uid, 204)
        policy('user:read', 'additionalSensitive', True)
        policy('user:read', 'additionalSensitive', False)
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
        reset(ops, uid, 204)
        for code in sorted(WRITES - {'user:reset-password'}):
            toggle(code, False)
        reset(ops, hr, 403)
        admin.call('PUT', f'{ROLES}/{hr_role}/status', {'enabled': False})
        reset(ops, hr, 403)
        for code in sorted(WRITES - {'user:reset-password'}):
            toggle(code, True)
        admin.call('PUT', f'{ROLES}/{hr_role}/status', {'enabled': True})
        h.call('PUT', user + '/profile', {'nickname': '普通账户'})
        hr_password = secrets.token_hex(18)
        reset(admin, hr, 204, hr_password)
        web.rejected_before_expiry(h.token)
        # 本人必须使用当前密码。独立账户不参与后续浏览器交接。
        _, login, original = create('personal')
        personal = Browser(web, login, original)
        replacement = secrets.token_hex(18)
        personal.call('PUT', '/api/account/password', {'currentPassword': original, 'newPassword': replacement}, 204)
        web.rejected_before_expiry(personal.token)
        Browser(web, login, replacement)
        Browser(web, hr_login, hr_password)
        print('5 项全局启停、停用配置保护、原令牌权限恢复、管理员管理敏感账户通过')
        races(lab, admin, ops, web, ids, it_role, suffix, create)
        write_private(lab.work / 'r02-browser.json', json.dumps({
            'hr': [hr_login, hr_password], 'it': [it_login, it_password], 'staff': uname,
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

    uid, name, _ = create('race')
    final_password = secrets.token_hex(18)
    target = USERS + '/' + uid
    a, b = pair(lambda: ops.call('POST', target + '/reset-password', {'newPassword': secrets.token_hex(18)}, None),
                lambda: admin.call('PUT', target + '/roles/' + it_role,
                                   {'username': name, 'newPassword': final_password}, None))
    check(a in (204,403) and b == 200, '重置与交接竞争')
    check('user:reset-password' in Browser(web, name, final_password).call('GET', CONTEXT)['permissions'], '交接终态')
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
    print('并发 HTTP 终态通过：重置/交接、绑定/取消分配、重置/扩展保护', (a,b), (c,d), (e,f))


def browser(lab, jar, dist, evidence):
    """用同源预览代理连接回环后端，只给浏览器进程传递本次测试输入的目录。"""
    evidence.mkdir(parents=True, exist_ok=False)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    with server(lab, str(jar.resolve()), FRESH, REFERENCE_AUTH_ORIGIN=origin, PLATFORM_AUTH_ACCESS_TTL='20m') as web:
        admin = Browser(web, LOGIN, lab.s['first'])
        # 留出无绑定的查询项，浏览器可以实际取消并恢复分配。
        permission = admin.catalog()['permission:read']['id']
        for role in admin.call('GET', ROLES + PAGE)['items']:
            if role['code'].startswith('all-eight-'):
                admin.call('DELETE', f"{ROLES}/{role['id']}/permissions/{permission}")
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
            subprocess.run(['node', 'tests/t04-r02-browser.mjs'], cwd=APP / 'web', check=True, timeout=150,
                env={**os.environ, 'R02_ORIGIN': origin, 'R02_WORK': str(lab.work), 'R02_EVIDENCE': str(evidence.resolve())})
        finally:
            preview.terminate()
            preview.wait(timeout=10)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path, help='本次独占且已 provision 的 T04 夹具目录')
    parser.add_argument('old', type=Path, help='T04-R01 基线 JAR')
    parser.add_argument('jar', type=Path, help='本次候选 JAR')
    parser.add_argument('--dist', type=Path, help='可选的本次前端生产目录，须同时指定截图目录')
    parser.add_argument('--evidence', type=Path, help='不存在的浏览器截图输出目录')
    args = parser.parse_args()
    if bool(args.dist) != bool(args.evidence):
        parser.error('浏览器验证须同时提供 --dist 和 --evidence')
    instance = Lab(args.work)
    instance.assert_lab()
    baseline(instance, args.old)
    for database in (DB, FRESH):
        upgrade(instance, database, args.jar)
    for account in ('bootstrap', 'deploy'):
        instance.query(f"ALTER USER '{account}'@'%' ACCOUNT LOCK")
    business(instance, args.jar)
    if args.dist:
        browser(instance, args.jar, args.dist, args.evidence)
