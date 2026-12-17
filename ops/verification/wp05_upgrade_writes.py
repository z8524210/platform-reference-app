"""A24 的持久化变化反例。每组从 WP01 直升后的同一只读快照创建独立空库，不覆盖原数据。"""
import secrets

from urllib.request import HTTPCookieProcessor

from t03_http import REFRESH, server
from t04_mysql import LOGIN, check
from t04_r02 import Browser, CONTEXT, PAGE, USERS, start
from t05 import PRODUCTS
from wp01_upgrade import snapshot
from wp05_upgrade_state import DIRECTORY, FULL, TABLES, digest


def cookies(client):
    """保留 Cookie 的真实路径，不能将 /api/auth 下旧 CSRF 的删除指令误作删除 /api 下的新值。"""
    return next(h.cookiejar for h in client.opener.handlers if isinstance(h, HTTPCookieProcessor))


def rotate(client):
    """取出上一代刷新凭据供重放负例，不写入磁盘。"""
    previous = next(c for c in cookies(client) if c.name == REFRESH)
    client.token = None
    client.token = client.web.access({'data':client.call('POST','/api/auth/refresh')})
    current = next(c for c in cookies(client) if c.name == REFRESH)
    check(current.value != previous.value and client.web.me(client.token), '轮换未生效')
    client.web.secret_values.update((previous.value,current.value))
    return previous


def replay(client, consumed):
    """旧凭据手工回放仅限本组自建会话，须在正确 CSRF 前提下被拒绝。"""
    cookies(client).set_cookie(consumed)
    client.token = None
    client.call('POST','/api/auth/refresh',expect=401)


def counters(lab, db):
    """只读计数，不导出凭据、认证头或会话标识。"""
    result = lab.query("""
        SELECT (SELECT COUNT(*) FROM auth_session),
            (SELECT COALESCE(SUM(failures),0) FROM auth_login_attempt),
            (SELECT COUNT(*) FROM auth_refresh_token WHERE used_at IS NOT NULL),
            (SELECT COUNT(*) FROM auth_session WHERE revoked_at IS NOT NULL),
            (SELECT COUNT(*) FROM auth_audit)""", db)
    return tuple(map(int, result.split()))


def authentication(lab, jar, db, operation):
    """登录、失败计数、轮换和注销分别取证。在认定不可回退以后才做重放或失效复查。"""
    before = counters(lab, db)
    other = TABLES - {t for t in TABLES if t.startswith('auth_')}
    data = snapshot(lab, db, other)
    begin = lab.position()
    # 直接启动，避免夹具自动登录改变“仅失败”前提。
    with server(lab, str(jar.resolve()), db, PLATFORM_AUTH_ACCESS_TTL='20m') as web:
        check(lab.position() == begin, '仅启动和 CSRF 预检不应持久化')
        if operation == 'failure':
            Browser(web, LOGIN, secrets.token_hex(19), status=401)
        else:
            client = Browser(web, LOGIN, lab.s['first'])
        if operation == 'refresh':
            previous = rotate(client)
            successor = client.token
        if operation == 'logout':
            client.call('POST','/api/auth/logout',expect=204)
        after = counters(lab, db)
        changes = tuple(y-x for x, y in zip(before, after))
        check(changes[:4] == (int(operation != 'failure'), int(operation == 'failure'),
                              int(operation == 'refresh'), int(operation == 'logout'))
              and changes[4] > 0, '认证提交范围不符 ' + operation + str(changes))
        check(begin != lab.position() and data == snapshot(lab, db, other), '业务不变仍应检出认证提交')
        print('A24 PRESERVE', operation, 'sessions/failures/used/revoked/audit', *changes, *begin, '->', *lab.position())
        if operation == 'refresh':
            replay(client,previous)
            web.rejected_before_expiry(successor)
            check(counters(lab, db)[3] == after[3]+1, '过期凭据重放后未撤销')
        elif operation == 'logout':
            web.rejected_before_expiry(client.token)
    check(counters(lab, db)[4] >= after[4], '原认证审计被覆盖')


def revoke(lab, jar, db):
    """原有已撤销角色重新授予再收回，最终绑定完全相同，仍然存在两次授权行为。"""
    with start(lab, jar, db) as (_, admin):
        uid, rid = lab.query("""SELECT u.id,r.id FROM user_account u CROSS JOIN permission_role r
            WHERE u.username='wp.absent' AND r.code='pre-update'""", db).split()
        original = snapshot(lab, db, ['permission_subject_role','permission_role_permission'])
        last = int(lab.query('SELECT MAX(id) FROM permission_audit', db))
        path = f'{USERS}/{uid}/roles/{rid}'
        check(admin.grant(path,'CHECK') and admin.call('DELETE',path), '授权与收权应真实成功')
        check(snapshot(lab, db, ['permission_subject_role','permission_role_permission']) == original,
              '关系未恢复')
        changes = lab.query(f"""SELECT action FROM permission_audit
              WHERE id>{last} AND role_id={rid} AND subject_id={uid} ORDER BY id""", db)
        check(changes.splitlines() == ['ASSIGN_ROLE','REVOKE_ROLE'], '不能因最终状态相同忽略两条授权审计')
    print('A24 PRESERVE bindings equal; ASSIGN_ROLE and REVOKE_ROLE retained')


