"""独占库合成员工。请求、规则预期和写探针分列，实际响应只作观察。"""
from contextlib import contextmanager
import json
import re
import secrets

from t04_mysql import LOGIN
from t04_r02 import CONTEXT, FRESH, PAGE, USERS
from t05 import WAREHOUSES, details, proposal, scope, selection, unit, warehouse
from wp05_reliability_client import GrantBrowser
from wp05_reliability_http import counts
from f019_browser import browse, digest
from wh_inputs import require

# 东、西是按创建顺序绑定的逻辑位置。外部数据无权改变授权、预期或探针。
CASES = {
    #       查看    维护    可见    可改   试写成功  试写拒绝
    'WH-01': ('东',   '',     '东',   '',     '',      '东西'),
    'WH-02': ('东西', '东',   '东西', '东',   '东',    '西'),
    'WH-03': ('东西', '西',   '东西', '西',   '西',    '东'),
}
RIGHTS = ('warehouse:read', 'warehouse:update')
EMPTY = ('NONE', 'NONE', [])
ALL = ('ALL', 'NONE', [])


class Mismatch(Exception):
    def __init__(self, step, expected, actual):
        self.facts = dict(step=step, expected=expected, actual=actual)


def equal(step, expected, actual):
    if expected != actual or type(expected) is not type(actual):
        raise Mismatch(step, expected, actual)


def validate(case, data):
    require(case in (*CASES, 'WH-04') and type(data) is dict and set(data) == {'employee', 'east', 'west'}
            and all(type(v) is str for v in data.values()), '需要指定用例及 employee、east、west 三个字符串，禁止覆盖预期')
    require(re.fullmatch(r'qa\.[a-z]{3,12}', data['employee']) and data['employee'] != LOGIN
            and all(re.fullmatch(r'[A-Z]{2,6}[0-9]{2}', data[k]) for k in ('east', 'west'))
            and data['east'] != data['west'] and not any(v.startswith('BUFFER') for v in data.values()), '请使用不同的合成仓码和独立 qa 员工')


def prepare(lab, web, admin, data, browser):
    actor = str(lab.s['first_id'])
    equal('管理员', actor, web.me(admin.token)['userId'])
    equal('管理员范围资格', True, 'warehouse:scope:manage' in admin.call('GET', CONTEXT)['permissions'])
    password = secrets.token_hex(24)
    uid = admin.create(data['employee'], password)
    require(re.fullmatch('[1-9][0-9]*', uid) and uid != actor, '目标身份不符')
    perms = admin.catalog()
    equal('敏感修改策略', True, perms['warehouse:update']['sensitive'])
    role = admin.role('wh-review', [perms[x]['id'] for x in RIGHTS])
    equal('员工岗位', True, admin.grant(f'{USERS}/{uid}/roles/{role}'))
    employee = GrantBrowser(web, data['employee'], password)
    equal('员工身份', uid, web.me(employee.token)['userId'])
    equal('仅两个动作', sorted(RIGHTS), sorted(employee.call('GET', CONTEXT)['permissions']))
    initial = admin.call('GET', scope(uid))
    equal('初始双 NONE', ['0', selection('NONE'), selection('NONE'), []],
          [initial[x] for x in ('version', 'read', 'write', 'warehouses')])
    equal('初始主库', '0\t0', lab.query(f"""SELECT
        (SELECT COUNT(*) FROM reference_warehouse_scope WHERE subject_id={uid}),
        (SELECT COUNT(*) FROM reference_warehouse_scope_item WHERE subject_id={uid})""", FRESH))
    org = unit(admin, 'EASTORG')['id']
    stores = {}
    for key in ('east', 'west'):
        if browser and key == 'west':
            for i in range(2, 23):
                admin.call('POST', WAREHOUSES, warehouse(f'BUFFER{i:02}', org))
        body = warehouse(data[key], org)
        if browser:
            body['name'] = '同名库'
        wid = admin.call('POST', WAREHOUSES, body)['id']
        require(re.fullmatch('[1-9][0-9]*', wid), '仓库 ID 不合法')
        stores['东' if key == 'east' else '西'] = wid
    require(int(stores['东']) < int(stores['西']), '夹具顺序或 ID 冲突')
    lab.note(actor=actor, target=uid, stores=stores, initial='NONE/NONE v0', actions=RIGHTS, sensitive=RIGHTS[1])
    return employee, password, stores


