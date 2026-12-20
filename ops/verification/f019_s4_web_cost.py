"""F019 最终组合的 H 浏览器办理计量。调用方负责同批来源、独占窗口、新库和回收。"""
from collections import defaultdict
import csv
import json
import math
import os
from pathlib import Path
import statistics
import subprocess

import f019_s4_browser as ui
from t04_mysql import check
from t04_r02 import FRESH, ROLES
from wp05_auth import DIRECTORY, READ, UPDATE
from wp05_grant_cost import fixture
from wp05_reliability_browser import results
from wp05_reliability_http import counts

m, a = ui.m, ui.a
SUITE = Path(__file__).with_suffix('.mjs')
PREVIOUS = m.APP / 'docs/evidence/wp05/reliability-stage5/ui-stats.tsv'
# 每轮开始和结束时测试角色均启用、无权限。补单组时依法建立和还原其依赖，不重复计入目标指标。
ACTIONS = {
    'D': ('BIND_PERMISSION', 'NONE'), 'D-remove': ('UNBIND_PERMISSION', 'NONE'),
    'R': ('BIND_PERMISSION', 'TEXT'), 'role-off': ('DISABLE_ROLE', 'NONE'),
    'restore': ('ENABLE_ROLE', 'CHECK'), 'assign': ('ASSIGN_ROLE', 'CHECK'),
    'revoke': ('REVOKE_ROLE', 'NONE'), 'U': ('BIND_PERMISSION', 'TEXT'),
    'perm-off': ('DISABLE_PERMISSION', 'NONE'), 'perm-on': ('ENABLE_PERMISSION', 'CHECK'),
    'U-remove': ('UNBIND_PERMISSION', 'NONE'), 'R-remove': ('UNBIND_PERMISSION', 'NONE')
}
PAIRS = {
    'D': ('D', 'D-remove'), 'R': ('R', 'R-remove'), 'role': ('role-off', 'restore'),
    'staff': ('assign', 'revoke'), 'U': ('U', 'U-remove'), 'permission': ('perm-off', 'perm-on')
}
FIELDS = 'phase size id action kind iteration start preview input prepare register write confirm refresh usable end status'.split()
METRICS = ('preview', 'confirm', 'usable')


def plan(extra=None):
    """首批每组实办 5 次，触发补量后独立新库再做 25 次。每批另计首次和三次预热。"""
    check(extra is None or extra in PAIRS, '补量分组错误')
    prepare = [] if extra in (None, 'D', 'R') else ['R']
    if extra == 'permission':
        prepare.append('U')
    ids, rounds = (ACTIONS, 9) if extra is None else (PAIRS[extra], 29)
    items = [dict(id=key, iteration=0, phase='fixture') for key in prepare]
    for n in range(rounds):
        phase = 'cold' if n == 0 else 'warm' if n < 4 else 'sample'
        items.extend(dict(id=key, iteration=n, phase=phase) for key in ids)
    items.extend(dict(id=key + '-remove', iteration=0, phase='fixture') for key in reversed(prepare))
    return items


def record(line, out, size, current):
    """只接受固定字段的计量行。诊断限定步骤编号和脚本行号，回执原号和页面输入不落盘。"""
    item = json.loads(line)
    action, kind = ACTIONS[current['id']]
    expected = dict(current, size=size, action=action, kind=kind)
    check(all(item.get(k) == v for k, v in expected.items()), '计量与动作不符')
    if item.get('status') == 'failed':
        check(type(item.get('line')) is int and type(item.get('elapsed')) in (int, float)
              and math.isfinite(item['elapsed']) and item['elapsed'] >= 0, '故障统计格式不符')
        item = dict(expected, status='failed', line=item['line'], elapsed=item['elapsed'])
    else:
        check(set(item) == set(FIELDS) and item['status'] == 'ok', '计量字段不完整')
        check(all(type(item[k]) in (int, float) and math.isfinite(item[k]) and item[k] >= 0
                  for k in FIELDS[6:-1]), '计量值异常')
    out.write(json.dumps(item, ensure_ascii=False) + '\n')
    out.flush()
    return item


def verify(lab, admin, role, size):
    membership = lab.query(f"""SELECT a.id, a.status FROM user_account a
        JOIN permission_subject_role b ON b.subject_id=a.id
        WHERE b.role_id={role} ORDER BY a.id""", FRESH)
    expected = '\n'.join(f'{12343 + i}\t' + ('DISABLED' if i % 100 == 0 else 'NORMAL') for i in range(10, size+1, 10))
    path = ROLES + '/' + role
    check(membership == expected and admin.call('GET', path + '/permissions') == []
          and admin.call('GET', path)['enabled'] and admin.catalog()[UPDATE]['enabled'], '成员、绑定或启用状态不符')


