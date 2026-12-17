"""WP05 第三阶段。仅供 t05 的新装夹具和升级夹具调用，不接受外部实例。
真实 HTTP 办理，SQL 只做终态核对及测试库中无法从常规授权入口构造的对照。"""
import secrets
from contextlib import contextmanager

from t04_mysql import LOGIN, check
from t04_r02 import (Browser, CAT, CONTEXT, FRESH, PAGE, ROLES, USERS, profile_policy_roundtrip)
from t04_r03_sql import CORE, READS, WRITES

DIRECTORY = 'user:directory:read'
READ = 'user:read'
UPDATE = 'user:update'
RESET = 'user:reset-password'
ACCOUNT_FIELDS = {'id', 'username', 'profile', 'status', 'protectedAccount', 'actions'}


def account_impact(reply, direction, codes, *, subject=None, role=None, permission=None,
                   verified=True, protection=False):
    """校验影响来源和请求标识。不能把核实本次配置解释成已扫描所有成员或最终生效。"""
    detail = reply['accountImpact']
    check(detail == {'direction': direction, 'codes': sorted(codes), 'verified': verified,
                     'protectionMayDecrease': protection, 'subjectId': subject,
                     'roleId': role, 'permissionId': permission}, '账户影响、核实范围或标识不符 ' + direction)


def preview(admin, path, kind, codes, *, subject=None, role=None, permission=None, counts=(0, 0)):
    """只针对账户授权，仓库提示为空也必须有独立的账户影响。"""
    result = admin.call('GET', path + '/impact')
    direction = 'RESTORE' if path.endswith('/status') else 'GRANT'
    account_impact(result, direction, codes, subject=subject, role=role, permission=permission)
    check(result['warehouseImpact'] is None and result['kind'] == kind, '预览风险等级或仓库影响不符')
    check((result['accounts'], result['effective']) == counts, '配置人数或新增有效授权人数不符')
    if kind == 'NONE':
        check(result['fingerprint'] is None, '普通授权不增加确认指纹')
        return None
    check(set(result['sensitive']) == set(codes) and len(result['fingerprint']) == 64,
          '敏感权限或确认指纹不符')
    return {'answer': '我已了解该风险' if kind == 'TEXT' else kind, 'fingerprint': result['fingerprint']}


def context(client, permissions):
    """本人入口与全局管理分开核对。授权变更后继续使用原令牌，必须按实际权限刷新。"""
    current = client.call('GET', CONTEXT)
    routes = {child['route'] for item in current['menus'] for child in item['children']}
    check(set(current['permissions']) == permissions
          and ('UserManagement' in routes) == bool(permissions & {DIRECTORY, READ}),
          '菜单、有效权限与实际赋权不一致')
    return current


def person(web, admin, name):
    password = secrets.token_hex(20)
    uid = admin.create(name, password)
    check(uid.isdecimal() and int(uid) > 0, '需要真实账户 ID')
    # 当前发行物的客户端由入口确定。跨用户与重登不得切回旧的授权协议。
    return uid, type(admin)(web, name, password), password


def edit(client, target, nickname, status):
    """既有客户端可以省略原值，但普通目标和本人都必须满足 L3 读取及修改双权。"""
    result = client.call('PUT', f'{USERS}/{target}/profile', {'nickname': nickname}, status)
    if status == 200:
        check(set(result) == ACCOUNT_FIELDS and result['id'] == target
              and result['profile']['nickname'] == nickname and result['profile']['avatar'] == 'existing.png'
              and result['actions'] == [] and result['protectedAccount'] is None, '编辑回执不兼容')


