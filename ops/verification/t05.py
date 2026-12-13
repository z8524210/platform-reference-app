"""T05 验收。只允许本次新建的 tmpfs MySQL 和一次性凭据，执行结束核对标签后回收。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from threading import Barrier
from xml.etree import ElementTree

from bootstrap_tool import options, payload, probe
from t04_mysql import APP, DB, LOGIN, Lab, check, run, success, write_private
from t04_r02 import (Browser, CAT, CONTEXT, FRESH, PAGE, ROLES, USERS, batch_grants, business,
                     browser as r03_browser, compatibility, preview_server, start)
from t04_r03_sql import audit_schema, initialize
from time_01 import comments

PRODUCTS = '/api/admin/products'
WAREHOUSES = '/api/admin/warehouses'
UNITS = '/api/admin/organizations'
OPTIONS = WAREHOUSES + '/organizations'
WAREHOUSE_ACTIONS = ('warehouse:read', 'warehouse:create', 'warehouse:update', 'warehouse:status')


def deploy(lab, args):
    """真实 Java 工具仅用开户专用权限，权限初始化由另一个身份在独占部署窗口执行。"""
    cli = [lab.java, '-jar', args.tool]
    lab.query("ALTER USER 'bootstrap'@'%' REQUIRE SSL")
    for schema in (DB, FRESH):
        probe(cli, lab.s['port'], schema, lab.s['bootstrap'], 'DB_CHECK_OK')
        result = run(cli + options(lab, args.jar, schema) + ['--keys', 'check', '--key-dir', lab.work / 'keys'],
                     cwd=lab.work, data=payload(lab), timeout=120)
        check(all(lab.s[k] not in result.stdout + result.stderr for k in ('bootstrap', 'first')),
              '开户工具输出包含凭据')
        success(result, 'Java 专用工具开户')
        check(lab.query('SELECT first_user_id,closed_by FROM user_bootstrap', schema)
              == f"{lab.s['first_id']}\t{lab.s['actor']}", '账户与批准主体不符')
        initialize(lab, schema)
        audit_schema(lab, schema)
    for role in ('bootstrap', 'deploy'):
        lab.query(f"ALTER USER '{role}'@'%' ACCOUNT LOCK")
        check('3118' in lab.sql('SELECT 1', FRESH, role).stderr, '专用账号未锁定')
    (lab.work / 'deployment/approval.properties').unlink()
    print('双库均已用 Java 工具开户、初始化，开户及授权身份锁定')


def integration(lab, args):
    """只运行批准的两个实库测试，不给 Maven 开户身份，不把含环境的 Maven 报告输出到证据。"""
    server_dir = args.jar.parents[1]
    tests = ['MySqlConnectionIT', 'CredentialFailureIT']
    command = ['mvn', '-o', '-B', '-Dmaven.repo.local=' + str(args.it_repo), '-Dtest=' + ','.join(tests), 'test']
    result = run(command, env={**os.environ, **lab.env(DB, 'runtime')}, cwd=server_dir, timeout=180)
    success(result, '实库 IT')
    reports = server_dir / 'target/surefire-reports'
    for test in tests:
        report, = reports.glob('TEST-*.' + test + '.xml')
        suite = ElementTree.parse(report).getroot()
        check([suite.get(key) for key in ('tests', 'failures', 'errors', 'skipped')] == ['1', '0', '0', '0'],
              test + ' 实库检查失败')
        print(test, '1 项通过，无错误、失败或跳过')


def pair(left, right):
    """独立客户端同时发请求，核对允许的串行结果，并另查终态。"""
    barrier = Barrier(2)

    def execute(action):
        barrier.wait(timeout=10)
        return action()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return tuple(pool.map(execute, (left, right)))


def product_checks(admin, other):
    body = {'code': 'ITEM-01', 'name': '橡胶圈', 'unit': '个', 'description': '耐热'}
    admin.call('POST', PRODUCTS, {**body, 'unit': ''}, 400)
    admin.call('POST', PRODUCTS, {**body, 'code': 'invalid code'}, 400)
    item = admin.call('POST', PRODUCTS, body)
    admin.call('POST', PRODUCTS, body, 409)
    path = PRODUCTS + '/' + item['id']
    edit = {'version': item['version'], 'name': '密封圈', 'description': None}
    for attr in ('unit', 'code'):
        admin.call('PUT', path, {**edit, attr: 'OTHER'}, 400)
    a, b = pair(lambda: admin.call('PUT', path, edit, None),
                lambda: other.call('PUT', path, {**edit, 'name': '备用件'}, None))
    check(sorted([a, b]) == [200, 409], '并发商品修改只能有一个成功')
    detail = admin.call('GET', path)
    check(detail['version'] == item['version'] + 1 and detail['name'] == ('密封圈' if a == 200 else '备用件')
          and detail['unit'] == '个' and detail['code'] == body['code'], '并发终态或稳定字段错误')
    disabled = admin.call('PUT', path + '/status', {'enabled': False, 'version': detail['version']})
    page = admin.call('GET', PRODUCTS + PAGE + '&keyword=ITEM&enabled=false')
    check(page['totalItems'] == 1 and page['items'][0]['id'] == item['id'], '停用商品可按条件查询')
    updated = admin.call('PUT', path, {**edit, 'version': disabled['version']})
    admin.call('PUT', path + '/status', {'enabled': True, 'version': detail['version']}, 409)
    admin.call('PUT', path + '/status', {'enabled': True, 'version': updated['version']})
    actual = admin.call('GET', path)
    check(actual['enabled'] and actual['name'] == edit['name'] and actual['description'] is None, '停用后改资料和恢复')
    print('商品稳定字段、输入拒绝、重复 409、停用检索与恢复、并发 PUT', a, b)


def unit(admin, code, parent=None, expect=200):
    return admin.call('POST', UNITS, {'code': code, 'name': code + '部门', 'sortOrder': 1, 'parentId': parent,
                                      'description': None}, expect)


def warehouse(code, org):
    return {'code': code, 'name': code + '仓库', 'organizationId': org, 'address': '南街', 'description': '周转'}


def details(row, name):
    return {'version': row['version'], 'name': name, 'organizationId': row['organizationId'],
            'address': '东街', 'description': None}


def organization_checks(admin, other):
    root = unit(admin, 'North')
    target = unit(admin, 'South')
    child = unit(admin, 'Branch', root['id'])
    blocked = unit(admin, 'Blocked')
    child_path = UNITS + '/' + child['id']
    inactive = admin.call('PUT', UNITS + '/' + blocked['id'] + '/status',
                          {'version': blocked['version'], 'enabled': False})
    unit(admin, 'Retail', blocked['id'], 409)
    admin.call('PUT', child_path + '/move', {'version': child['version'], 'parentId': blocked['id']}, 409)
    admin.call('POST', WAREHOUSES, warehouse('BadOrg', blocked['id']), 409)
    row = admin.call('POST', WAREHOUSES, warehouse('StoreA', child['id']))
    admin.call('POST', WAREHOUSES, warehouse('StoreA', root['id']), 409)
    path = WAREHOUSES + '/' + row['id']
    actual = admin.call('GET', path)
    admin.call('PUT', path, {**details(actual, '新仓'), 'code': 'NEW'}, 400)
    admin.call('PUT', path, {**details(actual, '新仓'), 'organizationId': blocked['id']}, 409)
    admin.call('PUT', UNITS + '/' + root['id'] + '/status', {'version': root['version'], 'enabled': False}, 409)
    admin.call('PUT', child_path + '/status', {'version': child['version'], 'enabled': False}, 409)
    moved = admin.call('PUT', child_path + '/move', {'version': child['version'], 'parentId': target['id']})
    edit = {'version': child['version'], 'name': '转运部', 'sortOrder': 2, 'description': '华东'}
    admin.call('PUT', child_path, edit, 409)
    child = admin.call('PUT', child_path, {**edit, 'version': moved['version']})
    tree = {r['id']: r for r in admin.call('GET', UNITS)}
    check(tree[child['id']]['parentId'] == target['id'] and admin.call('GET', path)['organizationName'] == '转运部',
          '组织移动、名称变更或仓库关联不一致')
    disabled = admin.call('PUT', path + '/status', {'enabled': False, 'version': row['version']})
    closed = admin.call('PUT', child_path + '/status', {'enabled': False, 'version': child['version']})
    admin.call('PUT', path + '/status', {'enabled': True, 'version': disabled['version']}, 409)
    actual = admin.call('GET', path)
    check(not actual['enabled'] and actual['organizationName'] == '转运部', '停用仓库详情不可丢失')
    edited = admin.call('PUT', path, details(actual, '中转仓'))
    reopened = admin.call('PUT', child_path + '/status', {'version': closed['version'], 'enabled': True})
    check(blocked['id'] not in {org['id'] for org in admin.call('GET', OPTIONS)}, '不可选择停用组织')
    enable = {'enabled': True, 'version': edited['version']}
    a, b = pair(lambda: admin.call('PUT', path + '/status', enable, None),
                lambda: other.call('PUT', child_path + '/status',
                                   {'enabled': False, 'version': reopened['version']}, None))
    check(sorted([a, b]) == [200, 409], '仓库与组织状态竞争必须互斥')
    current = next(org for org in admin.call('GET', UNITS) if org['id'] == child['id'])
    check(admin.call('GET', path)['enabled'] == current['enabled'] == (a == 200), '组织与仓库不能同时失去约束')
    if b == 200:
        admin.call('PUT', child_path + '/status', {'enabled': True, 'version': current['version']})
        admin.call('PUT', path + '/status', enable)
    actual = admin.call('GET', path)
    x, y = pair(lambda: admin.call('PUT', path, details(actual, '一号仓'), None),
                lambda: other.call('PUT', path, details(actual, '二号仓'), None))
    stored = admin.call('GET', path)
    check(sorted([x, y]) == [200, 409] and stored['name'] == ('一号仓' if x == 200 else '二号仓'), '同版本仓库编辑终态')
    for destination in (root['id'], child['id']):
        admin.call('PUT', path, {**details(stored, stored['name']), 'organizationId': destination})
        stored = admin.call('GET', path)
        check(stored['organizationId'] == destination and stored['code'] == 'StoreA', '合法调整归属应保留原编码')
    print('组织移动/停用、祖先、失效归属拒绝、状态竞争', a, b, '仓库并发修改', x, y)
    return row['id'], root['id'], child['id'], inactive['id']


def account(admin, web, name):
    password = secrets.token_hex(18)
    uid = admin.create(name, password)
    return uid, Browser(web, name, password), password


def scope(uid):
    return USERS + '/' + uid + '/warehouse-scope'


def proposal(admin, uid, mode, ids=(), *, risk, changed=True):
    path = scope(uid)
    data = {'mode': mode, 'warehouseIds': list(ids), 'version': admin.call('GET', path)['version']}
    impact = admin.call('POST', path + '/impact', data)
    check(impact['changed'] is changed and impact['requiresCheck'] is risk, '后端风险分级与实际范围变化不符')
    return {**data, 'fingerprint': impact['fingerprint'], 'confirmed': risk}


def grant(admin, uid, mode, ids=(), *, risk=False):
    data = proposal(admin, uid, mode, ids, risk=risk)
    check(admin.call('PUT', scope(uid), data) is True, '范围变更未生效')
    saved = admin.call('GET', scope(uid))
    check(saved['mode'] == mode and set(saved['warehouseIds']) == set(ids)
          and saved['version'] == data['version'] + 1, '范围回读结果不符')
    return data


def visible(client, expected, extra=''):
    result = client.call('GET', WAREHOUSES + PAGE + extra)
    check(result['totalItems'] == len(expected) and {item['id'] for item in result['items']} == set(expected),
          '仓库列表、总数或实际可见集合不一致')


def assignment_fixture(query, actor, uid, org):
    """独占数据库内的已生效任职夹具。运行身份对这两表只有 SELECT。"""
    query(f"""INSERT INTO organization_position
        (scope_id,code,name,enabled,version,create_time,create_by,update_time,update_by)
        VALUES (0,'fixture','验收岗位',1,1,NOW(6),{actor},NOW(6),{actor});
        INSERT INTO organization_assignment
        (scope_id,subject_id,unit_id,position_id,valid_from,version,create_time,create_by,update_time,update_by)
        VALUES (0,{uid},{org},LAST_INSERT_ID(),NOW(6),1,NOW(6),{actor},NOW(6),{actor})""")
    check(query(f"""SELECT COUNT(*) FROM organization_assignment WHERE subject_id={uid} AND unit_id={org}
        AND active_start<=NOW(6) AND valid_until IS NULL AND ended_at IS NULL""") == '1', '任职夹具有效期')


def audit_check(lab, admin, uid, before, after):
    """先制造一次实际 INSERT 拒绝，再重新读取授权、核对已提交明细、版本和事件。"""
    def query(sql):
        return lab.query(sql, FRESH)

    def snapshot():
        return query(f"""SELECT * FROM reference_warehouse_scope WHERE subject_id={uid};
            SELECT warehouse_id FROM reference_warehouse_scope_item WHERE subject_id={uid} ORDER BY warehouse_id;
            SELECT COUNT(*) FROM audit_event""")

    request = proposal(admin, uid, 'SPECIFIED', after, risk=True)
    original = snapshot()
    count = int(query('SELECT COUNT(*) FROM audit_event'))
    query(f'REVOKE INSERT ON {FRESH}.audit_event FROM runtime')
    try:
        message = admin.call('PUT', scope(uid), request, 503)
        check(all(word not in message for word in ('INSERT', 'jdbc:', 'audit_event', 'Exception')), '审计故障泄漏诊断')
    finally:
        query(f'GRANT INSERT ON {FRESH}.audit_event TO runtime')
    check(snapshot() == original, '审计 INSERT 故障应回滚主表、明细和审计')
    since = query('SELECT NOW(6)')
    saved = grant(admin, uid, 'SPECIFIED', after, risk=True)
    details_text = query(f"""SELECT details FROM audit_event WHERE scope_id=0 AND operator_id={lab.s['first_id']}
        AND operator_type='JWT'
        AND module_code='warehouse' AND action_code='scope.change' AND resource_type='user' AND resource_id='{uid}'
        AND result='SUCCESS' AND occurred_at BETWEEN '{since}' AND NOW(6) ORDER BY id DESC LIMIT 1""")
    facts = json.loads(details_text)
    version = saved['version']
    check(facts['beforeMode'] == facts['afterMode'] == 'SPECIFIED' and facts['confirmation'] == 'CHECK'
          and facts['fingerprint'] == saved['fingerprint'] and 'warehouse:update' in facts['sensitive'].split(',')
          and facts['beforeVersion'] == str(version) and facts['afterVersion'] == str(version + 1),
          '成功审计范围、版本或确认类型不符')
    for key, rows in (('beforeIds', before), ('afterIds', after)):
        actual = [value for k in sorted(facts) if k.startswith(key) for value in facts[k].split(',')]
        check(actual == sorted(rows, key=int), '必要审计明细不完整')
    same = proposal(admin, uid, 'SPECIFIED', reversed(after), risk=False, changed=False)
    check(admin.call('PUT', scope(uid), same) is False and int(query('SELECT COUNT(*) FROM audit_event')) == count + 1
          and admin.call('GET', scope(uid))['version'] == version + 1, '重复保存不应改变版本或产生额外变更')
    print('审计实际 INSERT 拒绝 503，主表、明细、事件共同回滚。成功事件操作者', lab.s['first_id'],
          '目标', uid, '版本', version, '→', version + 1, '完整明细', len(before), '→', len(after),
          '字段数', len(facts), '数据库 JSON 文本字节', len(details_text.encode()), '重复保存无新流水')


def isolated_views(client, allowed, hidden, hidden_detail, blocked_org, org):
    """不依赖前端菜单；读总数、访问详情、修改、启停、组织选择分别走独立 HTTP。"""
    visible(client, [allowed])
    visible(client, [], '&keyword=' + hidden_detail['code'])
    page = client.call('GET', WAREHOUSES + '?pageNumber=2&pageSize=1')
    check(page['totalItems'] == 1 and not page['items'], '尾页不能带出其他仓库或无权计数')
    path = WAREHOUSES + '/' + hidden
    client.call('GET', path, expect=403)
    client.call('PUT', path, details(hidden_detail, '不可改'), 403)
    client.call('PUT', path + '/status', {'enabled': False, 'version': hidden_detail['version']}, 403)
    client.call('POST', WAREHOUSES, warehouse('Denied', org), 403)
    client.call('GET', UNITS, expect=403)
    client.call('GET', OPTIONS, expect=403)
    client.call('GET', OPTIONS + '?warehouseId=' + hidden, expect=403)
    choices = client.call('GET', OPTIONS + '?warehouseId=' + allowed)
    check(choices and all(set(c) == {'id', 'name', 'code'} and c['id'] != blocked_org for c in choices),
          '仓库编辑只返回有效组织的必要字段')
    own = client.call('GET', WAREHOUSES + '/' + allowed)
    check(own['organizationName'], '无组织管理权限也能看到归属名称')
    client.call('PUT', WAREHOUSES + '/' + allowed, details(own, '在用仓'))


def scope_checks(lab, web, admin, other, first, org, child, blocked):
    """三名账户分别覆盖同权限隔离、后授权角色和动态撤权。保持其登录令牌不变。"""
    def query(sql):
        return lab.query(sql, FRESH)

    system = str(lab.s['first_id'])
    codes = {code: item['id'] for code, item in admin.catalog().items()}
    role = admin.role('warehouse-team', [codes[code] for code in WAREHOUSE_ACTIONS])
    a, alice, _ = account(admin, web, 'alice')
    b, bob, _ = account(admin, web, 'bob')
    second = admin.call('POST', WAREHOUSES, warehouse('StoreB', org))['id']
    for uid in (a, b):
        admin.grant(f'{USERS}/{uid}/roles/{role}', 'CHECK')
        empty = admin.call('GET', scope(uid))
        check(empty['version'] == 0 and empty['mode'] == 'NONE' and not empty['warehouseIds'], '无记录默认为 NONE')
    visible(alice, [])
    alice.call('GET', WAREHOUSES + '/' + first, expect=403)
    alice.call('GET', WAREHOUSES + PAGE + '&subjectId=' + system, expect=400)
    admin.call('GET', scope(system), expect=403)
    for mode, ids in [('NONE', [first]), ('ALL', [second]), ('SPECIFIED', []), ('SPECIFIED', [first, first]),
                      ('SPECIFIED', ['1'])]:
        admin.call('POST', scope(a) + '/impact', {'mode': mode, 'warehouseIds': ids, 'version': 0}, 400)
    request = proposal(admin, a, 'SPECIFIED', [first], risk=True)
    for uid in (a, b):
        alice.call('GET', scope(uid), expect=403)
        alice.call('PUT', scope(uid), request, 403)
    admin.call('PUT', scope(a), {**request, 'confirmed': False}, 409)
    admin.call('PUT', scope(a), {**request, 'warehouseIds': [second]}, 409)
    admin.call('PUT', scope(b), request, 409)
    admin.call('PUT', scope(system), request, 403)
    admin.call('PUT', scope(a), {**request, 'operatorId': a}, 400)
    check(not query(f'SELECT * FROM reference_warehouse_scope WHERE subject_id IN ({a},{b})'), '拒绝不得生成主表')
    grant(admin, a, 'SPECIFIED', [first], risk=True)
    grant(admin, b, 'SPECIFIED', [second], risk=True)
    assignment_fixture(query, system, a, org)
    isolated_views(alice, first, second, admin.call('GET', WAREHOUSES + '/' + second), blocked, org)
    isolated_views(bob, second, first, admin.call('GET', WAREHOUSES + '/' + first), blocked, org)
    child_row = next(row for row in admin.call('GET', UNITS) if row['id'] == child)
    admin.call('PUT', f'{UNITS}/{child}/move', {'version': child_row['version'], 'parentId': org})
    visible(alice, [first])
    visible(bob, [second])
    print('相同角色、不同范围，越权详情/写入/选择 403，列表与尾页总数一致，任职及移动不扩权')

    c, third = grant_order(admin, web, role, a, alice, first, second, org)
    pending = proposal(admin, a, 'ALL', risk=True)
    grant(admin, a, 'SPECIFIED', [second])
    grant(admin, a, 'NONE')
    admin.call('PUT', scope(a), pending, 409)
    check(query(f'SELECT COUNT(*) FROM reference_warehouse_scope_item WHERE subject_id IN ({a},{c})') == '0',
          'NONE 和 ALL 不应残留明细')
    visible(alice, [])
    grant(admin, a, 'SPECIFIED', [second], risk=True)
    visible(alice, [second])
    read_only(admin, web, codes, first, org)
    dynamic_actions(admin, web, role, codes, a, alice, bob, first, second)
    concurrent_scopes(admin, web, other, b, bob, first, second)
    large_scopes(lab, admin, a, alice, [first, second, third], org)
    admin_scope(query, admin, a, system)
    check(query(f"""SELECT COUNT(*) FROM reference_warehouse WHERE code='StoreA' AND create_by={system}
              AND update_by={a} AND update_time>=create_time;
          SELECT COUNT(*) FROM reference_warehouse WHERE code='StoreC' AND create_by={c} AND update_by={c};
          SELECT COUNT(*) FROM reference_warehouse_scope WHERE subject_id={a} AND create_by={system}
              AND update_by={system} AND update_time>=create_time;
          SELECT COUNT(*) FROM reference_product WHERE code='ITEM-01' AND create_by={system} AND update_by={system}
              AND update_time>=create_time""") == '1\n1\n1\n1', '资料、授权审计字段须来自实际操作者')


def grant_order(admin, web, role, a, alice, first, second, org):
    """无敏感动作时普通指定授权。预览期间扩大范围，敏感赋角必须重新确认。"""
    c, charlie, password = account(admin, web, 'charlie')
    role_path = f'{USERS}/{c}/roles/{role}'
    initial = admin.confirm(role_path, 'CHECK')
    grant(admin, c, 'SPECIFIED', [first])
    charlie.call('GET', WAREHOUSES + PAGE, expect=403)
    charlie.call('GET', WAREHOUSES + '/' + first, expect=403)
    admin.call('PUT', role_path, initial, 409)
    pending = proposal(admin, c, 'SPECIFIED', [first, second], risk=False)
    admin.call('PUT', role_path, expect=409)
    admin.grant(role_path, 'CHECK')
    admin.call('PUT', scope(c), pending, 409)
    visible(charlie, [first])
    all_request = proposal(admin, c, 'ALL', risk=True)
    admin.call('PUT', scope(c), {**all_request, 'confirmed': False}, 409)
    grant(admin, c, 'ALL', risk=True)
    grant(admin, a, 'SPECIFIED', [first, second], risk=True)
    alice.call('POST', WAREHOUSES, warehouse('StoreC', org), 403)
    third = charlie.call('POST', WAREHOUSES, warehouse('StoreC', org))['id']
    visible(alice, [first, second])
    visible(charlie, [first, second, third])
    alice.call('GET', WAREHOUSES + '/' + third, expect=403)
    charlie.call('PUT', scope(a), all_request, 403)
    admin.call('PUT', f'{USERS}/{c}/status', {'status': 'DISABLED'}, 204)
    charlie.call('GET', WAREHOUSES + PAGE, expect=401)
    admin.call('PUT', f'{USERS}/{c}/status', {'status': 'NORMAL'}, 204)
    charlie.call('GET', WAREHOUSES + PAGE, expect=401)
    visible(Browser(web, 'charlie', password), [first, second, third])
    print('先范围后赋角、先赋角后范围，预览事实变化 409，全选指定与未来 ALL 区分，停用旧身份 401')
    return c, third


def read_only(admin, web, codes, first, org):
    """只读账户即使获得全仓，也不能写入或读取仅供编辑的组织选项。"""
    uid, reader, _ = account(admin, web, 'observer')
    role = admin.role('observer', [codes[key] for key in ('warehouse:read', 'product:read', 'organization:read')])
    admin.grant(f'{USERS}/{uid}/roles/{role}', 'NONE')
    body = proposal(admin, uid, 'ALL', risk=True)
    admin.call('PUT', scope(uid), {**body, 'confirmed': False}, 409)
    grant(admin, uid, 'ALL', risk=True)
    check(not reader.call('GET', CONTEXT)['canCreateWarehouse'], '全仓不能替代新增动作')
    row = reader.call('GET', WAREHOUSES + '/' + first)
    reader.call('PUT', WAREHOUSES + '/' + first, details(row, '只读'), 403)
    reader.call('POST', WAREHOUSES, warehouse('ReadOnly', org), 403)
    reader.call('GET', OPTIONS + '?warehouseId=' + first, expect=403)
    check(reader.call('GET', UNITS), '按角色读取组织目录')
    unit(reader, 'ReadOnly', expect=403)
    product = reader.call('GET', PRODUCTS + PAGE)['items'][0]
    reader.call('PUT', f"{PRODUCTS}/{product['id']}/status", {'version': product['version'], 'enabled': False}, 403)
    print('无敏感操作的账户改为 ALL 仍须确认；商品、组织及仓库查询成功，写入与编辑选项 403')


def dynamic_actions(admin, web, role, codes, a, alice, bob, first, second):
    """撤销动作与恢复不会更改直接仓库授权。停用配置仍保护目标，不能借运维入口取得控制权。"""
    permission = f"{ROLES}/{role}/permissions/{codes['warehouse:read']}"
    admin.call('DELETE', permission)
    alice.call('GET', WAREHOUSES + PAGE, expect=403)
    admin.grant(permission, 'NONE')
    visible(alice, [second])

    it, support, _ = account(admin, web, 'support')
    it_role = admin.role('support-team', [codes[key] for key in ('user:read', 'user:reset-password', 'user:disable')])
    admin.grant(f'{USERS}/{it}/roles/{it_role}', 'CHECK')
    for core in ('warehouse:scope:manage', 'organization:manage'):
        admin.call('PUT', f'{ROLES}/{role}/permissions/{codes[core]}', expect=403)
        admin.call('PUT', f'{CAT}/{codes[core]}/policy', {'expected': False, 'delegable': True}, 403)
    role_state = f'{ROLES}/{role}/status'
    change = proposal(admin, a, 'SPECIFIED', [first, second], risk=True)
    admin.call('PUT', role_state, {'enabled': False})
    admin.call('PUT', scope(a), change, 409)
    grant(admin, a, 'SPECIFIED', [first, second], risk=True)
    support.call('POST', f'{USERS}/{a}/reset-password', {'newPassword': secrets.token_hex(18)}, 403)
    support.call('PUT', f'{USERS}/{a}/status', {'status': 'DISABLED'}, 403)
    alice.call('GET', WAREHOUSES + PAGE, expect=403)
    admin.grant(role_state, 'CHECK')
    visible(alice, [first, second])
    path = WAREHOUSES + '/' + second
    saved = alice.call('GET', path)
    status = f"{CAT}/{codes['warehouse:update']}/status"
    edit = details(saved, '南区仓')
    pending = proposal(admin, a, 'ALL', risk=True)
    admin.call('PUT', status, {'enabled': False}, 204)
    alice.call('PUT', path, edit, 403)
    admin.call('PUT', scope(a), pending, 409)
    admin.grant(status, 'CHECK', 204)
    receipt = alice.call('PUT', path, edit)
    alice.call('PUT', path + '/status', {'enabled': False, 'version': receipt['version']})
    visible(alice, [second], '&enabled=false')
    check(not bob.call('GET', path)['enabled'], '停用仓库不撤销既有授权')
    bob.call('PUT', path + '/status', {'enabled': True, 'version': receipt['version'] + 1})
    print('同一令牌感知范围、动作、角色、目录撤销及恢复；停用配置持续保护，核心管理禁止委派')


def concurrent_scopes(admin, web, other, b, bob, first, second):
    """首次授权、查询与撤权、更新与撤权并发分别验证。两个请求都用各自的 Cookie 和已认证主体。"""
    path = WAREHOUSES + '/' + second
    uid, _, _ = account(admin, web, 'racing')
    left = proposal(admin, uid, 'SPECIFIED', [first], risk=False)
    right = proposal(other, uid, 'SPECIFIED', [second], risk=False)
    x, y = pair(lambda: admin.call('PUT', scope(uid), left, None),
                lambda: other.call('PUT', scope(uid), right, None))
    check(sorted([x, y]) == [200, 409] and admin.call('GET', scope(uid))['warehouseIds'] ==
          ([first] if x == 200 else [second]), '并发首次授权终态')
    read_change = proposal(admin, b, 'NONE', risk=False)
    removed, page = pair(lambda: admin.call('PUT', scope(b), read_change),
                         lambda: bob.call('GET', WAREHOUSES + PAGE))
    check(removed is True and (page['totalItems'], [item['id'] for item in page['items']]) in
          ((0, []), (1, [second])), '并发撤权期间列表和条数必须来自相同的可见范围')
    visible(bob, [])
    grant(admin, b, 'SPECIFIED', [second], risk=True)
    change = proposal(admin, b, 'NONE', risk=False)
    row = bob.call('GET', path)
    m, n = pair(lambda: admin.call('PUT', scope(b), change, None),
                lambda: bob.call('PUT', path, details(row, '竞争写入'), None))
    check(m == 200 and n in (200, 403) and admin.call('GET', path)['version'] == row['version'] + int(n == 200),
          '撤销与更新终态')
    visible(bob, [])
    bob.call('GET', path, expect=403)
    print('同版本首次并发授权', x, y, '并发查询可见', page['totalItems'], '撤销/写入', m, n, '撤权后同令牌详情 403')


def large_scopes(lab, admin, a, alice, ids, org):
    """19 位 ID 和 100 个指定仓库同时出现，验证前后完整范围与上限拒绝。"""
    ids.extend(admin.call('POST', WAREHOUSES, warehouse('Bulk' + str(i), org))['id'] for i in range(98))
    check(all(len(wid) == 19 for wid in ids), '须验证大整数 ID 原样往返')
    admin.call('POST', scope(a) + '/impact', {'version': admin.call('GET', scope(a))['version'],
               'mode': 'SPECIFIED', 'warehouseIds': ids}, 400)
    grant(admin, a, 'SPECIFIED', ids[:-1], risk=True)
    audit_check(lab, admin, a, ids[:-1], ids[1:])
    page = alice.call('GET', WAREHOUSES + '?pageNumber=2&pageSize=50')
    check(page['totalItems'] == 100 and [item['id'] for item in page['items']] == ids[50:0:-1],
          '100 个指定仓库总数应排除第 101 个')
    alice.call('GET', WAREHOUSES + '/' + ids[0], expect=403)
    print('19 位标识、第二页 50 条真实记录和 100 条总数一致，101 个指定仓库拒绝 400')


def admin_scope(query, admin, uid, system):
    """独占库撤去系统身份的显式范围，不能凭角色隐式访问或为他人委派。"""
    pending = proposal(admin, uid, 'ALL', risk=True)
    query(f"UPDATE reference_warehouse_scope SET mode='NONE' WHERE subject_id={system}")
    try:
        visible(admin, [])
        context = admin.call('GET', CONTEXT)
        check('warehouse:scope:manage' not in context['permissions'] and context['canCreateWarehouse'] is False,
              '无全仓范围时不得显示授权或新增入口')
        admin.call('POST', WAREHOUSES, warehouse('OutOfScope', admin.call('GET', UNITS)[0]['id']), 403)
        admin.call('PUT', scope(uid), pending, 403)
    finally:
        query(f"UPDATE reference_warehouse_scope SET mode='ALL' WHERE subject_id={system}")
    check(query('SELECT COUNT(*) FROM reference_warehouse') == '101', '越权不可新增仓库')
    restored = admin.call('GET', CONTEXT)
    check('warehouse:scope:manage' in restored['permissions'] and restored['canCreateWarehouse'] is True,
          '同令牌恢复全仓资格时管理入口应恢复可用')
    print('系统管理角色无显式 ALL 时列表为空、入口收起、新建与委派均 403，同令牌恢复')


def browser(lab, args):
    """在真实仓库分页与无范围账户上测试前端。只向浏览器传一次性输入的私有目录。"""
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(18)
    with preview_server(lab, args.jar, args.dist, args.evidence) as (web, admin):
        subject, password = 'qa.warehouse', secrets.token_hex(18)
        uid = admin.create(subject, password)
        catalog = admin.catalog()
        rid = admin.role('store-team', [catalog[key]['id'] for key in WAREHOUSE_ACTIONS])
        admin.grant(f'{USERS}/{uid}/roles/{rid}', 'CHECK')
        org = unit(admin, 'HQ')['id']
        for i in range(1, 26):
            admin.call('POST', WAREHOUSES, warehouse(f'W{i:02d}', org))
        write_private(lab.work / 't05-browser.json', json.dumps({'username': subject, 'password': password}))
        subprocess.run(['node', 'tests/t05-browser.mjs'], cwd=APP / 'web', check=True, timeout=240,
                       env={**os.environ, 'T05_ORIGIN': web.origin, 'T05_WORK': str(lab.work),
                            'T05_EVIDENCE': str(args.evidence), 'T05_ACCOUNT': subject})


def verify(lab, args):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.provision(args.delivery)
    comments(lab)
    if args.scenario == 'matrix':
        from t04_mysql_matrix import verify as verify_sql
        verify_sql(lab, args.jar)
        return
    deploy(lab, args)
    if args.it_repo:
        integration(lab, args)
    if args.scenario == 'r03':
        compatibility(lab, args.jar)
        business(lab, args.jar)
        batch = batch_grants(lab, args.jar)
        if args.dist:
            r03_browser(lab, args.jar, args.dist, args.evidence, batch)
        return
    # 在独占新库内使用超过 JS 安全整数的起点，验证 API、前端和审计都能无损处理。
    lab.query('ALTER TABLE reference_warehouse AUTO_INCREMENT=9000000000000000000', FRESH)
    if args.scenario == 'browser':
        browser(lab, args)
        return
    with start(lab, args.jar, FRESH) as (web, admin):
        other = Browser(web, LOGIN, lab.s['first'])
        product_checks(admin, other)
        dimensions = organization_checks(admin, other)
        scope_checks(lab, web, admin, other, *dimensions)
    with start(lab, args.jar, FRESH) as (_, admin):
        check(admin.call('GET', WAREHOUSES + PAGE)['totalItems'] == 101, '重启后仓库或范围不符')
        print('新进程重新认证，同一低权限运行身份重新读取已提交的仓库与范围')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scenario', choices=('business', 'browser', 'matrix', 'r03'))
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--it-repo', type=Path, help='隔离 Maven 仓库，可选执行两个显式 IT。server 必须为同批隔离工程')
    parser.add_argument('--dist', type=Path, help='本轮生产前端构建目录，browser 必填，r03 可选')
    parser.add_argument('--batch', help='浏览器证据新批次名，不能覆盖已有批次')
    args = parser.parse_args()
    if not args.jar.is_file() or not args.tool.is_file() or not (args.delivery / 'manifest.txt').is_file():
        parser.error('需要实际应用 JAR、开户工具 JAR 及带 manifest.txt 的正式 SQL 导出目录')
    args.jar, args.tool = args.jar.resolve(strict=True), args.tool.resolve(strict=True)
    if args.it_repo:
        if args.scenario == 'matrix':
            parser.error('matrix 使用故障夹具，不接受 --it-repo')
        if not args.it_repo.is_dir() or not (args.jar.parents[1] / 'pom.xml').is_file():
            parser.error('显式 IT 需要实际隔离仓库和配套 server/pom.xml')
        args.it_repo = args.it_repo.resolve(strict=True)
    if args.scenario == 'browser' or args.scenario == 'r03' and (args.dist or args.batch):
        if not args.dist or not args.batch or args.batch.startswith('.') or Path(args.batch).name != args.batch:
            parser.error('浏览器验收需要 --dist 以及单段名称 --batch')
        args.evidence = APP / '.local/evidence/t05' / args.batch
        if (args.evidence.resolve() != args.evidence or args.evidence.exists()
                or not (args.dist / 'index.html').is_file()):
            parser.error('批次已存在或前端构建不完整')
    elif args.batch or args.dist:
        parser.error('仅 browser 和 r03 支持 --dist 和 --batch')
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='t05-mysql-') as work:
        instance = Lab(work)
        try:
            verify(instance, args)
        finally:
            if instance.s.get('container'):
                instance.assert_lab()
                success(run(['docker', 'stop', instance.s['container']]), '回收本轮独占 MySQL')
                print('已回收本批 MySQL')


if __name__ == '__main__':
    main()
