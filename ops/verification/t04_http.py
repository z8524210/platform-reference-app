"""在 t04_mysql 创建的回环夹具上验证管理 API 和同一 Access Token 的动态权限。"""
import argparse
from http.cookiejar import CookieJar
import json
from pathlib import Path
import secrets
import ssl
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, HTTPSHandler, Request

from t04_mysql import Lab, DB, check

USERS = '/api/admin/users'
ROLES = '/api/admin/roles'
CATALOG = '/api/admin/permissions'
CONTEXT = '/api/auth/access-context'


class Client:
    """每个实例代表独立浏览器会话。除非显式登录，绝不刷新或替换 Access Token。"""

    def __init__(self, port, certificate):
        self.origin = f'https://127.0.0.1:{port}'
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()),
                                   HTTPSHandler(context=ssl.create_default_context(cafile=str(certificate))))
        self.token = None

    def request(self, method, path, body=None, status=200, headers=None, protect=True):
        h = {}
        if self.token:
            h['Authorization'] = 'Bearer ' + self.token
        if method != 'GET' and protect:
            h.update({'Origin': self.origin, 'X-XSRF-TOKEN': self.request('GET', '/api/auth/csrf')['token']})
        if headers:
            h.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h['Content-Type'] = 'application/json'
        req = Request(self.origin + path, data=data, method=method, headers=h)
        try:
            res = self.opener.open(req, timeout=15)
        except HTTPError as failure:
            res = failure
        with res:
            raw = res.read()
            result = json.loads(raw) if raw else {}
            check(res.status == status, f"{method} {path} expected {status}, got {res.status} ({result.get('code')})")
            if status < 300 and raw:
                check(result.get('code') == '0', f'{path}: 业务状态异常')
            return result.get('data')

    def login(self, credentials, status=200):
        self.token = None
        data = self.request('POST', '/api/auth/login', credentials, status)
        if status == 200:
            self.token = data['accessToken']