def paired_grants(lab, web, admin, db, *, sensitive):
    """新装和真实升级库共用。R 和 U 分属不同角色，分开验证两种顺序、重复来源和最后收回。"""
    lab.assert_lab()
    codes = admin.catalog()
    check(codes[READ]['delegable'] and codes[READ]['sensitive'] is sensitive
          and codes[DIRECTORY]['delegable'] and not codes[DIRECTORY]['sensitive'], '两种读取策略前提不符')
    tag = secrets.token_hex(3)
    target = admin.create('ordinary.' + tag, secrets.token_hex(20))
    for idx, sequence in enumerate(((READ, UPDATE), (UPDATE, READ))):
        name = f'combo{idx}.{tag}'
        uid, first, password = person(web, admin, name)
        path = f'{USERS}/{uid}'
        held = {}

        def confirm_state(suspended=None):
            permissions = {code for role, code in held.items() if role != suspended}
            expected = 200 if {READ, UPDATE} <= permissions else 403
            actual = {row['id']: row['enabled'] for row in admin.call('GET', path + '/roles')}
            check(actual == {role: role != suspended for role in held}, '已配置角色来源或启停状态不符')
            protected = UPDATE in held.values() or (sensitive and READ in held.values())
            check(admin.call('GET', path)['protectedAccount'] is protected, '组合后的持有人保护不符')
            before = admin.call('GET', f'{USERS}/{target}')
            check(UPDATE in before['actions'], '双权对照目标应可编辑')
            # 原令牌与再次登录必须得到相同的决策，不能依赖客户端刷新才能生效。
            for number, client in enumerate((first, Browser(web, name, password))):
                context(client, permissions)
                if READ in permissions:
                    view = client.call('GET', f'{USERS}/{target}')
                    check((UPDATE in view['actions']) == (expected == 200), '可办动作与编辑授权不一致')
                else:
                    client.call('GET', f'{USERS}/{target}', expect=403)
                edit(client, target, f'核对{idx}{number}', expected)
            if expected == 403:
                check(admin.call('GET', f'{USERS}/{target}') == before, '被拒绝的组合仍改变了原资料')

        for index, code in enumerate((*sequence, READ)):
            role = admin.role(f'pair{idx}{index}-{tag}', [])
            pid = codes[code]['id']
            restricted = code == UPDATE or sensitive
            bind = f'{ROLES}/{role}/permissions/{pid}'
            notice = preview(admin, bind, 'NOTICE' if restricted else 'NONE', [code], role=role, permission=pid)
            check(admin.call('PUT', bind, notice) is True, '空角色绑定应有实际变更')
            assignment = path + '/roles/' + role
            already = code in held.values()
            check_body = preview(admin, assignment, 'CHECK' if restricted else 'NONE', [code],
                                 subject=uid, role=role, counts=(1, int(not already)) if restricted else (0, 0))
            if restricted:
                admin.call('PUT', assignment, expect=409)
            check(admin.call('PUT', assignment, check_body) is True, '授予角色失败')
            held[role] = code
            confirm_state()
            if index == 1 and not sensitive:
                # 存量 1/0 的唯一完整读取来源停用后仍保留绑定。恢复时不应按新装的敏感策略强制确认。
                reader = next(key for key, value in held.items() if value == READ)
                endpoint = f'{ROLES}/{reader}'
                account_impact(admin.call('GET', endpoint + '/disable-impact'), 'SUSPEND', [READ], role=reader)
                admin.call('PUT', endpoint + '/status', {'enabled': False})
                confirm_state(suspended=reader)
                preview(admin, endpoint + '/status', 'NONE', [READ], role=reader)
                admin.call('PUT', endpoint + '/status', {'enabled': True})
                confirm_state()
                print('PASS A21/A23 存量 1/0 唯一完整读取角色停用后编辑 403，恢复 NONE 无指纹，'
                      '原会话与重新登录均恢复编辑 200，绑定及修改持有人保护保留')
        # 逐个解除完整读取来源，最后移除修改配置。另一角色仍有 R 时不能报已收权。
        for role, code in sorted(held.copy().items(), key=lambda row: row[1] == UPDATE):
            assignment = path + '/roles/' + role
            account_impact(admin.call('GET', assignment + '/removal-impact'), 'REMOVE', [code],
                           subject=uid, role=role, protection=code == UPDATE or sensitive)
            check(admin.call('DELETE', assignment) is True, '解除普通来源失败')
            del held[role]
            confirm_state()
        # 新增三次普通角色分配、三次独立撤销。原有审计不进入本样本。
        audit = lab.query(f"""SELECT action,COUNT(*) FROM permission_audit
            WHERE subject_id={uid} AND operator_id={int(lab.s['first_id'])}
            GROUP BY action ORDER BY action""", db)
        check(audit.splitlines() == ['ASSIGN_ROLE\t3', 'REVOKE_ROLE\t3'], '个人角色增减审计数量不符')
        confirmed = lab.query(f"""SELECT COUNT(*) FROM reference_grant_confirmation WHERE subject_id={uid}
            AND action='ASSIGN_ROLE' AND confirmation_type='CHECK'""", db)
        check(int(confirmed) == (3 if sensitive else 1), '敏感分配审计数量不符')
        print('PASS A21/A23', '新装' if sensitive else '存量 1/0', '先读后改' if idx == 0 else '先改后读',
              '原会话与重新登录的三次分配和三次撤销均 403/200/200/200/403/403，普通与敏感预览、保护、角色增减审计 3+3')