def snapshot(lab, uid, chain, baseline, fingerprint=None):
    """独立观察当前范围、实际明细、逐笔审计与办理计数。"""
    version = len(chain) - 1
    read, write, items = chain[-1]
    facts = lab.query(f"""SELECT version,read_mode,write_mode,update_by
        FROM reference_warehouse_scope WHERE subject_id={uid};
        SELECT CONCAT(IF(can_write,'W','Q'),warehouse_id) FROM reference_warehouse_scope_item
        WHERE subject_id={uid} ORDER BY warehouse_id""", FRESH).splitlines()
    equal('主库版本、范围、修改人与明细', [f"{version}\t{read}\t{write}\t{lab.s['first_id']}", *items], facts)
    now = counts(lab)
    equal('办理登记与终态增量', [0, 0], [a-b for a, b in zip(now[3:], baseline[3:])])
    events = lab.query("""SELECT operator_id,operator_type,resource_type,resource_id,details
        FROM audit_event WHERE scope_id=0 AND module_code='warehouse' AND action_code='scope.change'
        AND result='SUCCESS' ORDER BY id""", FRESH).splitlines()
    equal('范围成功事件数', version, len(events))
    for i, line in enumerate(events):
        actor, kind, resource, target, raw = line.split('\t')
        equal('逐笔主体与资源', [str(lab.s['first_id']), 'JWT', 'user', uid], [actor, kind, resource, target])
        event = json.loads(raw)
        equal('确认与敏感动作', ['2', 'CHECK', True],
              [event['format'], event['confirmation'], RIGHTS[1] in event['sensitive'].split(',')])
        if fingerprint:
            equal('预览指纹匹配', True, event['fingerprint'] == fingerprint)
        for side, n in (('before', i), ('after', i+1)):
            r, w, rows = chain[n]
            keys = {k: v for k, v in event.items() if k.startswith(side + 'Items')}
            equal('审计' + side, [r, w, str(n), {side + 'Items1': ','.join(rows)} if rows else {}],
                  [event[side+'ReadMode'], event[side+'WriteMode'], event[side+'Version'], keys])
    lab.note(scope=chain, audit=version, confirmation='CHECK', registrationDelta=0, terminalDelta=0)


def probe(lab, admin, employee, rows, case):
    _, _, visible, editable, allow, deny = CASES[case]
    result = employee.call('GET', WAREHOUSES + PAGE)
    equal('列表总数与 ID 降序', [len(visible), [rows[k] for k in reversed(visible)]],
          [result['totalItems'], [r['id'] for r in result['items']]])
    equal('编辑资格', sorted(rows[k] for k in editable), sorted(r['id'] for r in result['items'] if r['canEdit']))
    uid = lab.record['target']
    if case == 'WH-01':
        west = admin.call('GET', WAREHOUSES + '/' + rows['西'])
        for query, total in [(PAGE + '&keyword=' + west['code'], 0), ('?pageNumber=2&pageSize=1', 1)]:
            page = employee.call('GET', WAREHOUSES + query)
            equal('隐藏筛选或尾页', [total, []], [page['totalItems'], page['items']])
        errors = [employee.call('GET', WAREHOUSES + '/' + wid, expect=403) for wid in (rows['西'], '999999999')]
        equal('拒绝详情无泄露', True, errors[0] == errors[1] and west['code'] not in errors[0])
        lab.note(hidden=dict(filterTotal=0, tailTotal=1, tailSize=0, detail=[403, 403]))
    writes = {}
    for k in allow + deny:
        wid = rows[k]
        path = WAREHOUSES + '/' + wid
        before = admin.call('GET', path)
        if k in visible:
            view = employee.call('GET', path)
            equal('详情', [wid, k in editable], [view['id'], view['canEdit']])
        def read():
            return lab.query(f"""SELECT id,code,name,organization_id,address,description,enabled,version,
                create_time,create_by,update_time,update_by FROM reference_warehouse WHERE id={wid}""", FRESH).split('\t')
        original = read()
        equal('主库资料前态', True, len(original) == 12 and original[0] == wid and original[7] == str(before['version']))
        body = details(before, k + '仓新资料')
        lab.note(phase=k + '仓资料 PUT', receipt='未知，按原仓查证，禁止重提')
        code = 200 if k in allow else 403
        employee.call('PUT', path, body, expect=code)
        lab.note(receipt=code)
        after = read()
        equal('主库资料后态齐全', 12, len(after))
        if k in allow:
            expected = original.copy()
            expected[2:6] = [body['name'], body['organizationId'], '东街', 'NULL']
            expected[7], expected[10], expected[11] = str(int(original[7])+1), after[10], uid
            equal('允许写终态', expected, after)
            actual = employee.call('GET', path)
            equal('允许写回读', [wid, body['name'], '东街', None, body['organizationId'], expected[7]],
                  [str(actual[x]) if x == 'version' else actual[x]
                   for x in ('id', 'name', 'address', 'description', 'organizationId', 'version')])
        else:
            equal('拒写后资料不变', original, after)
        writes[k] = dict(status=code, version=[original[7], after[7]], updateBy=after[11])
        lab.note(writes=writes)
    lab.note(visible=[rows[k] for k in visible], editable=[rows[k] for k in editable])


