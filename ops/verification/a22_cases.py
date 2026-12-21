"""A22 只在已预检的新装库执行。浏览器证明发送窗口，另一会话与主库证明结果。"""
from contextlib import ExitStack, contextmanager
import hashlib
import json
import re
import secrets

from f019_browser import browse, digest
from t04_mysql import LOGIN
from t04_r02 import CONTEXT, FRESH, PAGE, ROLES, USERS
from wh_cases import equal
from wh_inputs import require
from wp05_auth import DIRECTORY, READ, without_system_permission
from wp05_reliability_client import GrantBrowser
from wp05_reliability_http import counts

CASES = {'A22-01': 0, 'A22-02': 0, 'A22-03': 1}


def validate(case, data):
    require(case in CASES and type(data) is dict and set(data) == {'employee', 'role'}
            and all(type(v) is str for v in data.values())
            and re.fullmatch(r'qa\.[a-z]{3,12}', data['employee']) and data['employee'] != LOGIN
            and re.fullmatch(r'qa-[a-z]{3,12}', data['role']), '仅允许合成 qa.员工 和 qa-角色，各接 3～12 个小写字母')


def window_check(case, window):
    equal('登记发送', CASES[case], window.get('registration'))
    equal('业务发送', 0, window.get('business'))
    equal('其他写', 0, window.get('other'))
    equal('观察器对照与窗口完整', True, window.get('control') == [1, 1]
          and window.get('begin') == case and window.get('end') is True and 'failure' not in window)
    equal('同号待核重开', case == 'A22-03', window.get('samePending'))


def pending(lab):
    # 只保留批内关联，操作号不落盘。
    return lab.query("""SELECT actor_id,key1,key2,action,confirmation_type,
        (claimed_at IS NULL),LOWER(HEX(operation_id))
        FROM reference_grant_operation WHERE slot='R' AND active=1""", FRESH).splitlines()


def execute(lab, web, case, data):
    personal = case == 'A22-01'
    admin = GrantBrowser(web, LOGIN, lab.s['first'])
    catalog = admin.catalog()
    role = admin.role(data['role'], [catalog[READ]['id']] if personal else [])
    uid = admin.create(data['employee'], secrets.token_hex(24))
    permission = catalog[DIRECTORY]['id']
    path = f'{USERS}/{uid}/roles' if personal else f'{ROLES}/{role}/permissions'
    equal('初始关系', [], admin.call('GET', path))
    before = counts(lab)
    equal('初态未决', [], pending(lab))
    lab.note(phase='授权办理浏览器', actor=str(lab.s['first_id']), target=uid, role=role,
             baseline=before, proof='../../wp05/' + lab.shots.name)

    with ExitStack() as temporary:
        @contextmanager
        def restrict():
            temporary.enter_context(without_system_permission(lab, 'role:read'))
            rights = set(admin.call('GET', CONTEXT)['permissions'])
            equal('仅撤角色读取', True, {DIRECTORY, READ, 'user:role:manage'} <= rights and 'role:read' not in rights)
            admin.call('GET', ROLES + PAGE, expect=403)
            admin.call('GET', path)
            yield

        @contextmanager
        def restore():
            temporary.close()
            equal('原权恢复', True, 'role:read' in admin.call('GET', CONTEXT)['permissions'])
            yield

        payload = dict(case=case, admin=dict(username=LOGIN, password=lab.s['first']),
                       staff=dict(id=uid, username=data['employee']), role=role, name=data['role'],
                       permission=permission, proofPath=str(lab.work / 'pending.sha256'))
        try:
            browse(lab, web, lab.shots, payload, transition=(restrict, restore) if personal else None,
                   script='../../ops/verification/a22_browser')
        finally:
            window = lab.shots / 'window.json'
            if window.is_file():
                lab.note(window=json.loads(window.read_text()))

    lab.note(phase='按目标核对授权终态', images={p.name: digest(p) for p in lab.shots.glob('*.png')})
    equal('界面证据', True, case + '.png' in lab.record['images'])
    window_check(case, lab.record['window'])
    delta = [b - a for a, b in zip(before, counts(lab), strict=True)]
    active = pending(lab)
    unchanged = admin.call('GET', path) == []
    lab.note(delta=delta, active=len(active), unchanged=unchanged)
    equal('权限审计、确认、审计事件、登记及终态增量', [0, 0, 0, CASES[case], 0], delta)
    equal('目标关系仍为空', True, unchanged)
    equal('独占库活动项', CASES[case], len(active))
    if active:
        fields = active[0].split('\t')
        equal('未受理的原申请', [str(lab.s['first_id']), role, permission, 'BIND_PERMISSION', 'NONE', '1'], fields[:-1])
        # 临时摘要仅在本批私有目录传递，随资源回收。
        equal('同号', True, hashlib.sha256(fields[-1].encode()).hexdigest() == (lab.work / 'pending.sha256').read_text())
        lab.note(sameOperation=True)