def upgraded(lab, web, admin, db):
    """仅在已提交并核对继承的 1/0 存量样本上验证，策略、审计与新增业务和旧基线分计。"""
    profile_policy_roundtrip(lab, db, admin, admin.catalog()[READ]['id'], False)
    paired_grants(lab, web, admin, db, sensitive=False)


def new_catalog(admin):
    """系统角色只读绑定与权限目录逐项比对，两种分组各自计数。"""
    pages = [admin.call('GET', f'{CAT}?pageNumber={page}&pageSize=20') for page in (1, 2)]
    check([len(page['items']) for page in pages] == [20, 8]
          and all(page['totalItems'] == 28 for page in pages), '新装权限分页应为 20+8')
    entries = [item for page in pages for item in page['items']]
    check(set(item['code'] for item in entries) == READS | WRITES | CORE
          and [len(READS), len(WRITES), len(CORE)] == [7, 11, 10], '三个权限用途分组不符')
    accounts = {'user', 'role', 'permission', 'organization'}
    groups = [item['code'].split(':')[0] for item in entries]
    check(sum(name in accounts for name in groups) == 19
          and sum(name in {'warehouse', 'product'} for name in groups) == 9, '组织与权限、基础资料分组不符')
    for item in entries:
        code = item['code']
        check(item['sensitive'] is (code not in READS or code == READ)
              and item['delegable'] is (code not in CORE)
              and item['protectionMutable'] is (code in READS)
              and item['statusMutable'] is (code in WRITES), '实际策略与原始分类不符')
    system, = [r['id'] for r in admin.call('GET', ROLES + PAGE)['items'] if r['protectedRole']]
    assigned = admin.call('GET', f'{ROLES}/{system}/permissions')
    check({r['code']: r for r in assigned} == {r['code']: r for r in entries}, '系统角色只读配置与目录不符')
    print('PASS A21 目录 20+8，系统绑定 28，读取/写入/核心 7/11/10，组织权限/基础资料 19/9，'
          '可委派/禁止 18/10，敏感/普通 22/6')


