"""WP05 新装、授权及既有业务回归。只使用本轮独占的 tmpfs MySQL 和一次性凭据，结束时按标签回收。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import takewhile
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from threading import Barrier
import time
from xml.etree import ElementTree

from bootstrap_tool import options, payload, probe
from t04_mysql import APP, DB, LOGIN, Lab, check, run, success, write_private
from t04_r02 import (Browser, CAT, CONTEXT, FRESH, PAGE, ROLES, USERS, batch_grants, business,
                     browser as r03_browser, compatibility, preview_server, start)
from t04_r03_sql import READS, audit_schema, initialize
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
    for schema in lab.schemas:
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
    print(lab.schemas, '已用 Java 工具开户、初始化，开户及授权身份锁定')


def integration(lab, args, *, operator=None, target=None):
    """可选的 WP05 测试仅接收隔离库内的短期会话。不给 Maven 开户身份和密钥原文。"""
    server_dir = args.jar.parents[1]
    tests = ['MySqlConnectionIT', 'CredentialFailureIT']
    env = {**os.environ, **lab.env(DB, 'runtime')}
    if operator is not None:
        check(args.scenario == 'wp05' and operator.token and target.isdecimal(), '需要测试库登录及普通目标')
        tests.append('UserAuthorizationIT')
        env.update(WP05_IT_BEARER=operator.token, WP05_IT_TARGET=target)
    command = ['mvn', '-o', '-B', '-Dmaven.repo.local=' + str(args.it_repo), '-Dtest=' + ','.join(tests), 'test']
    started = time.time_ns()
    result = run(command, env=env, cwd=server_dir, timeout=180)
    if operator is not None:
        check(operator.token not in result.stdout + result.stderr, '实库 IT 输出包含测试会话')
    success(result, '实库 IT')
    reports = server_dir / 'target/surefire-reports'
    for test in tests:
        report, = reports.glob('TEST-*.' + test + '.xml')
        check(report.stat().st_mtime_ns >= started, test + ' 不能沿用旧实库报告')
        if operator is not None:
            check(operator.token not in report.read_text(), '实库 IT 报告包含测试会话')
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


def check_organization_options(admin, choices):
    """独占夹具由管理员独立取树作对照。不得让仓库经办人通过组织目录补全父链。"""
    tree = admin.call('GET', UNITS)
    expected = []
    effective = set()
    for node in tree:
        if node['enabled'] and (node['parentId'] is None or node['parentId'] in effective):
            effective.add(node['id'])
            expected.append({key: node[key] for key in ('id', 'code', 'name', 'parentId')})
    check(choices == expected, '仓库候选的四字段、有效集合、父链或原顺序不符')
    seen = set()
    for choice in choices:
        key, parent = choice['id'], choice['parentId']
        check(isinstance(key, str) and re.fullmatch('[1-9][0-9]{0,18}', key)
              and int(key) <= 2**63 - 1 and key not in seen, '候选 ID 必须为唯一正 Long 十进制字符串')
        check(parent is None or parent in seen, '父节点必须已出现在同批响应内，根节点必须显式为 null')
        seen.add(key)


def organization_checks(admin, other):
    root = unit(admin, 'North')
    target = unit(admin, 'South')
    child = unit(admin, 'Branch', root['id'])
    blocked = unit(admin, 'Blocked')
    child_path = UNITS + '/' + child['id']
    inactive = admin.call('PUT', UNITS + '/' + blocked['id'] + '/status',
                          {'version': blocked['version'], 'enabled': False})
    check_organization_options(admin, admin.call('GET', OPTIONS))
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
    choices = admin.call('GET', OPTIONS + '?warehouseId=' + row['id'])
    check_organization_options(admin, choices)
    check(child['id'] not in {org['id'] for org in choices}, '失效的原归属保留名称但不能重新入选')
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


def warehouse_message(admin, endpoint, expected=None):
    """有事实依据时告知业务影响，但不向经办页面输出逐个成员或仓库 ID。"""
    summary = admin.call('GET', endpoint)['warehouseImpact']
    check(isinstance(summary, str) and any(word in summary for word in ('仓库', '集中建档', '维护'))
          and '9000000000000' not in summary,
          '仓库相关授权影响缺失或披露无关明细 ' + endpoint)
    if expected is not None:
        check(expected in summary, '授权影响与实际业务结果不符 ' + endpoint)
    print('W15', endpoint, summary)
    return summary


def governance_fixture(lab, admin):
    """仅在本次隔离实例内建立受保护经办人。上线仍只有 V002 首管理员，客户没有这个创建入口。"""
    lab.assert_lab()
    name, password = 'qa.governance', secrets.token_hex(18)
    uid = admin.create(name, password)
    first = lab.s['first_id']
    # 账户由正式业务服务创建。专属夹具仅补受保护关系和独立范围，两者都不允许普通管理写入。
    check(uid.isdecimal() and int(uid) != first, '治理夹具账户需独立于首账户')
    result = lab.query(f"""
        START TRANSACTION;
        INSERT INTO permission_subject_role
            (scope_id,subject_id,role_id,membership_id,tenant_version,create_time,create_by,update_time,update_by)
            SELECT 0,{uid},id,NULL,NULL,NOW(6),{first},NOW(6),{first}
            FROM permission_role WHERE scope_id=0 AND code='system-admin' AND enabled=1;
        SELECT ROW_COUNT();
        INSERT INTO reference_warehouse_scope
            (subject_id,read_mode,write_mode,version,create_time,create_by,update_time,update_by)
            VALUES ({uid},'ALL','NONE',1,NOW(6),{first},NOW(6),{first});
        COMMIT;
        SELECT read_mode,write_mode,version FROM reference_warehouse_scope WHERE subject_id={first};
        SELECT read_mode,write_mode,version FROM reference_warehouse_scope WHERE subject_id={uid};
        """, FRESH)
    check(result == '1\nALL\tALL\t1\nALL\tNONE\t1', '经办人夹具或正式首户初始范围不符')
    print('专项经办人夹具：真实开户，补入系统角色及 ALL/NONE，首户仍为 ALL/ALL v1，非生产开户能力')
    return uid, {'username': name, 'password': password}


def selection(mode, ids=()):
    return {'mode': mode, 'warehouseIds': list(ids)}


def proposal(admin, uid, mode, ids=(), *, risk, changed=True, write_mode=None, write_ids=(), creation=None):
    """原 T05 同范围用例改为显式提交两份相同集合。独立调整维护范围时调用处明确指定。"""
    path = scope(uid)
    read = selection(mode, ids)
    write = selection(write_mode, write_ids) if write_mode else read
    data = {'read': read, 'write': write, 'version': admin.call('GET', path)['version']}
    impact = admin.call('POST', path + '/impact', data)
    check(impact['changed'] is changed and impact['requiresCheck'] is risk, '后端风险分级与实际范围变化不符')
    if creation is not None:
        check((impact['creationBefore'], impact['creationAfter']) == creation, '集中建档授权变化预览不符')
    return {**data, 'fingerprint': impact['fingerprint'], 'confirmed': risk}


def grant(admin, uid, mode, ids=(), *, risk=False, write_mode=None, write_ids=(), creation=None):
    data = proposal(admin, uid, mode, ids, risk=risk, write_mode=write_mode, write_ids=write_ids, creation=creation)
    check(admin.call('PUT', scope(uid), data) is True, '范围变更未生效')
    saved = admin.call('GET', scope(uid))
    for key in ('read', 'write'):
        chosen = data[key]
        check(saved[key] == selection(chosen['mode'], sorted(chosen['warehouseIds'], key=int)),
              '范围回读模式或明细不符 ' + key)
    union = set(data['read']['warehouseIds']) | set(data['write']['warehouseIds'])
    check([row['id'] for row in saved['warehouses']] == sorted(union, key=int)
          and saved['version'] == str(int(data['version']) + 1), '回显清单或范围版本不符')
    return data


def invalid_proposals(admin, uid, first, second):
    """不允许把非法范围或升级前的单范围请求解释为有效授权。"""
    path = scope(uid)
    invalid = [('NONE', [first]), ('ALL', [second]), ('SPECIFIED', []), ('SPECIFIED', [first, first]),
               ('SPECIFIED', ['1']), ('SPECIFIED', ['01']), ('SPECIFIED', [int(first)]), ('INVALID', []), (2, [])]
    none, all_stores = selection('NONE'), selection('ALL')
    one, two = selection('SPECIFIED', [first]), selection('SPECIFIED', [second])
    for mode, ids in invalid:
        bad = selection(mode, ids)
        for read, write in ((bad, none), (all_stores, bad)):
            admin.call('POST', path + '/impact', {'version': '0', 'read': read, 'write': write}, 400)
    for read, write in ((none, one), (none, all_stores), (one, two),
                        (selection('SPECIFIED', [first, second]), all_stores), (all_stores, None), (None, none)):
        admin.call('POST', path + '/impact', {'version': '0', 'read': read, 'write': write}, 400)
    for version in (0, '00', '-1', '9223372036854775808', None):
        admin.call('POST', path + '/impact', {'version': version, 'read': one, 'write': none}, 400)
    legacy = {**all_stores, 'version': 0}
    admin.call('POST', path + '/impact', legacy, 400)
    admin.call('PUT', path, {**legacy, 'confirmed': True, 'fingerprint': 'a' * 64}, 400)
    print('W02/W03/W15：缺记录双 NONE v0；非法组合、缺失、重复、非法标识、未知模式、旧客户端均拒绝')


def visible(client, expected, extra=''):
    result = client.call('GET', WAREHOUSES + PAGE + extra)
    check(result['totalItems'] == len(expected) and {item['id'] for item in result['items']} == set(expected),
          '仓库列表、总数或实际可见集合不一致')


def view_only(client, wid):
    """同一人读得见但不能编辑或启停。用真实当前版本分别核对修改、状态和编辑用组织选项。"""
    path = WAREHOUSES + '/' + wid
    row = client.call('GET', path)
    check(row['canEdit'] is False and row['canToggle'] is False, '只读仓库返回维护资格')
    client.call('PUT', path, details(row, '未获准修改'), 403)
    client.call('PUT', path + '/status', {'enabled': not row['enabled'], 'version': row['version']}, 403)
    client.call('GET', OPTIONS + '?warehouseId=' + wid, expect=403)
    check(client.call('GET', path) == row, '只读仓库不应发生任何变化')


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
            SELECT warehouse_id,can_write FROM reference_warehouse_scope_item WHERE subject_id={uid} ORDER BY warehouse_id;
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
    version = int(saved['version'])
    compact = json.dumps(facts, ensure_ascii=False, separators=(',', ':')).encode()
    check(facts['format'] == '2' and len(facts) <= 32 and len(compact) <= 8192
          and all(isinstance(v, str) and len(v) <= 512 for v in facts.values()), '完整审计容量或格式不符')
    check(facts['confirmation'] == 'CHECK'
          and facts['fingerprint'] == saved['fingerprint'] and 'warehouse:update' in facts['sensitive'].split(',')
          and facts['beforeVersion'] == str(version) and facts['afterVersion'] == str(version + 1),
          '成功审计范围、版本或确认类型不符')
    for side, rows in (('before', before), ('after', after)):
        check(facts[side + 'ReadMode'] == facts[side + 'WriteMode'] == 'SPECIFIED', '双指定模式记录不完整')
        actual = [value for i in range(1, 6) for value in facts[f'{side}Items{i}'].split(',')]
        check(actual == ['W' + wid for wid in sorted(rows, key=int)], '双指定 100 个可维护仓库明细不完整')
    same = proposal(admin, uid, 'SPECIFIED', reversed(after), risk=False, changed=False)
    check(admin.call('PUT', scope(uid), same) is False and int(query('SELECT COUNT(*) FROM audit_event')) == count + 1
          and admin.call('GET', scope(uid))['version'] == str(version + 1), '重复保存不应改变版本或产生额外变更')
    print('审计实际 INSERT 拒绝 503，主表、明细、事件共同回滚。成功事件操作者', lab.s['first_id'],
          '目标', uid, '版本', version, '→', version + 1, '完整明细', len(before), '→', len(after),
          '字段数', len(facts), '最长值', max(map(len, facts.values())), '紧凑 JSON 字节', len(compact),
          '数据库 JSON 文本字节', len(details_text.encode()), '重复保存无新流水')


def isolated_views(admin, client, allowed, hidden, hidden_detail, blocked_org, org):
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
    check(choices and all(set(c) == {'id', 'name', 'code', 'parentId'} and c['id'] != blocked_org for c in choices),
          '仓库编辑只返回有效组织的必要字段')
    check_organization_options(admin, choices)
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
        check(empty['version'] == '0' and empty['read'] == empty['write'] == selection('NONE')
              and not empty['warehouses'], '无记录默认为双 NONE')
    visible(alice, [])
    alice.call('GET', WAREHOUSES + '/' + first, expect=403)
    alice.call('GET', WAREHOUSES + PAGE + '&subjectId=' + system, expect=400)
    admin.call('GET', scope(system), expect=403)
    invalid_proposals(admin, a, first, second)
    request = proposal(admin, a, 'SPECIFIED', [first], risk=True)
    for uid in (a, b):
        alice.call('GET', scope(uid), expect=403)
        alice.call('PUT', scope(uid), request, 403)
    admin.call('PUT', scope(a), {**request, 'confirmed': False}, 409)
    admin.call('PUT', scope(a), {**request, 'read': selection('SPECIFIED', [second]),
              'write': selection('SPECIFIED', [second])}, 409)
    admin.call('PUT', scope(a), {**request, 'write': selection('NONE')}, 409)
    admin.call('PUT', scope(b), request, 409)
    admin.call('PUT', scope(system), request, 403)
    admin.call('PUT', scope(a), {**request, 'operatorId': a}, 400)
    check(not query(f'SELECT * FROM reference_warehouse_scope WHERE subject_id IN ({a},{b})'), '拒绝不得生成主表')
    grant(admin, a, 'SPECIFIED', [first], risk=True)
    grant(admin, b, 'SPECIFIED', [second], risk=True)
    assignment_fixture(query, system, a, org)
    isolated_views(admin, alice, first, second, admin.call('GET', WAREHOUSES + '/' + second), blocked, org)
    isolated_views(admin, bob, second, first, admin.call('GET', WAREHOUSES + '/' + first), blocked, org)
    child_row = next(row for row in admin.call('GET', UNITS) if row['id'] == child)
    admin.call('PUT', f'{UNITS}/{child}/move', {'version': child_row['version'], 'parentId': org})
    choices = alice.call('GET', OPTIONS + '?warehouseId=' + first)
    check_organization_options(admin, choices)
    check(any(item['id'] == child and item['parentId'] == org for item in choices), '移动后候选父链未更新')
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
    dynamic_actions(lab, admin, web, role, codes, a, alice, bob, first, second)
    concurrent_scopes(admin, web, other, b, bob, first, second)
    creation_actions(admin, web, codes, first, org)
    transfer(admin, web, codes, role, first, second)
    disabled_target(admin, web, first, second, third)
    governance(lab, web, admin, codes, system, first)
    large_scopes(lab, admin, a, alice, [first, second, third], org)
    admin_scope(query, admin, a, system, role)
    check(query(f"""SELECT COUNT(*) FROM reference_warehouse WHERE code='StoreA' AND create_by={system}
              AND update_by={a} AND update_time>=create_time;
          SELECT COUNT(*) FROM reference_warehouse WHERE code='StoreC' AND create_by={c} AND update_by={c};
          SELECT COUNT(*) FROM reference_warehouse_scope WHERE subject_id={a} AND create_by={system}
              AND update_by={system} AND update_time>=create_time;
          SELECT COUNT(*) FROM reference_product WHERE code='ITEM-01' AND create_by={system} AND update_by={system}
              AND update_time>=create_time""") == '1\n1\n1\n1', '资料、授权审计字段须来自实际操作者')


def pending_role(admin, path):
    """用现行办理协议保存范围变化前的核对结果和登记，后续只提交一次。"""
    from wp05_reliability_client import preview, register
    review = preview(admin, path)
    check(review['kind'] == 'CHECK', '仓库敏感赋角须明确确认')
    return review, register(admin, review)


def reject_stale_role(admin, path, pending):
    """核实陈旧确认未执行，且原登记已终结。"""
    from wp05_reliability_client import check_receipt, execution, lookup, request
    review, envelope = pending
    check(request(admin, *execution(path, review, envelope), expect=409) == 'REFERENCE_POLICY_CONFLICT',
          '仓库范围已变，旧赋角确认应冲突')
    check_receipt(review, lookup(admin, envelope['receipt']), 'CLOSED', 'NOT_EXECUTED',
                  envelope['receipt']['operationId'])


def grant_order(admin, web, role, a, alice, first, second, org):
    """无敏感动作时普通指定授权。预览期间扩大范围，敏感赋角必须重新确认。"""
    c, charlie, password = account(admin, web, 'charlie')
    role_path = f'{USERS}/{c}/roles/{role}'
    initial = pending_role(admin, role_path)
    grant(admin, c, 'SPECIFIED', [first])
    charlie.call('GET', WAREHOUSES + PAGE, expect=403)
    charlie.call('GET', WAREHOUSES + '/' + first, expect=403)
    reject_stale_role(admin, role_path, initial)
    pending = proposal(admin, c, 'SPECIFIED', [first, second], risk=False)
    current = admin.confirm(role_path, 'CHECK')
    admin.call('PUT', role_path, expect=409)
    check(admin.call('PUT', role_path, current), '缺少确认被拒后仍可按同一次登记正确办理')
    admin.call('PUT', scope(c), pending, 409)
    visible(charlie, [first])
    check(charlie.call('GET', CONTEXT)['canCreateWarehouse'] is False, '指定查看时不具备建档资格')
    charlie.call('POST', WAREHOUSES, warehouse('StoreC', org), 403)
    all_request = proposal(admin, c, 'ALL', risk=True, write_mode='NONE', creation=(False, True))
    admin.call('PUT', scope(c), {**all_request, 'confirmed': False}, 409)
    grant(admin, c, 'ALL', risk=True, write_mode='NONE', creation=(False, True))
    before = admin.call('GET', scope(c))
    check(charlie.call('GET', CONTEXT)['canCreateWarehouse'] is True and
          org in {item['id'] for item in charlie.call('GET', OPTIONS)}, '全仓查看、无维护时应能选择有效组织建档')
    grant(admin, a, 'SPECIFIED', [first, second], risk=True)
    alice.call('POST', WAREHOUSES, warehouse('StoreC', org), 403)
    third = charlie.call('POST', WAREHOUSES, warehouse('StoreC', org))['id']
    visible(alice, [first, second])
    visible(charlie, [first, second, third])
    view_only(charlie, third)
    check(admin.call('GET', scope(c)) == before, '新增仓库不应改变个人范围、版本或明细')
    grant(admin, c, 'SPECIFIED', [first, second, third], write_mode='NONE', creation=(True, False))
    charlie.call('POST', WAREHOUSES, warehouse('AllSelected', org), 403)
    charlie.call('GET', OPTIONS, expect=403)
    grant(admin, c, 'ALL', write_mode='NONE', risk=True, creation=(False, True))
    alice.call('GET', WAREHOUSES + '/' + third, expect=403)
    mixed_scope(admin, a, alice, first, second, third)
    charlie.call('PUT', scope(a), all_request, 403)
    admin.call('PUT', f'{USERS}/{c}/status', {'status': 'DISABLED'}, 204)
    charlie.call('GET', WAREHOUSES + PAGE, expect=401)
    restored = warehouse_message(admin, f'{USERS}/{c}/restore-impact', '具备新增仓库资格')
    check('可查看全部仓库（含未来新增）' in restored and '选择有效组织' in restored and '个账户' not in restored,
          '复岗后的全仓读取和新增资格预览不符')
    admin.call('PUT', f'{USERS}/{c}/status', {'status': 'NORMAL'}, 204)
    charlie.call('GET', WAREHOUSES + PAGE, expect=401)
    visible(Browser(web, 'charlie', password), [first, second, third])
    print('W08/W09/W11/W15：先范围后赋角与反向次序，旧预览 409，ALL/NONE 建档并核对，范围不变，指定全选不能建档，停用旧身份 401')
    return c, third


def mixed_scope(admin, uid, employee, first, second, third):
    """先收至局部维护，再单独放大查看，验证实际业务资格而非仅核对授权报文。"""
    grant(admin, uid, 'SPECIFIED', [first, second], write_mode='SPECIFIED', write_ids=[first], creation=(False, False))
    grant(admin, uid, 'ALL', risk=True, write_mode='SPECIFIED', write_ids=[first], creation=(False, True))
    rows = employee.call('GET', WAREHOUSES + PAGE)
    check(rows['totalItems'] == 3 and {item['id']: (item['canEdit'], item['canToggle']) for item in rows['items']}
          == {first: (True, True), second: (False, False), third: (False, False)}, '列表逐仓资格与维护范围不符')
    view_only(employee, second)
    view_only(employee, third)
    path = WAREHOUSES + '/' + first
    row = employee.call('GET', path)
    check(row['canEdit'] and row['canToggle'] and employee.call('GET', OPTIONS + '?warehouseId=' + first),
          '获准仓库的详情或编辑选项不符')
    saved = employee.call('PUT', path, details(row, '一号中转仓'))
    changed = employee.call('PUT', path + '/status', {'enabled': False, 'version': saved['version']})
    visible(employee, [first], '&enabled=false')
    employee.call('PUT', path + '/status', {'enabled': True, 'version': changed['version']})
    grant(admin, uid, 'SPECIFIED', [first, second], risk=True, creation=(True, False))
    print('W01/W04/W06/W07/W12：全仓查看、仅首仓可编辑启停，其他行详情只读，修改/启停/编辑选项均 403')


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
    reader.call('GET', OPTIONS, expect=403)
    reader.call('GET', OPTIONS + '?warehouseId=' + first, expect=403)
    check(reader.call('GET', UNITS), '按角色读取组织目录')
    unit(reader, 'ReadOnly', expect=403)
    product = reader.call('GET', PRODUCTS + PAGE)['items'][0]
    reader.call('PUT', f"{PRODUCTS}/{product['id']}/status", {'version': product['version'], 'enabled': False}, 403)
    print('无敏感操作的账户改为 ALL 仍须确认；商品、组织及仓库查询成功，写入与编辑选项 403')


def dynamic_actions(lab, admin, web, role, codes, a, alice, bob, first, second):
    """撤销动作与恢复不会更改直接仓库授权。停用配置仍保护目标，不能借运维入口取得控制权。"""
    permission = f"{ROLES}/{role}/permissions/{codes['warehouse:read']}"
    admin.call('DELETE', permission)
    alice.call('GET', WAREHOUSES + PAGE, expect=403)
    admin.grant(permission, 'NONE')
    visible(alice, [second])

    it, support, _ = account(admin, web, 'support')
    it_role = admin.role('support-team', [codes[key] for key in ('user:read', 'user:reset-password', 'user:disable')])
    admin.grant(f'{USERS}/{it}/roles/{it_role}', 'CHECK')
    from wp05_reliability_client import G, PREFIX, request, review_path
    for core in ('warehouse:scope:manage', 'organization:manage'):
        # 首管理员有角色授权动作，但不能委派核心权限。核对目标时应拒绝，
        # 无登记的执行请求在访问业务写入前按办理号拒绝，另查实库未产生绑定。
        path = f'{ROLES}/{role}/permissions/{codes[core]}'
        request(admin, 'GET', review_path(path), expect=403)
        headers = {'X-Grant-Operation': secrets.token_hex(16), 'X-Grant-Proof': secrets.token_hex(32)}
        check(request(admin, 'PUT', G + path[len(PREFIX):], None, headers, expect=409)
              == 'REFERENCE_GRANT_UNAVAILABLE', '未登记的核心授权不应执行')
        check(lab.query(f"""SELECT COUNT(*) FROM permission_role_permission WHERE scope_id=0
              AND role_id={int(role)} AND permission_id={int(codes[core])}""", FRESH) == '0',
              '核心权限不得绑定普通角色')
        admin.call('PUT', f'{CAT}/{codes[core]}/policy', {'expected': False, 'delegable': True}, 403)
    role_state = f'{ROLES}/{role}/status'
    change = proposal(admin, a, 'SPECIFIED', [first, second], risk=True)
    warehouse_message(admin, f'{ROLES}/{role}/disable-impact', '1 个账户将失去新增仓库资格')
    admin.call('PUT', role_state, {'enabled': False})
    admin.call('PUT', scope(a), change, 409)
    grant(admin, a, 'SPECIFIED', [first, second], risk=True)
    support.call('POST', f'{USERS}/{a}/reset-password', {'newPassword': secrets.token_hex(18)}, 403)
    support.call('PUT', f'{USERS}/{a}/status', {'status': 'DISABLED'}, 403)
    alice.call('GET', WAREHOUSES + PAGE, expect=403)
    warehouse_message(admin, role_state + '/impact', '1 个账户将获得新增仓库资格')
    admin.grant(role_state, 'CHECK')
    visible(alice, [first, second])
    path = WAREHOUSES + '/' + second
    saved = alice.call('GET', path)
    status = f"{CAT}/{codes['warehouse:update']}/status"
    edit = details(saved, '南区仓')
    pending = proposal(admin, a, 'ALL', risk=True)
    check('新增仓库资格' not in warehouse_message(admin, f"{CAT}/{codes['warehouse:update']}/disable-impact", '修改仓库权限'),
          '编辑动作不应改变建档条件')
    admin.call('PUT', status, {'enabled': False}, 204)
    alice.call('PUT', path, edit, 403)
    admin.call('PUT', scope(a), pending, 409)
    warehouse_message(admin, status + '/impact', '全部仓库')
    admin.grant(status, 'CHECK', 204)
    receipt = alice.call('PUT', path, edit)
    alice.call('PUT', path + '/status', {'enabled': False, 'version': receipt['version']})
    visible(alice, [second], '&enabled=false')
    check(not bob.call('GET', path)['enabled'], '停用仓库不撤销既有授权')
    bob.call('PUT', path + '/status', {'enabled': True, 'version': receipt['version'] + 1})
    print('同一令牌感知范围、动作、角色、目录撤销及恢复；停用配置持续保护，核心管理禁止委派')


def creation_actions(admin, web, codes, first, org):
    """建档和范围独立变化。只有新增动作、没有查看动作时，不能取选项或实际建档。"""
    uid, creator, _ = account(admin, web, 'central')
    role = admin.role('create-only', [codes['warehouse:create']])
    admin.grant(f'{USERS}/{uid}/roles/{role}', 'CHECK')
    grant(admin, uid, 'ALL', write_mode='NONE', risk=True, creation=(False, False))
    check(creator.call('GET', CONTEXT)['canCreateWarehouse'] is False, '缺查看动作仍能建档')
    creator.call('GET', OPTIONS, expect=403)
    creator.call('POST', WAREHOUSES, warehouse('NoRead', org), 403)
    creator.call('GET', WAREHOUSES + PAGE, expect=403)
    bind = f"{ROLES}/{role}/permissions/{codes['warehouse:read']}"
    warehouse_message(admin, bind + '/impact', '1 个账户将获得新增仓库资格')
    admin.grant(bind, 'NONE')
    creator.call('GET', UNITS, expect=403)
    choices = creator.call('GET', OPTIONS)
    check(creator.call('GET', CONTEXT)['canCreateWarehouse'] is True and choices,
          '新增查看动作与已有全部查看范围应共同生效')
    check_organization_options(admin, choices)
    view_only(creator, first)
    print('WP03 A08：无组织目录权的建档与指定仓库编辑候选四字段、集合、顺序、同批父链及根 null 正确，越界及只读拒绝')
    create = f"{CAT}/{codes['warehouse:create']}"
    warehouse_message(admin, create + '/disable-impact', '3 个账户将失去新增仓库资格')
    admin.call('PUT', create + '/status', {'enabled': False}, 204)
    check(creator.call('GET', CONTEXT)['canCreateWarehouse'] is False, '停用创建动作后建档资格未收回')
    warehouse_message(admin, create + '/status/impact', '3 个账户将获得新增仓库资格')
    admin.grant(create + '/status', 'CHECK', 204)
    duplicate = admin.role('extra-reader', [codes['warehouse:read']])
    duplicate_path = f'{USERS}/{uid}/roles/{duplicate}'
    warehouse_message(admin, duplicate_path + '/impact', '仍具备新增仓库资格')
    admin.grant(duplicate_path, 'NONE')
    retained = warehouse_message(admin, duplicate_path + '/removal-impact', '仍具备新增仓库资格')
    check('其他角色仍提供仓库查询权限' in retained and '全部仓库（含未来新增）' in retained,
          '解除个人角色须保留其他有效来源和查询范围提示')
    admin.call('DELETE', duplicate_path)
    check(creator.call('GET', CONTEXT)['canCreateWarehouse'] is True, '其他角色仍提供查看动作，建档资格应保持')
    warehouse_message(admin, bind + '/removal-impact', '1 个账户将失去新增仓库资格')
    creator.call('GET', bind + '/removal-impact', expect=403)
    admin.call('DELETE', bind)
    check(creator.call('GET', CONTEXT)['canCreateWarehouse'] is False, '撤销查看动作应同步撤销建档资格')
    creator.call('POST', WAREHOUSES, warehouse('LostRead', org), 403)
    print('W05/W09：仅创建动作加 ALL 无建档资格，补查看动作可选组织，撤销后新建被拒绝')


def transfer(admin, web, codes, original, first, second):
    """调岗生效时先一次收回原范围并授予新仓查看，再处理可能提供重复动作的角色。"""
    uid, employee, _ = account(admin, web, 'rotation')
    extra = admin.role('other-team', [codes['warehouse:read'], codes['warehouse:update']])
    reader = admin.role('new-team', [codes['warehouse:read']])
    base = f'{USERS}/{uid}/roles/'
    warehouse_message(admin, base + original + '/impact')
    admin.grant(base + original, 'CHECK')
    grant(admin, uid, 'SPECIFIED', [first], risk=True)
    from wp05_reliability_client import execution, lookup, request
    stale = pending_role(admin, base + extra)
    grant(admin, uid, 'SPECIFIED', [first], write_mode='NONE')
    reject_stale_role(admin, base + extra, stale)
    grant(admin, uid, 'SPECIFIED', [first], risk=True)
    review, envelope = pending_role(admin, base + extra)
    method, url, body, headers = execution(base + extra, review, envelope)
    check(review['fingerprint'] != stale[0]['fingerprint'], '范围改回原值不应沿用旧确认')
    check(request(admin, method, url, dict(body, fingerprint=stale[0]['fingerprint']), headers, expect=409)
          == 'REFERENCE_GRANT_MISMATCH' and lookup(admin, envelope['receipt']) == envelope['receipt'],
          '旧确认不能消耗新登记')
    changed = request(admin, method, url, body, headers)
    check(changed['result'] == 'CHANGED' and lookup(admin, envelope['receipt']) == changed,
          '按最新范围确认后赋角未生效')
    prior = proposal(admin, uid, 'SPECIFIED', [first, second], risk=True)
    grant(admin, uid, 'SPECIFIED', [second], write_mode='NONE', risk=True)
    employee.call('GET', WAREHOUSES + '/' + first, expect=403)
    view_only(employee, second)
    warehouse_message(admin, base + original + '/removal-impact')
    employee.call('GET', base + original + '/removal-impact', expect=403)
    admin.call('DELETE', base + original)
    check('warehouse:update' in employee.call('GET', CONTEXT)['permissions'], '另一个角色仍提供编辑动作')
    # 另一经办人的旧请求失败，不得恢复调岗前的维护范围，也不能对新仓开放维护。
    admin.call('PUT', scope(uid), prior, 409)
    view_only(employee, second)
    admin.grant(base + reader, 'NONE')
    admin.call('DELETE', base + extra)
    check(set(employee.call('GET', CONTEXT)['permissions']) == {'warehouse:read'}, '调岗后的角色仍有多余动作')
    visible(employee, [second])
    view_only(employee, second)
    print('W12/W15/E05：仅改维护后原角色确认失效，往返变更仍失效。调岗先收回原仓，重复编辑动作不产生新仓维护资格')


def disabled_target(admin, web, first, second, third):
    """停用按两种范围的增量分别判断，混合增减和同数量换仓均不属于纯收缩。"""
    uid, _, _ = account(admin, web, 'departed')
    all_ids = [first, second, third]
    grant(admin, uid, 'SPECIFIED', all_ids, write_mode='SPECIFIED', write_ids=[first])
    pending = proposal(admin, uid, 'SPECIFIED', all_ids, risk=False)
    admin.call('PUT', f'{USERS}/{uid}/status', {'status': 'DISABLED'}, 204)
    admin.call('PUT', scope(uid), pending, 409)
    one = selection('SPECIFIED', [first])
    two = selection('SPECIFIED', [second])
    current = admin.call('GET', scope(uid))
    for read, write in ((selection('ALL'), one), (current['read'], two), (two, two)):
        admin.call('POST', scope(uid) + '/impact', {'read': read, 'write': write, 'version': current['version']}, 409)
    check(admin.call('GET', scope(uid)) == current, '停用账户混合扩权改变了授权')
    grant(admin, uid, 'SPECIFIED', [first], write_mode='NONE')
    admin.call('POST', scope(uid) + '/impact', {'read': two, 'write': selection('NONE'), 'version': '2'}, 409)
    grant(admin, uid, 'NONE')
    admin.call('POST', scope(uid) + '/impact', {'read': one, 'write': selection('NONE'), 'version': '3'}, 409)
    print('W13：停用账户指定全选转 ALL、等量替换、查看缩小但新增维护、撤权后重授均拒绝，可收缩与撤销')


def governance(lab, web, admin, codes, system, first):
    """隔离库内真实登录。先验证有动作但无维护，再经正式目录停用维护动作验证治理不依赖这些动作。"""
    uid, credentials = governance_fixture(lab, admin)
    governor = Browser(web, credentials['username'], credentials['password'])
    employee, _, _ = account(admin, web, 'recipient')
    governor.call('GET', scope(system), expect=403)
    governor.call('GET', scope(uid), expect=403)
    admin.call('GET', scope(uid), expect=403)
    view_only(governor, first)
    pending = proposal(governor, employee, 'SPECIFIED', [first], risk=False)
    admin.call('PUT', scope(employee), pending, 409)
    disabled = []
    try:
        for action in ('warehouse:update', 'warehouse:status'):
            path = f'{CAT}/{codes[action]}/status'
            admin.call('PUT', path, {'enabled': False}, 204)
            disabled.append(path)
        actions = set(governor.call('GET', CONTEXT)['permissions'])
        check('warehouse:scope:manage' in actions and not actions.intersection({'warehouse:update', 'warehouse:status'}),
              '撤去维护动作影响治理资格')
        grant(governor, employee, 'SPECIFIED', [first])
        check(admin.call('GET', scope(employee))['write'] == selection('SPECIFIED', [first]),
              '治理人无维护动作或维护范围时不能正常办理员工授权')
        view_only(governor, first)
        check(lab.query(f"""SELECT operator_id FROM audit_event WHERE scope_id=0 AND module_code='warehouse'
                AND action_code='scope.change' AND resource_id='{employee}' AND result='SUCCESS'""", FRESH) == uid,
              '授权流水必须属于真实治理经办人')
    finally:
        for path in reversed(disabled):
            admin.grant(path, 'CHECK', 204)
    view_only(governor, first)
    print('W10/W13/E07：独立治理经办人 ALL/NONE，另经正式入口停用编辑与启停后仍可为普通员工授权，审计归属正确')
    invalid_storage(lab, governor, admin, uid, employee, first)


def invalid_storage(lab, governor, admin, uid, employee, first):
    """数据库校验单行值、唯一性和外键。故意构造能通过单行约束的跨行错误，验证各使用入口。"""
    lab.assert_lab()
    update = 'UPDATE reference_warehouse_scope SET '
    item = f'INSERT INTO reference_warehouse_scope_item(subject_id,warehouse_id,can_write) VALUES ({uid},'
    bad_sql = [('3819', update + assignment + ' WHERE subject_id=' + uid) for assignment in
               ("read_mode='all'", "read_mode='NONE',write_mode='ALL'", "read_mode='SPECIFIED',write_mode='ALL'",
                'version=0')]
    bad_sql.extend([('3819', item + first + ',2)'), ('1452', item + '1,1)'),
                    ('1062', item + first + f',0),({uid},{first},1)')])
    for code, sql in bad_sql:
        rejected = lab.sql('START TRANSACTION; ' + sql + '; ROLLBACK', FRESH)
        check(rejected.returncode and code in rejected.stderr, '授权表约束未按预期拒绝 ' + code)
    path = WAREHOUSES + '/' + first
    authorized = admin.call('GET', path)
    command = proposal(governor, employee, 'NONE', risk=False)
    lab.query(item + first + ',0)', FRESH)
    try:
        for endpoint in (CONTEXT, WAREHOUSES + PAGE, path, OPTIONS, OPTIONS + '?warehouseId=' + first, scope(employee)):
            governor.call('GET', endpoint, expect=503)
        governor.call('POST', WAREHOUSES, warehouse('Invalid', authorized['organizationId']), 503)
        governor.call('PUT', path, details(authorized, '异常写入'), 503)
        governor.call('PUT', path + '/status', {'enabled': False, 'version': authorized['version']}, 503)
        governor.call('PUT', scope(employee), command, 503)
        check(admin.call('GET', path) == authorized and admin.call('GET', scope(employee))['version'] == '1',
              '损坏范围下的业务写入或授权不应落库')
    finally:
        lab.query(f'DELETE FROM reference_warehouse_scope_item WHERE subject_id={uid} AND warehouse_id={first}', FRESH)
    lab.query(update + "write_mode='SPECIFIED' WHERE subject_id=" + uid, FRESH)
    try:
        governor.call('GET', WAREHOUSES + PAGE, expect=503)
        governor.call('GET', scope(employee), expect=503)
    finally:
        lab.query(update + "write_mode='NONE' WHERE subject_id=" + uid, FRESH)
    view_only(governor, first)
    print('W02：非法模式、版本、标志、重复、未知仓库均被库约束拒绝。跨行错误中止查询、维护、新建及治理，恢复后可查')


def concurrent_scopes(admin, web, other, b, bob, first, second):
    """首次授权、查询与撤权、更新与撤权并发分别验证。两个请求都用各自的 Cookie 和已认证主体。"""
    path = WAREHOUSES + '/' + second
    uid, _, _ = account(admin, web, 'racing')
    left = proposal(admin, uid, 'SPECIFIED', [first], risk=False)
    right = proposal(other, uid, 'SPECIFIED', [second], risk=False)
    x, y = pair(lambda: admin.call('PUT', scope(uid), left, None),
                lambda: other.call('PUT', scope(uid), right, None))
    current = admin.call('GET', scope(uid))
    check(sorted([x, y]) == [200, 409] and current['read'] == current['write'] ==
          selection('SPECIFIED', [first] if x == 200 else [second]) and current['version'] == '1', '并发首次授权终态')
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


def overlapping_transactions(lab, jar, web, admin, first, second):
    """仅用于独占数据库竞争试验。两进程保留各自生产请求锁，第三连接只持锁，不修改业务数据。"""
    lab.assert_lab()
    uid, _, _ = account(admin, web, 'overlap')
    grant(admin, uid, 'SPECIFIED', [first])
    left = proposal(admin, uid, 'SPECIFIED', [first, second], write_mode='SPECIFIED', write_ids=[first], risk=False)

    def wait_for(status, expected):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            count = lab.query(f"""SELECT COUNT(DISTINCT ENGINE_TRANSACTION_ID)
                FROM performance_schema.data_locks WHERE OBJECT_SCHEMA='{FRESH}'
                AND OBJECT_NAME='reference_warehouse_scope' AND INDEX_NAME='PRIMARY'
                AND LOCK_TYPE='RECORD' AND LOCK_STATUS='{status}' AND LOCK_DATA='{uid}'""", FRESH)
            if int(count) == expected:
                return
            time.sleep(.1)
        raise RuntimeError('未观察到同一授权主行上的预期事务数 ' + status)

    # 两个真实会话各自生成预览。一个扩大查看，另一个仅收缩维护，原版本均为 1。
    with start(lab, jar, FRESH) as (_, other):
        right = proposal(other, uid, 'SPECIFIED', [first], write_mode='NONE', risk=False)
        with ThreadPoolExecutor(max_workers=3) as pool:
            holder = pool.submit(lab.query, f"""START TRANSACTION;
                SELECT subject_id FROM reference_warehouse_scope WHERE subject_id={uid} FOR UPDATE;
                DO SLEEP(7); ROLLBACK""", FRESH)
            wait_for('GRANTED', 1)
            left_call = pool.submit(admin.call, 'PUT', scope(uid), left, None)
            right_call = pool.submit(other.call, 'PUT', scope(uid), right, None)
            wait_for('WAITING', 2)
            check(holder.result() == uid, '锁定的授权目标不符')
            a, b = left_call.result(), right_call.result()
    check(sorted([a, b]) == [200, 409], '重叠事务只允许一个授权成功')
    winner, loser = (left, right) if a == 200 else (right, left)
    admin.call('PUT', scope(uid), loser, 409)
    current = admin.call('GET', scope(uid))
    check(current['version'] == '2' and all(current[k] == winner[k] for k in ('read', 'write')),
          '失败者覆盖了另一套范围或重复递增版本')
    events = lab.query(f"""SELECT details FROM audit_event WHERE module_code='warehouse'
        AND action_code='scope.change' AND resource_id='{uid}' AND result='SUCCESS' ORDER BY id""", FRESH).splitlines()
    check(len(events) == 2, '仅应记录首次授权和重叠事务中的胜者')
    event = json.loads(events[-1])
    expected = f'W{first},Q{second}' if a == 200 else f'Q{first}'
    check(event['fingerprint'] == winner['fingerprint'] and event['beforeVersion'] == '1'
          and event['afterVersion'] == '2' and event['afterItems1'] == expected, '重叠事务审计与生效范围不符')
    print('W14/W15：两个独立进程在同一授权主行同时等待，查看扩大/维护收缩响应', a, b,
          '仅一项变更到 v2，仅一条相应成功流水，拒绝旧请求')


def large_scopes(lab, admin, a, alice, ids, org):
    """19 位 ID 和 100 个指定仓库同时出现，验证前后完整范围与上限拒绝。"""
    ids.extend(admin.call('POST', WAREHOUSES, warehouse('Bulk' + str(i), org))['id'] for i in range(98))
    check(all(len(wid) == 19 for wid in ids), '须验证大整数 ID 原样往返')
    admin.call('POST', scope(a) + '/impact', {'version': admin.call('GET', scope(a))['version'],
               'read': selection('SPECIFIED', ids), 'write': selection('NONE')}, 400)
    admin.call('POST', scope(a) + '/impact', {'version': admin.call('GET', scope(a))['version'],
               'read': selection('ALL'), 'write': selection('SPECIFIED', ids)}, 400)
    grant(admin, a, 'SPECIFIED', ids[:-1], risk=True)
    audit_check(lab, admin, a, ids[:-1], ids[1:])
    page = alice.call('GET', WAREHOUSES + '?pageNumber=2&pageSize=50')
    check(page['totalItems'] == 100 and [item['id'] for item in page['items']] == ids[50:0:-1],
          '100 个指定仓库总数应排除第 101 个')
    alice.call('GET', WAREHOUSES + '/' + ids[0], expect=403)
    # 跨行总数不是单行 CHECK 的职责。注入第 101 条，确认受影响的使用者和管理者都不能取得截断结果。
    lab.query(f"""INSERT INTO reference_warehouse_scope_item (subject_id,warehouse_id,can_write)
        VALUES ({a},{ids[0]},1)""", FRESH)
    try:
        alice.call('GET', WAREHOUSES + PAGE, expect=503)
        admin.call('GET', scope(a), expect=503)
    finally:
        lab.query(f'DELETE FROM reference_warehouse_scope_item WHERE subject_id={a} AND warehouse_id={ids[0]}', FRESH)
    check(alice.call('GET', WAREHOUSES + PAGE)['totalItems'] == 100, '移除超量夹具后总数不符')
    print('19 位标识与第二页 50 条记录回读正确，101 个指定仓库输入拒绝 400，已存超额明细拦截 503')


def admin_scope(query, admin, uid, system, role):
    """独占库撤去系统身份的显式范围，不能凭角色隐式访问或为他人委派。"""
    def check_entry(expected):
        row = next(item for item in admin.call('GET', USERS + PAGE)['items'] if item['id'] == uid)
        detail = admin.call('GET', USERS + '/' + uid)
        for item in (row, detail):
            check(('warehouse:scope:manage' in item['actions']) == expected, '用户页可执行动作未同步本人治理资格')

    pending = proposal(admin, uid, 'ALL', risk=True)
    check_entry(True)
    # 独占测试库临时撤去资料读取，验证拥有全仓和治理动作仍不能读取授权清单或保存。
    for missing in ('warehouse:read', 'user:read'):
        check(query(f"SELECT enabled FROM permission_definition WHERE code='{missing}'") == '1', '缺少读取基线')
        query(f"UPDATE permission_definition SET enabled=0 WHERE code='{missing}'")
        try:
            check('warehouse:scope:manage' not in admin.call('GET', CONTEXT)['permissions'], '管理入口缺少资料资格')
            if missing == 'warehouse:read':
                check_entry(False)
            else:
                admin.call('GET', USERS + PAGE, expect=403)
            admin.call('GET', scope(uid), expect=403)
            admin.call('POST', scope(uid) + '/impact',
                       {key: pending[key] for key in ('read', 'write', 'version')}, 403)
            admin.call('PUT', scope(uid), pending, 403)
        finally:
            query(f"UPDATE permission_definition SET enabled=1 WHERE code='{missing}'")
    check_entry(True)
    check(admin.call('GET', scope(uid))['version'] == pending['version'], '拒绝后不改变范围')
    print('W10：临时分别收回仓库和用户读取，管理入口关闭，目标授权读取、预览和提交均拒绝 403')
    query(f"UPDATE reference_warehouse_scope SET read_mode='NONE',write_mode='NONE' WHERE subject_id={system}")
    try:
        visible(admin, [])
        check_entry(False)
        warehouse_message(admin, f'{USERS}/{uid}/roles/{role}/removal-impact', '核对')
        context = admin.call('GET', CONTEXT)
        check('warehouse:scope:manage' not in context['permissions'] and context['canCreateWarehouse'] is False,
              '无全仓范围时不得显示授权或新增入口')
        admin.call('POST', WAREHOUSES, warehouse('OutOfScope', admin.call('GET', UNITS)[0]['id']), 403)
        admin.call('PUT', scope(uid), pending, 403)
    finally:
        query(f"UPDATE reference_warehouse_scope SET read_mode='ALL',write_mode='ALL' WHERE subject_id={system}")
    check(query('SELECT COUNT(*) FROM reference_warehouse') == '101', '越权不可新增仓库')
    restored = admin.call('GET', CONTEXT)
    check_entry(True)
    check('warehouse:scope:manage' in restored['permissions'] and restored['canCreateWarehouse'] is True,
          '同令牌恢复全仓资格时管理入口应恢复可用')
    print('系统管理角色无显式 ALL 时列表为空、入口收起、新建与委派均 403，同令牌恢复')


def browser(lab, args):
    """在真实仓库分页与无范围账户上测试前端。只向浏览器传一次性输入的私有目录。"""
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(18)
    request_ids = {}

    def verify_logs(logs):
        if len(request_ids) != 4:
            return  # 浏览器失败时保留原阶段和原异常。
        check('请求追踪注册配置完成 dispatch=REQUEST,ASYNC,ERROR' in logs, '客户具体 DEBUG Logger 未生效')
        check('MyBatis 拦截链校验通过 blockAttack=true pagination=true' in logs
              and 'MyBatis 租户隔离检查完成 tenantIsolation=false' in logs, '实际 MyBatis 保护配置不符')
        check('module=product action=create' in logs and 'module=warehouse action=create' in logs,
              '商品或仓库提交日志缺失')
        for key, action in (('create', '创建账户'), ('password', '自行修改密码')):
            user_marker = '[traceId:' + request_ids[key] + ']'
            event = f'module=user operation={action} 变更已提交 result=committed userId={account}'
            check(sum(user_marker in line and event in line for line in logs.splitlines()) == 1,
                  action + '响应请求编号未唯一关联本账户提交日志')
        audit_marker = '[traceId:' + request_ids['audit'] + ']'
        check(sum(audit_marker in line and 'module=warehouse-scope action=replace' in line
                  and 'result=committed' in line for line in logs.splitlines()) == 1,
              '同一授权请求必须唯一关联提交日志及持久化审计')
        marker = '[traceId:' + request_ids['fault'] + ']'
        failures = [line for line in logs.splitlines() if marker in line and 'entry=ProductController.list' in line]
        check(len(failures) == 1 and 'result=unknown' in failures[0], '请求编号未唯一定位到商品存储故障')
        details = logs[logs.index(failures[0]):].split('\n')
        trace = '\n'.join(details[:2] + list(takewhile(lambda line: line.startswith(('Caused by:', '  [')), details[2:])))
        cause = re.search(r'\b(?:SQLSyntaxErrorException|SQLException)\b', trace)
        location = re.search(r'ProductService\.list:\d+', trace)
        check(cause, '缺少受限数据库原因类型')
        check(location, '缺少可定位的业务代码位置')
        check(not any(fragment in trace for fragment in ('jdbc:mysql:', 'SELECT ', 'command denied', 'Preparing:', 'Parameters:')),
              '存储诊断含 SQL、连接串或原始消息')
        print('WP02 客户 DEBUG 和关联格式已生效，商品故障仅一次，无原始 SQL。诊断摘录',
              marker, 'entry=ProductController.list result=unknown', cause.group(), location.group())

    logging = {'logging.level.root': 'INFO',
               'logging.level.com.platform.framework.log.FrameworkLogAutoConfiguration': 'DEBUG',
               'logging.pattern.level': '%5p [traceId:%X{traceId:-}]'}
    with preview_server(lab, args.jar, args.dist, args.evidence, verify_logs=verify_logs,
                        SPRING_APPLICATION_JSON=json.dumps(logging)) as (web, admin):
        catalog = admin.catalog()

        def employee(name, *teams):
            password = secrets.token_hex(18)
            uid = admin.create(name, password)
            for role, actions in teams:
                rid = admin.role(role, [catalog[key]['id'] for key in actions])
                admin.grant(f'{USERS}/{uid}/roles/{rid}', 'CHECK' if len(actions) > 1 else 'NONE')
            return {'username': name, 'password': password}

        member = employee('qa.warehouse', ('store-team', WAREHOUSE_ACTIONS))
        editor = employee('qa.editor', ('catalog-editor', ('product:read', 'product:create')))
        hq = employee('qa.hq', ('hq-team', ('warehouse:read', 'warehouse:create')))
        maintenance = ('warehouse:read', 'warehouse:update')
        transfer = employee('qa.transfer', ('transfer-origin', maintenance), ('transfer-backup', maintenance))
        viewer = employee('qa.onlyread', ('transfer-reader', ('warehouse:read',)))
        _, governance = governance_fixture(lab, admin)
        web.secret_values.update(entry['password'] for entry in (member, governance, hq, transfer, viewer, editor))
        org = unit(admin, 'HQ')['id']
        for i in range(1, 26):
            admin.call('POST', WAREHOUSES, warehouse(f'W{i:02d}', org))
        write_private(lab.work / 't05-browser.json', json.dumps({**member, 'governance': governance, 'hq': hq, 'editor': editor,
                                                                'transfer': transfer, 'viewer': viewer,
                                                                'changed': lab.s['changed'], 'reset': lab.s['reset']}))
        browser_env = {**os.environ, 'T05_ORIGIN': web.origin, 'T05_WORK': str(lab.work),
                       'T05_EVIDENCE': str(args.evidence), 'T05_ACCOUNT': member['username']}
        command = ['node', 'tests/t05-browser.mjs']
        subprocess.run(command, cwd=APP / 'web', check=True, timeout=480, env=browser_env)
        # 仅在夹具确认过标签的独占库制造真实读取故障。恢复权限后再核对业务终态。
        lab.assert_lab()
        lab.query(f'REVOKE SELECT ON {FRESH}.reference_product FROM runtime')
        try:
            subprocess.run(command + ['--storage-failure'], cwd=APP / 'web', check=True, timeout=90, env=browser_env)
        finally:
            lab.query(f'GRANT SELECT ON {FRESH}.reference_product TO runtime')
        account = (lab.work / 'account.id').read_text()
        check(re.fullmatch('[1-9][0-9]{0,18}', account), '浏览器创建账户标识异常')
        count = lab.query(f"""SELECT COUNT(*) FROM auth_audit WHERE actor_user_id={account}
                              AND event='LOGIN_SUCCEEDED'""", FRESH)
        check(count == '2', '新建账户改密前后两次登录应有两条认证审计')
        for name in ('audit', 'fault', 'create', 'password'):
            request_id = (lab.work / (name + '.trace')).read_text()
            check(re.fullmatch('[a-f0-9]{32}', request_id), '浏览器回传的请求编号格式异常')
            request_ids[name] = request_id
        count = lab.query(f"""SELECT COUNT(*) FROM audit_event WHERE request_id='{request_ids["audit"]}'
                              AND module_code='warehouse' AND action_code='scope.change' AND result='SUCCESS'""", FRESH)
        check(count == '1', '浏览器授权回执编号没有对应唯一成功审计')
        print('WP02 新建账户改密前后两次登录审计存在，本轮关联编号', request_ids)


def wp03_browser(lab, args):
    """管理员和员工使用生产前端，最终由独立 HTTP 读取与 MySQL 共同核对授权、资料和审计。"""
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(18)
    with preview_server(lab, args.jar, args.dist, args.evidence) as (web, admin):
        uid, employee, password = account(admin, web, 'qa.wp03')
        org = unit(admin, 'HQ')['id']
        stores = {}
        for code, name in (('BJ', '北京仓库'), ('SH', '上海仓库')):
            stores[code] = admin.call('POST', WAREHOUSES, {**warehouse(code, org), 'name': name})['id']
        write_private(lab.work / 'wp03.json', json.dumps({'username': 'qa.wp03', 'password': password}))
        # Playwright 中断请求时可能将请求头写入标准错误。只输出脚本定义的阶段和核对结果。
        result = run(['node', 'tests/wp03-browser.mjs'], cwd=APP / 'web', timeout=420,
                     env={**os.environ, 'T05_ORIGIN': web.origin, 'T05_WORK': str(lab.work),
                          'T05_EVIDENCE': str(args.evidence)})
        for line in result.stdout.splitlines():
            if line.startswith(('PASS ', 'WP03 失败阶段 ')):
                print(line)
        success(result, 'WP03 浏览器办理')
        lab.assert_lab()
        query = lambda sql: lab.query(sql, FRESH)
        codes = ['warehouse:read', 'warehouse:update']
        roles = {item['code']: item['id'] for item in admin.call('GET', ROLES + PAGE)['items']}
        keeper, mixed = roles['wp03-keeper'], roles['wp03-mixed']
        check('wp03-unknown' not in roles and 'wp03-receipt' in roles, '未知回执或刷新失败的实际终态不符')
        receipt = roles['wp03-receipt']
        check(query(f'SELECT COUNT(*) FROM permission_role_permission WHERE role_id={receipt}') == '1'
              and query(f"SELECT COUNT(*) FROM permission_audit WHERE role_id={receipt} AND action='BIND_PERMISSION'") == '1',
              '成功后回读中断应只有一条绑定和对应权限审计')
        for rid in (keeper, mixed):
            stored = query(f"""SELECT p.code FROM permission_role_permission rp
                JOIN permission_definition p ON p.id=rp.permission_id WHERE rp.role_id={rid} ORDER BY p.code""")
            check(stored.splitlines() == codes, '角色存在多余或缺失权限')
            check(sorted(p['code'] for p in admin.call('GET', f'{ROLES}/{rid}/permissions')) == codes,
                  '角色回读与实库不符')
        events = query(f"""SELECT a.action FROM permission_audit a JOIN permission_definition p
            ON p.id=a.permission_id WHERE a.role_id={mixed} AND p.code='product:update' ORDER BY a.id""")
        check(events.splitlines() == ['BIND_PERMISSION', 'UNBIND_PERMISSION'], '商品误配增删审计数量不符')
        check(query(f'SELECT role_id FROM permission_subject_role WHERE subject_id={uid}') == keeper, '员工角色不符')
        check(query(f"""SELECT read_mode,write_mode FROM reference_warehouse_scope WHERE subject_id={uid}""")
              == 'ALL\tSPECIFIED', '员工双范围不符')
        check(query(f"""SELECT warehouse_id,can_write FROM reference_warehouse_scope_item WHERE subject_id={uid}""")
              == stores['BJ'] + '\t1', '员工应仅维护北京仓库')
        state = query("""SELECT w.code,w.address,o.code FROM reference_warehouse w
            JOIN organization_unit o ON o.id=w.organization_id WHERE w.code IN ('BJ','SH') ORDER BY w.code""")
        check(state.splitlines() == ['BJ\t东门收货区\tWP03BEIJING', 'SH\t南街\tHQ'], '实际组织归属或地址不符')
        check(sorted(employee.call('GET', CONTEXT)['permissions']) == codes, '员工权限集合不符')
        print('PASS A02/A10 实库两个角色各 2 项，误授和纠正各 1 条权限审计，员工仅主岗，ALL/SPECIFIED 仅北京可维护，北京和上海资料终态正确')
        for endpoint in (CAT + PAGE, f'{ROLES}/{keeper}/permissions', f'{USERS}/{uid}/roles', UNITS,
                         OPTIONS, OPTIONS + '?warehouseId=' + stores['SH']):
            employee.call('GET', endpoint, expect=403)
        sh = employee.call('GET', WAREHOUSES + '/' + stores['SH'])
        employee.call('PUT', WAREHOUSES + '/' + stores['SH'], details(sh, '越界修改'), 403)
        employee.call('POST', WAREHOUSES, warehouse('DENIED', org), 403)
        bj = employee.call('GET', WAREHOUSES + '/' + stores['BJ'])
        employee.call('PUT', WAREHOUSES + '/' + stores['BJ'] + '/status',
                      {'enabled': False, 'version': bj['version']}, 403)
        check(query("SELECT COUNT(*) FROM reference_warehouse WHERE enabled=1") == '2'
              and query("SELECT name FROM reference_warehouse WHERE code='SH'") == '上海仓库', '越权写入改变资料')
        print('PASS A04/A09/A10 员工目录、摘要、分配、整树、创建、启停及上海写入越权均 403，资料未改变')
        # 仅使用独立空角色核对重复提交。每次 PUT 均重新读取强制预览。
        rid = roles['wp03-handoff']
        catalog = admin.catalog()
        fixed_queries(admin, query, catalog)
        action = catalog['warehouse:read']['id']
        for endpoint in (f'{ROLES}/{rid}/permissions/{action}', f'{USERS}/{uid}/roles/{rid}'):
            before = int(query(f'SELECT COUNT(*) FROM permission_audit WHERE role_id={rid}'))
            check(admin.grant(endpoint) is True and admin.grant(endpoint) is False, '重复授予布尔回执')
            check(admin.call('DELETE', endpoint) is True and admin.call('DELETE', endpoint) is False, '重复解除布尔回执')
            check(int(query(f'SELECT COUNT(*) FROM permission_audit WHERE role_id={rid}')) == before + 2,
                  '未变更操作不应多写审计')
        check(not query(f'SELECT permission_id FROM permission_role_permission WHERE role_id={rid}')
              and query(f'SELECT role_id FROM permission_subject_role WHERE subject_id={uid}') == keeper, '重复回执后终态')
        print('PASS A06 两类关系 PUT/DELETE 分别返回 true、false，实际变更与权限审计各一条，交接空角色和员工恢复原状')


def search_browser(lab, args):
    """复用现有开户、仓库候选和分权夹具，在独立实例核对组织与角色管理检索。"""
    import admin_search

    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(18)
    with preview_server(lab, args.jar, args.dist, args.evidence) as (web, admin):
        target = admin_search.prepare(admin, UNITS)
        admin_search.check_roles(lab, admin)
        # 仅有仓库候选资格时直接读取两类管理列表均应被拒绝，再赋予可动态撤回的查询角色。
        uid, client, password = account(admin, web, 'qa.search')
        codes = {key: value['id'] for key, value in admin.catalog().items()}
        creator = admin.role('search-creator', [codes['warehouse:read'], codes['warehouse:create']])
        admin.grant(f'{USERS}/{uid}/roles/{creator}')
        grant(admin, uid, 'ALL', write_mode='NONE', risk=True, creation=(False, True))
        check_organization_options(admin, client.call('GET', OPTIONS))
        client.call('GET', UNITS, expect=403)
        client.call('GET', ROLES + '?keyword=night', expect=403)
        reader = admin.role('search-reader', [codes['role:read'], codes['organization:read']])
        admin.grant(f'{USERS}/{uid}/roles/{reader}')
        check(client.call('GET', ROLES + '?keyword=night_sort_043')['totalItems'] == 1,
              '授予角色读取后应能检索')
        print('PASS A05 仓库专用候选四字段及父链正确，未授权组织树和角色检索均 403')
        write_private(lab.work / 'search.json', json.dumps({'username': 'qa.search', 'password': password,
                                                           'target': target, 'reader': reader, 'uid': uid}))
        admin_search.browser(lab, args, web, admin, client, UNITS)


def fixed_queries(admin, query, catalog):
    """按正式编码逐一核对七项查询动作，不能从编码后缀或敏感标志推断可变性。"""
    check(len(READS) == 7 and READS <= set(catalog), '七项查询不全')
    for code in sorted(READS):
        item = catalog[code]
        check(item['enabled'] and not item['statusMutable'], '查询必须启用且禁止在线启停')
        admin.call('PUT', f"{CAT}/{item['id']}/status", {'enabled': False}, 403)
    enabled = set(query('SELECT code FROM permission_definition WHERE enabled=1').splitlines())
    check(READS <= enabled, '查询动作停用请求必须全部拒绝')
    print('PASS 七项查询动作停用直调均拒绝 403，实库逐码仍启用')


def deleted_visibility(lab, web, admin):
    """只在独占业务库构造删除行。核对原目录权限、存量会话和业务范围，无业务删除入口。"""
    lab.assert_lab()
    product = {'code': 'HiddenItem', 'name': '测试件', 'unit': '个', 'description': None}
    item = admin.call('POST', PRODUCTS, product)
    dept = unit(admin, 'HiddenOrg')
    document = warehouse('HiddenStore', dept['id'])
    store = admin.call('POST', WAREHOUSES, document)
    uid, signed, password = account(admin, web, 'hidden.actor')
    grant(admin, uid, 'SPECIFIED', [store['id']])
    check(signed.call('GET', CONTEXT) is not None, '删除前会话应有效')
    pid, wid = item['id'], store['id']
    check(all(value.isdecimal() for value in (uid, pid, wid)), '测试标识格式')
    for table, key in (('reference_product', pid), ('reference_warehouse', wid)):
        check(lab.query(f'UPDATE {table} SET deleted=1 WHERE id={key}; SELECT ROW_COUNT()', FRESH) == '1',
              '未命中本轮数据')
    for path, term in [(PRODUCTS, 'HiddenItem'), (WAREHOUSES, 'HiddenStore')]:
        page = admin.call('GET', path + PAGE + '&keyword=' + term)
        check(page['totalItems'] == 0 and not page['items'], '已删除记录泄漏到分页或总数')
    product_url, warehouse_url = PRODUCTS + '/' + pid, WAREHOUSES + '/' + wid
    admin.call('GET', product_url, expect=404)
    admin.call('PUT', product_url, {'name': '无效', 'version': item['version'], 'description': None}, 409)
    admin.call('PUT', product_url + '/status', {'enabled': False, 'version': item['version']}, 404)
    admin.call('POST', PRODUCTS, product, 409)
    admin.call('GET', warehouse_url, expect=403)
    admin.call('PUT', warehouse_url, details({**document, **store}, '无效'), 403)
    admin.call('PUT', warehouse_url + '/status', {'enabled': False, 'version': store['version']}, 403)
    admin.call('POST', WAREHOUSES, document, 409)
    # 失效关联必须可检测，不能落回全仓、空范围或忽略部分明细。
    admin.call('GET', scope(uid), expect=503)
    fresh = admin.create('hidden.target', secrets.token_hex(18))
    rights = selection('SPECIFIED', [wid])
    admin.call('POST', scope(fresh) + '/impact', {'read': rights, 'write': rights, 'version': '0'}, 400)
    check(lab.query(f"SELECT COUNT(*) FROM reference_warehouse_scope_item WHERE subject_id={uid} AND warehouse_id={wid}",
                    FRESH) == '1', '未授权修改了原有范围')
    admin.call('PUT', UNITS + '/' + dept['id'] + '/status', {'enabled': False, 'version': dept['version']})
    for table, key in (('reference_product', pid), ('reference_warehouse', wid)):
        check(lab.query(f'SELECT COUNT(*) FROM {table} WHERE id={key} AND deleted=1 AND enabled=1 AND version=1',
                        FRESH) == '1', table + ' 已删除行发生变化')
    lab.query(f'UPDATE user_account SET deleted=1 WHERE id={uid}', FRESH)
    signed.call('GET', CONTEXT, expect=401)
    Browser(web, 'hidden.actor', password, 401)
    print('PASS SD01R 已删商品、仓库、范围失效、组织停用、原码占用及旧会话拒绝')


def verify(lab, args):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.provision(args.delivery)
    comments(lab)
    # 商品和仓库沿用启停。公共字段必须存在，但不能利用删除标记绕开资料与范围规则。
    check(lab.query("""
        SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
          AND table_name IN ('reference_product','reference_warehouse') AND column_name='deleted'
          AND column_type='tinyint' AND is_nullable='NO' AND column_default='0'
          AND column_comment='逻辑删除标记，0未删除，1已删除'
        """, FRESH) == '2', '商品、仓库公共删除字段不符')
    if args.scenario == 'matrix':
        from t04_mysql_matrix import verify as verify_sql
        verify_sql(lab, args.jar)
        return
    deploy(lab, args)
    if args.scenario == 'wp05':
        from wp05_auth import fresh
        if args.it_repo:
            with start(lab, args.jar, DB) as (_, operator):
                target = operator.create('it.ordinary', secrets.token_hex(20))
                integration(lab, args, operator=operator, target=target)
        with start(lab, args.jar, FRESH) as (web, admin):
            fixed_queries(admin, lambda sql: lab.query(sql, FRESH), admin.catalog())
            fresh(lab, web, admin)
        return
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
    if args.scenario == 'search':
        search_browser(lab, args)
        return
    if args.scenario == 'wp03':
        wp03_browser(lab, args)
        return
    if args.scenario == 'browser':
        browser(lab, args)
        return
    # 当前版本建立岗位和仓库授权必须经过 grant-v1，旧直写在服务端应继续被拒绝。
    from wp05_reliability_client import GrantBrowser
    with start(lab, args.jar, FRESH) as (web, _):
        admin = GrantBrowser(web, LOGIN, lab.s['first'])
        other = GrantBrowser(web, LOGIN, lab.s['first'])
        product_checks(admin, other)
        dimensions = organization_checks(admin, other)
        scope_checks(lab, web, admin, other, *dimensions)
        first, second = lab.query("SELECT id FROM reference_warehouse WHERE code IN ('StoreA','StoreB') ORDER BY id",
                                  FRESH).splitlines()
        overlapping_transactions(lab, args.jar, web, admin, first, second)
    for table in ('reference_product', 'reference_warehouse'):
        check(lab.query(f'SELECT COUNT(*) FROM {table} WHERE deleted<>0', FRESH) == '0',
              table + ' 的普通操作改变了删除标记')
        statement = f'UPDATE {table} SET deleted=1 ORDER BY id LIMIT 1'
        denied = lab.sql(statement, FRESH, 'runtime')
        check(denied.returncode and '1143' in denied.stderr, table + ' 运行账号不应有删除列更新权')
    with start(lab, args.jar, FRESH) as (_, admin):
        check(admin.call('GET', WAREHOUSES + PAGE)['totalItems'] == 101, '重启后仓库或范围不符')
        print('新进程重新认证，同一低权限运行身份重新读取已提交的仓库与范围')
        deleted_visibility(lab, admin.web, admin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scenario', choices=('business', 'browser', 'matrix', 'r03', 'wp03', 'search', 'wp05'))
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--it-repo', type=Path, help='隔离 Maven 仓库，执行两个显式 IT，wp05 另加授权 IT。server 必须为同批隔离工程')
    parser.add_argument('--dist', type=Path, help='本轮生产前端构建目录，browser、wp03 和 search 必填，r03 可选')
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
    if args.scenario in ('browser', 'wp03', 'search') or args.scenario == 'r03' and (args.dist or args.batch):
        if not args.dist or not args.batch or args.batch.startswith('.') or Path(args.batch).name != args.batch:
            parser.error('浏览器验收需要 --dist 以及单段名称 --batch')
        group = args.scenario if args.scenario in ('wp03', 'search') else 'wp01'
        args.evidence = APP / '.local/evidence' / group / args.batch
        if (args.evidence.resolve() != args.evidence or args.evidence.exists()
                or not (args.dist / 'index.html').is_file()):
            parser.error('批次已存在或前端构建不完整')
    elif args.batch or args.dist:
        parser.error('仅 browser、wp03、search 和 r03 支持 --dist 和 --batch')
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