def measure(lab, secret, service: Path, bundle: Path, proof: Path, size, *, extra=None):
    """复用 WP05R 主库、真实角色、目录、权限的同源浏览器全流程和逐笔实办对账。"""
    lab.assert_lab()
    check(lab.s['first_id'] == 12344 and counts(lab)[3:] == (0, 0), '需要本批独占新库')
    check(size in (1000, 10000) and proof.parent == ui.role.PROOF and proof.resolve() == proof
          and (proof.parent.stat().st_mode & 0o077) == 0, '规模或受限目录错误')
    plan_rows = plan(extra)
    jar = service / 'server.jar'
    check(jar.resolve() == jar and jar.is_file(), '服务包路径不安全')
    ui.verify_web(bundle)
    inputs = [jar, bundle/'inputs.sha256', bundle/'web.sha256', bundle/'dependencies.sha256',
              SUITE, Path(__file__), Path(ui.__file__), PREVIOUS]
    before = [a.digest(p) for p in inputs]
    proof.mkdir(mode=0o700)
    a.write_manifest(proof / 'inputs.sha256', {p.name: h for p, h in zip(inputs, before)})
    with m.preview_server(lab, jar, bundle/'dist', lab.work/proof.name, **ui.role.OPTIONS) as (server, admin):
        with m.build_opener(m.ProxyHandler({})).open(server.origin + '/', timeout=10) as response:
            check(response.status == 200 and response.read() == (bundle/'dist/index.html').read_bytes(),
                  '同源服务与页面不符')
        role = fixture(lab, FRESH, admin, size)
        verify(lab, admin, role, size)
        catalog = admin.catalog()
        params = dict(admin=dict(username=m.LOGIN, password=secret), size=size, role=role, steps=plan_rows,
                      staff=dict(id='12345', username='wp05-prototype'),
                      codes={key: catalog[key]['id'] for key in (DIRECTORY, READ, UPDATE)})
        initial = counts(lab)
        print('H 浏览器', proof.name, '账户、成员、停用、动作', size, size//10, size//100, len(plan_rows), flush=True)
        rows = []
        with (proof / 'samples.jsonl').open('x') as out:
            try:
                run = subprocess.run(['node', str(SUITE)], cwd=a.WEB, timeout=1800, text=True, input=json.dumps(params),
                                     env={**os.environ, 'WP05_ORIGIN': server.origin, 'WP05_EVIDENCE': str(proof)},
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                status, lines = run.returncode, run.stdout
            except subprocess.TimeoutExpired as error:
                status, lines = 124, (error.stdout or b'').decode('utf-8', errors='replace')
            for line in lines.splitlines():
                check(len(rows) < len(plan_rows), '出现额外计量')
                rows.append(record(line, out, size, plan_rows[len(rows)]))
        if status or len(rows) != len(plan_rows) or any(r['status'] != 'ok' for r in rows):
            print('未完成，退出码、已记录', status, len(rows), '主库计数', counts(lab), flush=True)
            raise RuntimeError('浏览器未完成，保留首批并复核')
        wanted = []
        for item in plan_rows:
            action, kind = ACTIONS[item['id']]
            wanted.append((action, kind, 'SAVED' if action.startswith(('ENABLE', 'DISABLE')) else 'CHANGED'))
        results(lab, initial, wanted)
        verify(lab, admin, role, size)
        print('PASS 主库动作、确认流水、权限审计、全体成员及状态与复原结果', flush=True)
    check(m.connections(lab) == (0, 0, 0), '浏览器结束后仍有连接、锁或事务')
    check([a.digest(p) for p in inputs] == before, '计量期间输入变化')
    ui.verify_web(bundle)
    check(all(r['preview'] < 8000 and r['confirm'] < 8000 for r in rows), '预览或确认达到 8 秒限值')
    return rows


def statistics_for(rows, previous=PREVIOUS):
    """同一组合原批、补批合并后再判。只有 5 条不计算 p95，按原 H 制品中位标出复核格。"""
    with previous.open(encoding='utf-8') as baseline:
        prior = {(int(r['size']), r['path'], r['metric']): float(r['p50'])
                 for r in csv.DictReader(baseline, delimiter='\t')}
    values = defaultdict(list)
    for item in rows:
        check(item['status'] == 'ok', '失败批不能仅统计成功样本')
        if item['phase'] == 'sample':
            for metric in METRICS:
                values[item['size'], item['id'], metric].append(item[metric])
    output = []
    for key, series in sorted(values.items()):
        size, path, metric = key
        n = len(series)
        median, maximum = statistics.median(series), max(series)
        p95 = sorted(series)[math.ceil(n * .95) - 1] if n >= 30 else None
        tail = maximum > median * 2
        change = median / prior[key] - 1
        pair = next(label for label, ids in PAIRS.items() if path in ids)
        output.append(dict(size=size, path=path, metric=metric, n=n, p50=round(median, 3), p95=p95, max=maximum,
                           longTail=tail, previousP50=prior[key], changePct=round(change * 100, 3),
                           extend=pair if n < 30 and (tail or median > prior[key] * 1.2) else None))
    return output