def edit_rights(lab, web, admin):
    """A07、A18、A19、A20、A22。在原令牌上授予、撤销并交叉验证详情、资料回执与旧端直调。"""
    from t05 import pair
    catalog = admin.catalog()
    creator, office, _ = person(web, admin, 'qa.create')
    create_role = admin.role('create-only', [catalog['user:create']['id']])
    admin.grant(f'{USERS}/{creator}/roles/{create_role}', 'CHECK')
    context(office, {'user:create'})
    mark, initial = secrets.token_hex(8), secrets.token_hex(20)
    profile = {'nickname': '合成核对人员', 'avatar': 'existing.png',
               'phone': 'only-' + mark, 'email': mark + '@example.test'}
    web.secret_values.update({mark, initial})
    created = office.call('POST', USERS, {'username': 'QA.Check', 'password': initial, 'profile': profile})
    target = created['id']
    check(target.isdecimal() and created == {'id': target, 'profile': profile, 'username': 'qa.check',
          'protectedAccount': False, 'status': 'NORMAL', 'actions': []}, '独立开户回执不准确')
    path = f'{USERS}/{target}'
    message = office.call('POST', USERS, {'username': 'qa.check', 'password': initial,
                                         'profile': {'nickname': '另一人'}}, 409)
    check(mark not in message and profile['nickname'] not in message and not admin.call('GET', path + '/roles'),
          '重名泄露旧资料或开户附带角色')
    office.call('GET', path, expect=403)

    uid, client, _ = person(web, admin, 'qa.reads')
    roles = {code: admin.role(name, [catalog[code]['id']]) for code, name in
             ((READ, 'read-only'), (DIRECTORY, 'directory-only'), (UPDATE, 'update-only'))}
    links = {code: f'{USERS}/{uid}/roles/{role}' for code, role in roles.items()}
    me = f'{USERS}/{uid}'

    def verify(allowed):
        context(client, allowed)
        self_info = client.call('GET', '/api/auth/me')
        check(self_info['userId'] == uid and set(self_info) == {'userId', 'username', 'nickname'}, '本人入口字段')
        if READ not in allowed:
            for resource in (USERS + PAGE, path, me, USERS + '/9223372036854775807'):
                denied = client.call('GET', resource, expect=403)
                check(mark not in denied and profile['nickname'] not in denied, '拒绝响应披露账户资料')
        else:
            account = client.call('GET', path)
            check(set(account) == ACCOUNT_FIELDS and account['profile'] == profile
                  and account['protectedAccount'] is None and not account['actions'], '单独读取不授予办理动作')
            check(account in client.call('GET', USERS + PAGE)['items'], '旧列表与详情不符')
            client.call('GET', me)
            client.call('GET', USERS + '/9223372036854775807', expect=404)
        for resource in (path, me):
            for body in ({'nickname': '不得写入'}, {'nickname': '不得写入', 'original': profile}):
                client.call('PUT', resource + '/profile', body, 403)
        check(admin.call('GET', path)['profile'] == profile
              and admin.call('GET', me)['profile']['nickname'] == 'qa.reads',
              '缺少任一权限不应写入')

    verify(set())
    admin.grant(links[READ], 'CHECK')
    verify({READ})
    admin.grant(links[DIRECTORY], 'NONE')
    verify({READ, DIRECTORY})
    # 保留原会话，撤掉完整读取后目录菜单不消失，旧端详情、编辑和全量列表均被拒绝。
    admin.call('DELETE', links[READ])
    verify({DIRECTORY})
    admin.grant(links[UPDATE], 'CHECK')
    verify({DIRECTORY, UPDATE})
    admin.call('DELETE', links[DIRECTORY])
    verify({UPDATE})
    admin.call('DELETE', links[UPDATE])
    verify(set())
    admin.call('GET', USERS + PAGE + '&keyword=invalid', expect=400)
    print('PASS A07/A18/A19/A20/A22 本人、四种读取、仅改、目录与修改，原会话降权、独立开户和拒绝回执')

    role = admin.role('profile-editor', [catalog[READ]['id'], catalog[UPDATE]['id']])
    sessions = []
    for name in ('editor.a', 'editor.b'):
        editor, session, _ = person(web, admin, name)
        admin.grant(f'{USERS}/{editor}/roles/{role}', 'CHECK')
        context(session, {READ, UPDATE})
        detail = session.call('GET', path)
        check(detail['profile'] == profile and detail['actions'] == [UPDATE], '两个独立编辑者均应取得相同原值')
        sessions.append(session)
    left, right = sessions
    submissions = [{'nickname': name, 'original': profile} for name in ('甲已核实', '乙已核实')]
    results = pair(lambda: left.call('PUT', path + '/profile', submissions[0], None),
                   lambda: right.call('PUT', path + '/profile', submissions[1], None))
    check(sorted(results) == [200, 409], '同一原资料并发编辑未产生唯一胜者')
    winner = submissions[results.index(200)]['nickname']
    check(admin.call('GET', path)['profile'] == {'nickname': winner, 'avatar': profile['avatar'],
                                                 'phone': None, 'email': None}, '提交终态必须等于胜者且保留头像')
    edit(client, target, '不得覆盖成功值', 403)
    check(lab.query(f'SELECT nickname,avatar,eligibility_version FROM user_account WHERE id={target}', FRESH)
          == f"{winner}\texisting.png\t1", '实际存储终态或资格版本不符')
    edit(left, left.call('GET', '/api/auth/me')['userId'], '双权编辑本人', 200)
    edit(left, target, '兼容旧端', 200)

    # 在同批隔离库暂撤权威关系的读取许可，确保先决条件故障不能降级为合法空页或普通失权。
    lab.query(f'REVOKE SELECT ON {FRESH}.permission_subject_role FROM runtime')
    try:
        left.call('GET', path, expect=503)
        edit(left, target, '依赖异常时不可写入', 503)
    finally:
        lab.query(f'GRANT SELECT ON {FRESH}.permission_subject_role TO runtime')
    check(left.call('GET', path)['profile']['nickname'] == '兼容旧端', '权威故障前后资料不符')
    print('PASS A12/A15/A20 两个编辑者基于同一原值并发，200+409，头像、版本保持；前置权威 503 恢复后无错误写入')
    pid = catalog[UPDATE]['id']
    operation = f'{CAT}/{pid}'
    account_impact(admin.call('GET', operation + '/disable-impact'), 'SUSPEND', [UPDATE], permission=pid)
    admin.call('PUT', operation + '/status', {'enabled': False}, 204)
    for client in sessions:
        context(client, {READ})
        edit(client, target, '停用后不可改', 403)
    resume = admin.call('GET', operation + '/status/impact')
    account_impact(resume, 'RESTORE', [UPDATE], permission=pid)
    check(resume['kind'] == 'CHECK' and resume['effective'] >= len(sessions), '恢复修改应包含实际获权的编辑者')
    admin.grant(operation + '/status', 'CHECK', 204)
    for client in sessions:
        context(client, {READ, UPDATE})
    print('PASS A21/A23 全局停用修改保留完整读取，两人拒绝，恢复 CHECK 后原会话恢复双权')