def verify(lab, port, certificate):
    lab.assert_lab()
    admin, ordinary, anonymous = [Client(port, certificate) for _ in range(3)]
    credentials = json.loads((lab.work / 'browser-input.json').read_text())
    admin.login(credentials)
    me = admin.request('GET', '/api/auth/me')['userId']
    check(int(me) == int(lab.query('SELECT first_user_id FROM user_bootstrap WHERE id=1', DB)), '管理员开户记录')
    anonymous.request('GET', USERS, status=401)
    admin.request('GET', USERS + '?tenantId=17', status=400)
    ordinary.request('GET', CONTEXT + '?subjectId=' + me, status=401)
    page = '?pageNumber=1&pageSize=50'
    definitions = {d['code']: d['id'] for d in admin.request('GET', CATALOG + page)['items']}
    check(len(definitions) == 14 and set(definitions) == set(admin.request('GET', CONTEXT)['permissions']),
          '批准的目录须与初始管理授权一致')
    protected = next(r['id'] for r in admin.request('GET', ROLES + page)['items'] if r['code'] == 'system-admin')
    suffix = secrets.token_hex(4)
    login = {'username': 'qa.t04.' + suffix, 'password': secrets.token_urlsafe(24)}
    profile = {'nickname': '普通查询账户', 'avatar': None, 'phone': None, 'email': None}
    user = admin.request('POST', USERS, {**login, 'profile': profile})
    uid = user['id']
    u = USERS + '/' + uid
    profile['nickname'] = '查询用户'
    check(admin.request('PUT', u + '/profile', profile)['profile']['nickname'] == '查询用户', '资料修改')
    admin.request('GET', u)
    admin.request('POST', USERS, {**login, 'profile': profile}, 409)
    ordinary.login(login)
    token_a = ordinary.token
    ordinary.request('GET', CONTEXT)
    ordinary.request('GET', CONTEXT + '?subjectId=' + me, status=400)
    ordinary.request('GET', USERS, status=403)

    def role(code, name):
        return admin.request('POST', ROLES, {'code': code + suffix, 'name': name, 'description': None})['id']

    reader = role('read-', '用户查询')
    second = role('extra-', '角色查询')
    r = ROLES + '/' + reader
    rel = u + '/roles/' + reader
    perm = r + '/permissions/' + definitions['user:read']
    admin.request('GET', r)
    admin.request('POST', ROLES, {'code':'system-admin','name':'系统管理员'}, 403)
    admin.request('PUT', r, {'name':'拒绝跨作用域','tenantId':17}, 400)
    admin.request('PUT', r, {'name': '账户查询', 'description': '只读'})
    admin.request('PUT', perm)
    admin.request('PUT', rel)
    user_roles = admin.request('GET', u + '/roles')
    check(reader in [role['id'] for role in user_roles], '主体保存的角色')
    read = lambda status=200: ordinary.request('GET', USERS + page, status=status)
    read()
    ordinary.request('POST', USERS, {**login, 'profile': profile}, 403)
    ordinary.request('PUT', u + '/status', {'status':'DISABLED'}, 403)
    ordinary.request('POST', u + '/reset-password', {'newPassword':secrets.token_urlsafe(24)}, 403)
    ordinary.request('PUT', u + '/roles/' + protected, status=403)
    ordinary.request('PUT', r + '/permissions/' + definitions['role:read'], status=403)
    ordinary.request('GET', ROLES, headers={'X-User-Id': me}, status=403)
    for sensitive in ('user:create', 'role:permission:manage', 'user:role:manage'):
        admin.request('PUT', r + '/permissions/' + definitions[sensitive], status=403)
    sysrole = ROLES + '/' + protected
    admin.request('PUT', sysrole, {'name':'protected', 'description':None}, 403)
    admin.request('PUT', sysrole + '/status', {'enabled':False}, 403)
    admin.request('DELETE', sysrole + '/permissions/' + definitions['user:create'], status=403)
    admin.request('PUT', u + '/roles/' + protected, status=403)
    admin.request('DELETE', USERS + '/' + me + '/roles/' + protected, status=403)
    admin.request('PUT', USERS + '/' + me + '/roles/' + reader, status=403)
    admin.request('PUT', USERS + '/' + me + '/status', {'status':'DISABLED'}, 403)
    admin.request('POST', USERS + '/' + me + '/reset-password', {'newPassword':login['password']}, 403)
    check({p['code'] for p in admin.request('GET', r + '/permissions')} == {'user:read'}, '拒绝后角色权限未变化')
    check(lab.query(f'SELECT COUNT(*) FROM permission_subject_role WHERE role_id={int(protected)} AND subject_id={int(me)}', DB) == '1',
          '受保护主体关系保留')
    check(lab.query(f'SELECT COUNT(*) FROM permission_subject_role WHERE role_id={int(protected)}', DB) == '1',
          '普通主体未获系统角色')
    print('A05/06/08/09/10/11/12: 管理读写、动作及目标拒绝、已提交关系核对通过', flush=True)
    admin.request('DELETE', rel)
    read(403)
    ordinary.request('GET', '/api/auth/me')
    admin.request('PUT', rel)
    read()
    admin.request('PUT', r + '/status', {'enabled':False})
    read(403)
    admin.request('PUT', r + '/status', {'enabled':True})
    read()
    admin.request('DELETE', perm)
    read(403)
    admin.request('PUT', perm)
    admin.request('PUT', ROLES + '/' + second + '/permissions/' + definitions['role:read'])
    admin.request('PUT', u + '/roles/' + second)
    check(set(ordinary.request('GET', CONTEXT)['permissions']) == {'user:read','role:read'}, '多角色合并')
    check(ordinary.token == token_a, 'A14 整段须使用完全相同的 Access Token')
    print('A14: 同一 Token 查询 200 → 撤角色 403、本人 200 → 重新授予 200；启停、解绑、多角色合并通过', flush=True)
    admin.request('PUT', u + '/status', {'status':'DISABLED'}, 204)
    ordinary.request('GET', '/api/auth/me', status=401)
    admin.request('PUT', u + '/status', {'status':'NORMAL'}, 204)
    ordinary.login(login)
    new_password = secrets.token_urlsafe(24)
    admin.request('POST', u + '/reset-password', {'newPassword':new_password}, 204)
    ordinary.request('GET', '/api/auth/me', status=401)
    anonymous.login(login, 401)
    login['password'] = new_password
    ordinary.login(login)
    changed = secrets.token_urlsafe(24)
    ordinary.request('PUT', '/api/account/password', {'currentPassword':new_password, 'newPassword':changed}, 204)
    ordinary.request('GET', '/api/auth/me', status=401)
    anonymous.login(login, 401)
    login['password'] = changed
    ordinary.login(login)
    for h in ({}, {'Origin':'https://untrusted.invalid'}, {'Origin':admin.origin, 'X-XSRF-TOKEN':'invalid'}):
        admin.request('PUT', r + '/status', {'enabled':False}, 403, headers=h, protect=False)
    check(admin.request('GET', r)['enabled'], 'CSRF 拒绝后角色状态')
    # 仅向本轮新角色插入历史夹具，验证写锁内授权事实能够发现间接扩权。
    historic = role('legacy-', '历史停用角色')
    hrole = ROLES + '/' + historic
    admin.request('PUT', hrole + '/status', {'enabled':False})
    sensitive_id = int(definitions['user:create'])
    lab.query(f'INSERT INTO permission_role_permission VALUES(0,{int(historic)},{sensitive_id})', DB)
    admin.request('PUT', hrole + '/status', {'enabled':True}, 403)
    check(not admin.request('GET', hrole)['enabled'], '含不可委派权限的停用角色不得启用')
    admin.request('PUT', u + '/roles/' + historic, status=403)
    # 为受保护操作者构造一条普通角色历史关系，验证即使有管理资格也不能扩大自己的角色。
    lab.query(f'''INSERT INTO permission_subject_role
        (scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
        VALUES(0,{int(me)},{int(historic)},CURRENT_TIMESTAMP(6),73002,CURRENT_TIMESTAMP(6),73002)''', DB)
    admin.request('PUT', hrole + '/permissions/' + definitions['user:read'], status=403)
    check(lab.query(f'SELECT COUNT(*) FROM permission_role_permission WHERE role_id={int(historic)}', DB) == '1',
          '历史角色绑定保持原值')
    lab.query(f'DELETE FROM permission_subject_role WHERE subject_id={int(me)} AND role_id={int(historic)}', DB)
    print('A11: 受影响主体、历史敏感角色启用与间接自授权均拒绝，实际关系未扩大', flush=True)
    print('A07: 停用、恢复、重置与本人改密的旧会话/旧密码拒绝和新密码登录通过', flush=True)