def forward(lab, jar, db):
    """开户、重置和真实商品写入后只向前修复。保留部分收权，错代页面不得得到原完整读取。"""
    first, second = secrets.token_hex(20), secrets.token_hex(20)
    with start(lab, jar, db) as (web, admin):
        uid = admin.create('transfer', first)
        invalid = Browser(web,'transfer',first).token
        web.secret_values.add(second)
        admin.call('POST',f'{USERS}/{uid}/reset-password',{'newPassword':second},204)
        web.rejected_before_expiry(invalid)
        product = admin.call('POST',PRODUCTS,{'code':'WP05','name':'前向核对','unit':'件','description':None})
        catalog = admin.catalog()
        full = admin.role('old-full',[catalog[FULL]['id']])
        directory = admin.role('new-summary',[catalog[DIRECTORY]['id']])
        update = admin.role('existing-update',[catalog['user:update']['id']])
        base = f'{USERS}/{uid}/roles/'
        check(admin.grant(base+full,'NONE') and admin.grant(base+update,'CHECK'), '原有双权')
        member = Browser(web,'transfer',second)
        check(set(member.call('GET',CONTEXT)['permissions']) == {FULL,'user:update'}, '原岗位双权')
        check(admin.grant(base+directory,'NONE') and admin.call('DELETE',base+full), '分权中途暂停')
        check(set(member.call('GET',CONTEXT)['permissions']) == {DIRECTORY,'user:update'}, '保留目录和待处置修改')
        member.call('GET',USERS+PAGE,expect=403)
        member.call('PUT',f'{USERS}/{uid}/profile',{'nickname':'仅修改'},403)
        # 在同一批受控数据上核对降版两条硬限制。用旧页面实际消费所需的旧列表检查资格。
        row = next(line.split('\t') for line in lab.query("""
            SELECT a.id,a.status,a.eligibility_version FROM user_account a WHERE username='transfer'""", db).splitlines())
        check(row == [uid,'NORMAL','2'], '资格版本或状态异常')
        check(set(item['id'] for item in admin.call('GET',f'{USERS}/{uid}/roles')) == {directory,update},
              '待处置角色与实际关系不符')
    # 已有其他提交，拒绝用旧快照覆盖。停前端入口，重启匹配后端，用既有会话及新凭据分别核对。
    preserved = snapshot(lab, db, TABLES)
    print('A24 PRESERVE no downgrade: legacy page requires full read; legacy U-only would reopen edit',
          'data', digest(preserved))
    with server(lab, str(jar.resolve()), db, PLATFORM_AUTH_ACCESS_TTL='20m') as resumed:
        check(snapshot(lab, db, TABLES) == preserved, '重新装配不得改变持久化数据')
        resumed.me(invalid, expected=401)
        member.web = resumed
        member.call('GET',USERS+PAGE,expect=403)
        check(set(member.call('GET',CONTEXT)['permissions']) == {DIRECTORY,'user:update'}, '既有会话越权')
        admin = Browser(resumed,LOGIN,lab.s['first'])
        check(admin.call('GET',f"{PRODUCTS}/{product['id']}")['code']=='WP05', '新业务记录丢失')
        Browser(resumed,'transfer',first,status=401)
        login = Browser(resumed,'transfer',second)
        # 明确处理剩余修改关系，不自动恢复完整读取。最终资格仍只允许目录。
        check(admin.call('DELETE',base+update), '受控完成剩余收权')
        for current in (login,member):
            check(current.call('GET',CONTEXT)['permissions']==[DIRECTORY], '收权后资格不符')
            current.call('GET',USERS+PAGE,expect=403)
            current.call('PUT',f'{USERS}/{uid}/profile',{'nickname':'不得修改'},403)
        check(lab.query(f"""SELECT action FROM permission_audit WHERE subject_id={uid} ORDER BY id""",db).splitlines()
              == ['ASSIGN_ROLE'] * 3 + ['REVOKE_ROLE'] * 2, '部分收权及后续处理历史缺失')
        print('A24 FORWARD reset v2, invalid session 401, product retained, attempts 403, 3 assigns + 2 revokes, D only')


def preserve(lab, jar, upgraded):
    for operation in ('login','failure','refresh','logout','revoke','forward'):
        db = lab.restore('wp05'+operation, upgraded, runtime=True)
        if operation == 'revoke':
            revoke(lab,jar,db)
        elif operation == 'forward':
            forward(lab,jar,db)
        else:
            authentication(lab,jar,db,operation)