@contextmanager
def without_system_permission(lab, code):
    """仅独占容器可短时移除系统角色的一项绑定，精确恢复原主键，不添加替代身份。"""
    lab.assert_lab()
    check(code in READS | CORE, '只模拟已知的系统授权缺失')
    relation = lab.query(f"""SELECT rp.role_id,rp.permission_id FROM permission_role_permission rp
        JOIN permission_role r ON r.id=rp.role_id
        JOIN permission_definition d ON d.id=rp.permission_id
        WHERE r.scope_id=0 AND r.code='system-admin' AND r.enabled=1 AND d.enabled=1
        AND d.code='{code}'""", FRESH)
    role, permission = map(int, relation.split('\t'))
    predicate = f'scope_id=0 AND role_id={role} AND permission_id={permission}'
    check(lab.query(f'DELETE FROM permission_role_permission WHERE {predicate}; SELECT ROW_COUNT()', FRESH) == '1',
          '受控缺权夹具未就绪')
    try:
        yield
    finally:
        restored = lab.query(f"""INSERT INTO permission_role_permission(scope_id,role_id,permission_id)
                   VALUES(0,{role},{permission}); SELECT COUNT(*) FROM permission_role_permission WHERE {predicate}""",
                             FRESH)
        check(restored == '1', '系统角色原关系未恢复')


def governance(lab, web, admin):
    """A13、A18。分开核对独立关系读取、失效普通绑定回收、授予和仓库读取/预览/保存。"""
    from t05 import proposal, scope
    uid, other, _ = person(web, admin, 'qa.return')
    path = f'{USERS}/{uid}'
    catalog = admin.catalog()
    role = admin.role('revocable', [catalog[READ]['id']])
    assigned = path + '/roles/' + role
    check(admin.grant(assigned, 'CHECK'), '失效绑定预置')
    candidate = admin.role('candidate', [catalog[DIRECTORY]['id']])
    additional = path + '/roles/' + candidate
    admin.call('PUT', f'{ROLES}/{role}/status', {'enabled': False})
    check(admin.call('GET', path)['protectedAccount'], '停用关系仍须保护')
    pending = proposal(admin, uid, 'ALL', risk=True)
    state = admin.call('GET', scope(uid))
    # 纯账户预览不应依赖仓库核对资格。撤销核对仍需独立提示风险。
    with without_system_permission(lab, 'warehouse:read'):
        preview(admin, additional, 'NONE', [DIRECTORY], role=candidate, subject=uid)
        review = admin.call('GET', assigned + '/removal-impact')
        account_impact(review, 'REMOVE', [READ], role=role, subject=uid, protection=True)
        check(review['warehouseImpact'], '仓库核对不足时不可宣称已核实')
    with without_system_permission(lab, 'user:role:manage'):
        admin.call('GET', path + '/roles', expect=403)
        admin.call('DELETE', assigned, expect=403)
    other.call('GET', path + '/roles', expect=403)
    other.call('DELETE', assigned, expect=403)
    first = int(lab.s['first_id'])
    counts = """SELECT COUNT(*) FROM permission_audit;
                SELECT COUNT(*) FROM reference_grant_confirmation;
                SELECT COUNT(*) FROM audit_event"""
    before = lab.query(counts, FRESH)
    with without_system_permission(lab, READ):
        allowed = set(admin.call('GET', CONTEXT)['permissions'])
        check({DIRECTORY, 'user:role:manage', 'warehouse:read'} <= allowed
              and not allowed & {READ, 'warehouse:scope:manage'}, '缺少完整读取时治理权限不应被整体删除')
        admin.call('GET', USERS + PAGE, expect=403)
        admin.call('GET', path, expect=403)
        admin.call('GET', scope(uid), expect=403)
        admin.call('POST', scope(uid) + '/impact', {k: pending[k] for k in ('read', 'write', 'version')}, 403)
        admin.call('PUT', scope(uid), pending, 403)
        admin.call('GET', additional + '/impact', expect=403)
        admin.call('PUT', additional, expect=403)
        check(lab.query(counts, FRESH) == before, '拒绝期间管理关系或成功审计发生改变')
        held, = admin.call('GET', path + '/roles')
        check(held['id'] == role and held['enabled'] is False, '失效关系仍应可读取')
        account_impact(admin.call('GET', assigned + '/removal-impact'), 'REMOVE', [],
                       role=role, subject=uid, verified=False)
        # 独立撤销不要求任何强制预览或用户资料读取；另一个会话直接办理。
        holder = type(admin)(web, LOGIN, lab.s['first'])
        check(holder.call('DELETE', assigned) is True and not admin.call('GET', path + '/roles'),
              '缺少完整读取仍应能收回失效普通绑定')
    check(admin.call('GET', scope(uid)) == state and not admin.call('GET', path)['protectedAccount'],
          '拒绝后仓库范围或合法收权后的保护状态错误')
    previous = list(map(int, before.splitlines()))
    check(list(map(int, lab.query(counts, FRESH).splitlines())) == [previous[0] + 1, *previous[1:]],
          '只能新增一条成功撤销审计')
    check(lab.query(f"""SELECT action,operator_id FROM permission_audit WHERE subject_id={uid}
              AND role_id={role} ORDER BY id DESC LIMIT 1""", FRESH) == f'REVOKE_ROLE\t{first}', '撤销归属不符')
    print('PASS A13/A18 缺完整读取的系统管理员，仓库 GET/POST/PUT 各 1 次 403，授予预览和直调 403')
    print('PASS A13/A18 独立关系 GET 200、DELETE 200，仅撤销审计 +1，缺管理动作或资格拒绝，仓库范围不变')