def authority_outage(lab, port, certificate):
    """仅在独占容器的 t04run 注入短暂的权威读取故障。测试期间暂停该库的其他验收。"""
    lab.assert_lab()
    client = Client(port, certificate)
    credentials = json.loads((lab.work / 'browser-input.json').read_text())
    client.login(credentials)
    for table in ('permission_definition', 'user_account'):
        lab.query(f"REVOKE SELECT ON {DB}.{table} FROM 'runtime'@'%'")
        try:
            client.request('GET', CONTEXT, status=503)
        finally:
            lab.query(f"GRANT SELECT ON {DB}.{table} TO 'runtime'@'%'")
        client.request('GET', CONTEXT)
    # 独占夹具的初始管理账户本人通过原密码契约改密，再恢复夹具输入供后续复验。
    temporary = secrets.token_urlsafe(24)
    update = '/api/account/password'
    client.request('PUT', update, {'currentPassword':credentials['password'], 'newPassword':temporary}, 204)
    client.request('GET', '/api/auth/me', status=401)
    client.login({'username':credentials['username'], 'password':temporary})
    client.request('PUT', update, {'currentPassword':temporary, 'newPassword':credentials['password']}, 204)
    client.login(credentials)
    print('A05/A07/A12: Permission 与 User 权威查询故障各为 503，恢复后 200；受保护管理员本人改密通过。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lab', type=Path)
    parser.add_argument('--port', type=int, default=15443)
    parser.add_argument('--certificate', required=True, type=Path)
    parser.add_argument('--authority-outage', action='store_true', help='独占测试窗口注入依赖故障并验证管理员本人改密')
    args = parser.parse_args()
    task = authority_outage if args.authority_outage else verify
    task(Lab(args.lab), args.port, args.certificate)
