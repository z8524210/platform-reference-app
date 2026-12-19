"""用人工入口的制品和新建合成库分别验证各场景。只接收场景名，不接受服务器、库或外部身份。"""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import traceback
from unittest.mock import patch

from t05 import grant
from ux_r3_manual import configure, manual as m
from wp05_reliability_browser import digest


def scope_audits(lab):
    return int(lab.query("""SELECT COUNT(*) FROM audit_event
        WHERE module_code='warehouse' AND action_code='scope.change' AND resource_type='user'
          AND result='SUCCESS'""", m.FRESH))


def check_ledger(lab, scene, original):
    """主库核对办理方向、终态与实际审计。除交接外，开局待办仍应未执行。"""
    final = m.counts(lab)
    active = int(lab.query('SELECT COUNT(active) FROM reference_grant_operation', m.FRESH))
    expected_active = int(scene != 'handoff')
    m.check(active == expected_active and final[3] == final[4] + active, '未决数或终态不符')
    terminal = lab.query("""
        SELECT r.action, t.result, r.confirmation_type
        FROM reference_grant_operation r
        JOIN reference_grant_operation t ON r.operation_id=t.operation_id AND t.slot='T'
        WHERE r.slot='R' ORDER BY r.row_seq""", m.FRESH).splitlines()
    m.check(len(terminal) == final[4], '原号终态配对不完整')
    rows = [line.split('\t') for line in terminal[original[4]:]]
    changed = [row for row in rows if row[1] in ('CHANGED', 'SAVED')]
    confirmed = sum(row[2] != 'NONE' for row in changed)
    m.check(final[1] - original[1] == confirmed, '确认记录增量不符')
    audits = {'identity': 0, 'layout': 0, 'offline': 0, 'continuity': 1, 'catalog': 4, 'handoff': 8, 'race': 2,
              'warehouse': 0}
    m.check(final[0] - original[0] == audits[scene], '权限审计增量不符')
    if scene == 'handoff':
        m.check(len(rows) == 8 and rows[0][:2] == ['BIND_PERMISSION', 'NOT_EXECUTED'],
                '原未决处置或交接笔数不符')
        m.check([row[0] for row in changed] == ['BIND_PERMISSION', 'ASSIGN_ROLE', 'ASSIGN_ROLE',
                'REVOKE_ROLE', 'ASSIGN_ROLE', 'REVOKE_ROLE', 'REVOKE_ROLE'], '交接动作不符')
    elif scene == 'catalog':
        m.check([row[:2] for row in rows] == [['BIND_PERMISSION', 'CHANGED'], ['UNBIND_PERMISSION', 'CHANGED']],
                '角色配置终态不符')
    elif scene in ('layout', 'identity', 'offline', 'warehouse'):
        m.check(not rows, '出现非预期的授权办理')
    elif scene == 'continuity':
        m.check([row[:2] for row in rows] == [['ASSIGN_ROLE', 'CHANGED']], '连办角色变更数量或结果不符')
    elif scene == 'race':
        m.check([row[:2] for row in rows] == [['ASSIGN_ROLE', 'NOT_EXECUTED'],
                ['ASSIGN_ROLE', 'CHANGED'], ['REVOKE_ROLE', 'CHANGED']],
                '重复或缺少授权变更')
    print('PASS 主库登记、终态、未决', final[3], final[4], active, '本次授权变更、确认、权限审计增量',
          len(changed), confirmed, final[0] - original[0])


def warehouse_sample(web, keys):
    """通过真实管理入口准备两页仓库。办理人可查看和建仓，仅能编辑第一页的一仓。"""
    admin = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
    account = dict(username='case.store', password=secrets.token_hex(24))
    uid = admin.create(account['username'], account['password'])
    catalog = admin.catalog()
    codes = ('warehouse:read', 'warehouse:create', 'warehouse:update')
    role = admin.role('store-operator', [catalog[code]['id'] for code in codes])
    m.check(admin.grant(f'{m.USERS}/{uid}/roles/{role}'), '仓库岗位分配失败')
    org = m.unit(admin, 'MIXED')['id']
    for n in range(21):
        admin.call('POST', m.WAREHOUSES, m.warehouse(f'MIX-{n:02}', org))
    first = admin.call('GET', m.WAREHOUSES + '?pageNumber=1&pageSize=20')
    m.check(first['totalItems'] == 23, '分页样本不全')
    grant(admin, uid, 'ALL', risk=True, write_mode='SPECIFIED', write_ids=[first['items'][2]['id']],
          creation=(False, True))
    admin.call('POST', '/api/auth/logout', expect=204)
    return account


def exercise(lab, scene):
    def review(web, keys, _local, _smoke, target):
        with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
            m.check(response.status == 200 and response.read() == (m.WEB / 'dist/index.html').read_bytes(),
                    '页面入口和制品不符')
        if scene == 'race':
            owner = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
            for i in range(22):
                owner.role(f'choice-{i:02d}', [])
            owner.call('POST', '/api/auth/logout', expect=204)
        operator = warehouse_sample(web, keys) if scene == 'warehouse' else None
        before = m.counts(lab)
        scopes = scope_audits(lab)
        output = m.APP / '.local/evidence/wp05' / ('ux-' + scene + '-' + secrets.token_hex(6))
        m.check(output.resolve() == output and not output.exists(), '批次路径不符')
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        print('场景', scene, '截图批次', output.name, '页面清单', digest(m.WEB / 'web.sha256'))
        audience = {role: dict(username=name, password=keys[name]) for role, name in m.ACCOUNTS.items()}
        audience['expected'] = target
        if operator:
            audience['operator'] = operator
        result = subprocess.run(['node', 'tests/ux-' + scene + '.mjs'], cwd=m.APP / 'web',
                                env={**os.environ, 'WP05_ORIGIN': web.origin, 'WP05_EVIDENCE': str(output)},
                                text=True, input=json.dumps(audience), timeout=300)
        m.check(result.returncode == 0, '浏览器未通过')
        check_ledger(lab, scene, before)
        scope_changes = scope_audits(lab) - scopes
        m.check(scope_changes == {'race': 2, 'handoff': 2, 'continuity': 1}.get(scene, 0), '仓库范围变更审计增量不符')
        print('PASS 仓库范围变更审计增量', scope_changes)
        m.check(m.inventory(m.WEB / 'dist') == m.manifest(m.WEB / 'web.sha256'), '浏览器运行期间页面制品发生变化')

    # 只替换人工等待环节，原 --check 独立执行并保留自己的只读核对条件。
    with patch.object(m, 'review', review):
        m.exercise(lab, m.passwords(True), False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', choices=('handoff', 'catalog', 'race', 'identity', 'layout', 'offline', 'continuity', 'warehouse'))
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    try:
        configure()
        m.preflight()
        with tempfile.TemporaryDirectory(prefix='ux-review-') as temp:
            lab = m.Lab(temp)
            try:
                exercise(lab, args.scene)
            finally:
                if lab.s.get('container'):
                    lab.assert_lab()
                    m.success(m.run(['docker', 'stop', lab.s['container']]), '回收本批独占数据库')
        print('PASS 服务连接和事务归零，本批环境已回收')
    except Exception as error:
        print('未完成', args.scene, type(error).__name__,
              [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.__traceback__)], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