def role_restoration(lab, web, admin):
    """角色已有成员且存在其他生效来源。绑定仍需文字确认，重新启用没有增量时不强加确认。"""
    uid, client, _ = person(web, admin, 'qa.duplicate')
    pid = admin.catalog()[READ]['id']
    original = admin.role('existing-reader', [pid])
    duplicate = admin.role('duplicate-reader', [])
    path = f'{USERS}/{uid}/roles/'
    check(admin.grant(path + original, 'CHECK') and admin.grant(path + duplicate, 'NONE'), '重复来源测试前置')
    permission = f'{ROLES}/{duplicate}/permissions/{pid}'
    confirm = preview(admin, permission, 'TEXT', [READ], role=duplicate, permission=pid, counts=(1, 0))
    check(admin.call('PUT', permission, confirm), '有成员角色应以文字确认敏感绑定')
    check(lab.query(f"""SELECT COUNT(*) FROM reference_grant_confirmation WHERE action='BIND_PERMISSION'
             AND role_id={duplicate} AND permission_id={pid} AND scope_hash='{confirm["fingerprint"]}'
             AND sensitive_codes='user:read' AND account_count=1 AND effective_count=0 AND confirmation_type='TEXT'""",
                    FRESH) == '1', '敏感绑定确认审计必须记录真实增量')
    status = f'{ROLES}/{duplicate}/status'
    admin.call('PUT', status, {'enabled': False})
    preview(admin, status, 'NONE', [READ], role=duplicate, counts=(1, 0))
    admin.call('PUT', status, {'enabled': True})
    account_impact(admin.call('GET', permission + '/removal-impact'), 'REMOVE', [READ],
                   role=duplicate, permission=pid, protection=True)
    check(admin.call('DELETE', permission), '重复绑定移除失败')
    context(client, {READ})
    check(admin.call('GET', f'{USERS}/{uid}')['protectedAccount'], '另有来源时不得解除保护')
    print('PASS A21/A23 有成员角色绑定完整读取 TEXT，已有其他来源 1 人、新增生效 0 人，恢复 NONE')
    # 解除后沿原路径再次核对。角色和权限定义仍在，不能据此证明所选绑定还在。
    assignment = path + original
    account_impact(admin.call('GET', assignment + '/removal-impact'), 'REMOVE', [READ],
                   subject=uid, role=original, protection=True)
    check(admin.call('DELETE', assignment), '最后的完整读取来源未收回')
    context(client, set())
    check(not admin.call('GET', f'{USERS}/{uid}')['protectedAccount'], '末项敏感配置移除后仍受保护')
    for link, identifiers in ((permission, {'role': duplicate, 'permission': pid}),
                              (assignment, {'subject': uid, 'role': original})):
        stale = admin.call('GET', link + '/removal-impact')
        account_impact(stale, 'REMOVE', [], **identifiers, verified=False)
        check(stale['warehouseImpact'] == '仓库资格影响尚需由有权核对成员、权限和仓库范围的管理员核对。',
              '不存在的绑定不得提示已核实仓库影响')
    print('PASS A13/A21 两次真实解除后再查个人角色和角色权限影响，均未核实，无编码、无降低保护断言')