def execute(lab, web, case, data):
    validate(case, data)
    browser = case == 'WH-04'
    admin = GrantBrowser(web, LOGIN, lab.s['first'])
    employee, password, rows = prepare(lab, web, admin, data, browser)
    uid = lab.record['target']
    baseline = counts(lab)
    equal('初始范围事件', '0', lab.query("SELECT COUNT(*) FROM audit_event WHERE module_code='warehouse' "
                                     "AND action_code='scope.change' AND result='SUCCESS'", FRESH))
    lab.note(baseline=baseline, phase='范围预览')
    if browser:
        browser_case(lab, web, admin, data, password, rows, baseline)
        return
    read, write, visible, editable, _, _ = CASES[case]
    ids = lambda keys: [rows[k] for k in keys]
    request = proposal(admin, uid, 'SPECIFIED', ids(read), risk=True,
                       write_mode='SPECIFIED' if write else 'NONE', write_ids=ids(write))
    equal('原版本', '0', request['version'])
    lab.note(phase='范围 PUT', receipt='未知，按目标和版本查证，禁止重提', requiresCheck=True)
    equal('保存变更', True, admin.call('PUT', scope(uid), request))
    lab.note(phase='独立回读', receipt=200)
    saved = admin.call('GET', scope(uid))
    mode = 'SPECIFIED' if editable else 'NONE'
    equal('保存回读', ['1', selection('SPECIFIED', ids(visible)), selection(mode, ids(editable)), ids(visible)],
          [saved['version'], saved['read'], saved['write'], [r['id'] for r in saved['warehouses']]])
    chain = [EMPTY, ('SPECIFIED', mode, [('W' if k in editable else 'Q') + rows[k] for k in visible])]
    snapshot(lab, uid, chain, baseline, request['fingerprint'])
    lab.note(phase='员工读写')
    probe(lab, admin, employee, rows, case)
    snapshot(lab, uid, chain, baseline, request['fingerprint'])


def browser_case(lab, web, admin, data, password, rows, baseline):
    uid = lab.record['target']
    ids = list(rows.values())

    @contextmanager
    def after_conflict():
        snapshot(lab, uid, [EMPTY, ALL], baseline)
        lab.note(phase='冲突后重新核对及回执中断', conflictVersion=1, conflictAudit=1)
        yield

    payload = dict(uid=uid, ids=ids, east=data['east'], west=data['west'],
                   admin=dict(username=LOGIN, password=lab.s['first']),
                   employee=dict(username=data['employee'], password=password))
    lab.note(phase='浏览器双会话', contexts=['甲', '乙', '员工'], preview=web.origin.split(':')[-1],
             proof='../../' + lab.shots.parent.name + '/' + lab.shots.name)
    try:
        browse(lab, web, lab.shots, payload, transition=after_conflict, script='../../ops/verification/wh_browser')
    finally:
        window = lab.shots / 'window.json'
        if window.is_file():
            lab.note(window=json.loads(window.read_text()))
    equal('窗口记录', True, 'window' in lab.record)
    images = {p.name: digest(p) for p in lab.shots.glob('*.png')}
    equal('必要截图', ['conflict.png', 'employee.png', 'lost.png', 'same-name.png'], sorted(images))
    lab.note(images=images, visible=ids, editable=ids[1:], phase='浏览器提交后独立核账')
    actual = admin.call('GET', scope(uid))
    equal('观察者回读', ['2', selection('SPECIFIED', ids), selection('SPECIFIED', ids[1:])],
          [actual['version'], actual['read'], actual['write']])
    snapshot(lab, uid, [EMPTY, ALL, ('SPECIFIED', 'SPECIFIED', ['Q'+ids[0], 'W'+ids[1]])], baseline)