def duty(lab, web, admin):
    """双岗实办的 HTTP 层。登录、全局动作停用和人工复核后的再次办理均走真实服务。"""
    catalog = admin.catalog()
    disable = 'user:disable'
    reset, leave = 'qa.reset', 'qa.leave'
    roles = {}

    def member(name, code, permissions):
        if code not in roles:
            roles[code] = admin.role(code, [catalog[p]['id'] for p in sorted(permissions)])
        uid, client, pwd = person(web, admin, name)
        expected = 'NONE' if permissions == {DIRECTORY} else 'CHECK'
        check(admin.grant(f'{USERS}/{uid}/roles/{roles[code]}', expected), '岗位分配失败')
        context(client, permissions)
        return uid, client, pwd

    def state(uid, status='NORMAL', version=1):
        value = lab.query(f'SELECT status,eligibility_version FROM user_account WHERE id={uid}', FRESH)
        check(value == f'{status}\t{version}', f'用户状态或资格版本偏离预期 {status} v{version}')

    def change(by, uid, status):
        password = secrets.token_hex(20)
        web.secret_values.add(password)
        by.call('POST', f'{USERS}/{uid}/reset-password', {'newPassword': password}, status)
        return password

    def depart(by, uid, status):
        by.call('PUT', f'{USERS}/{uid}/status', {'status': 'DISABLED'}, status)

    operator, it, _ = member('qa.it', 'duty-it', {DIRECTORY, RESET})
    _, hr, _ = member('qa.hr', 'duty-hr', {READ, disable, 'user:restore'})
    staff, worker, _ = member('qa.staff', 'duty-directory', {DIRECTORY})
    off, former, _ = member('qa.former', 'duty-directory', {DIRECTORY})
    first, current, _ = member(reset, 'duty-reader', {READ})
    second, retiring, prior = member(leave, 'duty-reader', {READ})
    for uid in (staff, off, first, second):
        path = f'{USERS}/{uid}'
        # 同名人员逐一按 ID 区分。普通经办人不得取得保护细节。
        admin.call('PUT', path + '/profile', {'nickname': '林舟'})
        protected = uid in (first, second)
        check(admin.call('GET', path)['protectedAccount'] is protected, '持有人保护与实际授予不符')
        view = hr.call('GET', path)
        check(view['protectedAccount'] is None and (disable in view['actions']) is not protected,
              '人事动作或保护信息越界')
        it.call('GET', path, expect=403)
    it.call('GET', USERS + PAGE, expect=403)
    change(it, operator, 403)
    change(it, lab.s['first_id'], 403)
    depart(hr, lab.s['first_id'], 403)
    updated = change(it, staff, 204)
    web.rejected_before_expiry(worker.token)
    state(staff, version=2)
    context(Browser(web, 'qa.staff', updated), {DIRECTORY})
    state(off)
    depart(hr, off, 204)
    web.rejected_before_expiry(former.token)
    state(off, 'DISABLED', 2)
    replaced = change(it, off, 204)
    state(off, 'DISABLED', 3)
    Browser(web, 'qa.former', replaced, 401)
    restore = f'{USERS}/{off}/restore-impact'
    account_impact(hr.call('GET', restore), 'RESTORE', [], subject=off, verified=False)
    account_impact(admin.call('GET', restore), 'RESTORE', [DIRECTORY], subject=off)
    hr.call('PUT', f'{USERS}/{off}/status', {'status': 'NORMAL'}, 204)
    context(Browser(web, 'qa.former', replaced), {DIRECTORY})
    state(off, version=4)
    print('PASS A07/A12/A23 同名普通员工 IT 仅目录可重置，人事停用，停用重置仍停用，恢复后保留原授权')

    def blocked():
        change(it, first, 403)
        depart(hr, second, 403)
        state(first)
        state(second)

    blocked()
    role = roles['duty-reader']
    path = f'{ROLES}/{role}'
    account_impact(admin.call('GET', path + '/disable-impact'), 'SUSPEND', [READ], role=role)
    admin.call('PUT', path + '/status', {'enabled': False})
    for uid, client in ((first, current), (second, retiring)):
        context(client, set())
        check(admin.call('GET', f'{USERS}/{uid}')['protectedAccount'], '停用仍保留受保护的配置')
    blocked()
    confirm = preview(admin, path + '/status', 'CHECK', [READ], role=role, counts=(2, 2))
    admin.call('PUT', path + '/status', {'enabled': True, 'confirmation': confirm})
    context(current, {READ})
    context(retiring, {READ})
    # 退出唯一值守会话，普通岗位不会因暂时无人可办而自动得到管理资格。
    admin.call('POST', '/api/auth/logout', expect=204)
    web.rejected_before_expiry(admin.token)
    blocked()
    admin = type(admin)(web, LOGIN, lab.s['first'])
    for action in (RESET, disable):
        status = f'{CAT}/{catalog[action]["id"]}/status'
        admin.call('PUT', status, {'enabled': False}, 204)
        if action == RESET:
            change(admin, first, 403)
        else:
            depart(admin, second, 403)
        blocked()
        admin.grant(status, 'CHECK', 204)
    for uid, name, action in ((first, reset, RESET), (second, leave, disable)):
        detail = admin.call('GET', f'{USERS}/{uid}')
        check(detail['id'] == uid and detail['username'] == name and detail['protectedAccount']
              and action in detail['actions'], '值守复核目标或动作失败')
    restored = change(admin, first, 204)
    web.rejected_before_expiry(current.token)
    state(first, version=2)
    context(Browser(web, reset, restored), {READ})
    state(second)
    depart(admin, second, 204)
    web.rejected_before_expiry(retiring.token)
    state(second, 'DISABLED', 2)
    Browser(web, leave, prior, 401)
    print('PASS A21/A23 值守 HTTP 停用角色仍受保护，恢复 CHECK 新增生效 2 人，'
          '唯一管理员退出及全局动作停用时拒绝，复核后分别重置和离职停用 204，旧令牌失效')
    return admin


def same_name(lab, web, admin):
    """同名目标以开户 ID、用户名及角色编码核实。先授角色再配范围，独立复核另一人及两张审计表。"""
    from t05 import WAREHOUSES, grant, scope, unit, visible, warehouse
    org = unit(admin, 'Logistics')['id']
    east, west = [admin.call('POST', WAREHOUSES, warehouse(code, org))['id'] for code in ('East', 'West')]
    employee, new, _ = person(web, admin, 'qa.east')
    other, namesake, _ = person(web, admin, 'qa.west')
    for uid, username in ((employee, 'qa.east'), (other, 'qa.west')):
        path = f'{USERS}/{uid}'
        admin.call('PUT', path + '/profile', {'nickname': '同名（员工）→当班'})
        detail = admin.call('GET', path)
        check(detail['id'] == uid and detail['username'] == username and not admin.call('GET', path + '/roles'),
              '办前身份与关系核实失败')
    other_scope = admin.call('GET', scope(other))
    role = admin.role('stock-reader', [admin.catalog()['warehouse:read']['id']])
    path = f'{USERS}/{employee}/roles/{role}'
    review = admin.call('GET', path + '/impact')
    account_impact(review, 'GRANT', [], subject=employee, role=role)
    check(review['kind'] == 'NONE' and review['warehouseImpact'], '普通仓库查询预览缺失')
    check(admin.call('PUT', path), '员工查询授权未提交')
    binding, = admin.call('GET', f'{USERS}/{employee}/roles')
    check(binding['id'] == role and binding['code'] == 'stock-reader', '人员与授权角色不符')
    visible(new, [])
    grant(admin, employee, 'SPECIFIED', [east], write_mode='NONE')
    visible(new, [east])
    new.call('GET', WAREHOUSES + '/' + east)
    new.call('GET', WAREHOUSES + '/' + west, expect=403)
    namesake.call('GET', WAREHOUSES + PAGE, expect=403)
    check(not admin.call('GET', f'{USERS}/{other}/roles') and admin.call('GET', scope(other)) == other_scope,
          '同名人员授权发生变化')
    audits = lab.query(f"""SELECT 'role',subject_id,operator_id FROM permission_audit WHERE action='ASSIGN_ROLE'
        AND role_id={role} AND subject_id IN ({employee},{other});
        SELECT 'scope',resource_id,operator_id FROM audit_event WHERE module_code='warehouse'
        AND action_code='scope.change' AND resource_type='user'
        AND resource_id IN ('{employee}','{other}') AND result='SUCCESS'""", FRESH)
    check(audits.splitlines() == [f"{kind}\t{employee}\t{lab.s['first_id']}" for kind in ('role', 'scope')],
          '角色和范围授权审计归属错误')
    print('PASS A13 同名目标授予查询角色、仅东仓范围，员工东仓 200、西仓 403，同名另一人无变更，两类审计分别 +1')


def fresh(lab, web, admin):
    """仅在新装的独立 FRESH 实例上执行，双权按新装默认值核验。"""
    lab.assert_lab()
    new_catalog(admin)
    edit_rights(lab, web, admin)
    paired_grants(lab, web, admin, FRESH, sensitive=True)
    admin = duty(lab, web, admin)
    role_restoration(lab, web, admin)
    governance(lab, web, admin)
    same_name(lab, web, admin)
