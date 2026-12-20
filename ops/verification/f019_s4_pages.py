"""独占合成库的全保留期统计、阅读上限、早期查证和停止。回执、登记键与身份只在本机内存核对。"""
import json
import math
import os
from pathlib import Path
import re
import secrets
import subprocess

from f019_s4_facts import fixture
from f019_s4_lab import suite
from f019_s4_manual import permission_sample, registrations
from f019_s4_versions import a, bundles, m
from f019_s4_window_recovery import move_boundary, pending_items, primary
import role02
from t04_mysql import check
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_client import check_receipt, lookup
from wp05_reliability_http import by_key

SCRIPT = Path(__file__).with_suffix('.mjs')
SHOTS = ('first', 'last', 'middle', 'filtered', 'narrow', 'landscape')
FILTERED = ('retained-first', 'filtered-30', 'older-ten', 'reset')
RESTORE = ('earlier', 'retained-second', 'clue-verified', 'retained-filtered', 'pending-first', 'pending-last',
           'expired-checked', 'expired-confirm', 'expired-closed', 'claimed-checked', 'claimed-confirm',
           'claimed-closed', 'pending-remaining', 'retained-return')


def pages(facts, *numbers):
    """先读完整事实，只将浏览器要核对的页传入子进程。"""
    return {i: facts[(i-1)*20:i*20] for i in numbers}


def restored(lab, owner, earlier, original, ledger, result):
    """核对原号、原登记键、主库剩余活动项及两次停止对应的真实终态，不能实际停用角色。"""
    for row, key, expected in original:
        terminal = lookup(owner, row)
        check_receipt(row, terminal, 'CLOSED', expected, row['operationId'])
        check(by_key(owner, key) == terminal, '原号与原登记键查证不一致')
    remaining = [item for item in earlier if all(item['receipt'] != row for row, _, _ in original)]
    primary(lab, remaining)
    stopped = lab.query("""SELECT LOWER(HEX(r.operation_id)),t.result FROM reference_grant_operation r
        JOIN reference_grant_operation t ON t.operation_id=r.operation_id AND t.slot='T'
        WHERE r.scope_id=0 AND r.actor_id=12344 AND r.slot='R' AND r.closed_at IS NOT NULL
          AND r.active IS NULL AND t.reason='STOP' AND t.actor_id=r.actor_id AND t.scope_id=r.scope_id
          AND t.action=r.action AND t.family=r.family AND t.key1=r.key1 AND t.key2=r.key2
          AND t.basis_hash IS NOT NULL ORDER BY t.result""", FRESH).splitlines()
    check([line.split('\t') for line in stopped] == [[row['operationId'], status] for row, _, status in original],
          '主库停止终态或原号不符')
    check(lab.query("""SELECT COUNT(*) FROM permission_role WHERE scope_id=0 AND enabled=1
        AND code LIKE 'window-%'""", FRESH) == '23', '停止后角色状态发生变化')
    after = m.counts(lab)
    check(len(remaining) == 21 and after == (*ledger[:4], ledger[4]+2), '存在额外写入、登记或审计变化')
    result.update(ledgerAfter=after, pendingAfter=len(remaining), notExecuted=1, sealed=1)


def observations(result, stats, layout_expected):
    """即使后续渲染或断言失败，也只保存已知请求类别和真实状态。0 表示未收到响应。"""
    http = stats['http']
    check(all(len(row) == 3 and type(row[0]) is int and row[0] >= 0
              and row[1] in {'history', 'search', 'result', 'active', 'seal', 'other'}
              and type(row[2]) is int and (row[2] == 0 or 100 <= row[2] <= 599) for row in http),
          '请求诊断记录错误')
    result.update(http=http)
    layout = stats['widths']
    check(len(layout) <= (len(SHOTS) if layout_expected else 0) and all(len(row) == 6 and row[0] == SHOTS[i] and
          all(type(n) is int for n in row[1:]) for i, row in enumerate(layout)), '布局记录错误')
    result.update(widths=layout)


def view(lab, service, result):
    restore = result['case'] == 'restore'
    filtered = result['case'] == 'filtered'
    layout = not (restore or filtered)
    shots = RESTORE if restore else FILTERED if filtered else SHOTS
    size = 10001 if result['case'] in ('deep', 'layout') else 1000
    current = bundles()['s4']
    script = a.digest(SCRIPT)
    facts = fixture(lab, 'both' if layout else 'same', size)
    check(len(facts) == size and all(row[1] == 'REVOKE_ROLE' for row in facts), '独立样本不全')
    batch = 'f019-s4-pages-' + secrets.token_hex(5)
    proof = role02.PROOF / batch
    proof.mkdir(mode=0o700)
    check(proof.resolve() == proof, '取证目录不可经过链接')
    browser = subprocess.check_output([os.environ['BROWSER_EXECUTABLE'], '--version'], text=True).strip()
    check(re.fullmatch(r'Google Chrome [0-9.]+', browser), '浏览器版本不符')
    args = dict(admin=dict(username=m.LOGIN, password=lab.s['first']), strict=result['case'] != 'layout')
    result.update(batch=batch, browser=browser, web=a.digest(current/'web.sha256'),
                  webInputs=a.digest(current/'inputs.sha256'), script=script)
    try:
        with m.preview_server(lab, service/'server.jar', current/'dist', lab.work/batch, **role02.OPTIONS) as (web, owner):
            if restore:
                earlier, unknown, interrupted = pending_items(lab, owner)
                expired = move_boundary(lab, owner, earlier, unknown)
                check(len(earlier) == 23 and earlier[-1]['receipt'] == expired
                      and earlier[1]['receipt'] == interrupted[0], '未决恢复样本缺失')
                primary(lab, earlier)
                original = [(expired, unknown[2], 'NOT_EXECUTED'), (interrupted[0], interrupted[1], 'SEALED')]
                retained = registrations(lab)
                check(retained[23:] == facts and [r[0] for r in retained[:23]] ==
                      [row['receipt']['operationId'] for row in earlier], '主库待核优先或已结次序不符')
                selected = [r for r in retained if r[1] == 'REVOKE_ROLE']
                check(selected == [retained[0], *facts], '待核员工未出现在解除角色首页')
                args.update(earlier=earlier, pages=pages(retained, 1, 2), selections=pages(selected, 1),
                            selectionSize=len(selected))
                size += len(earlier)
                result.update(pendingBefore=len(earlier), earlierShown=20, filteredTotal=len(selected))
                expected = [(1, 1), (2, 2), (4, 1), (5, 1), (15, 1)]
            elif filtered:
                retained = permission_sample(lab, owner)
                selected = [r for r in retained if r[1] == 'UNBIND_PERMISSION']
                check([r for r in retained if r[1] == 'REVOKE_ROLE'] == facts, '合成已结次序发生变化')
                args.update(filtered=True, pages=pages(retained, 1), selections=pages(selected, 1, 2),
                            selectionSize=len(selected))
                size += 60
                result.update(filteredTotal=len(selected), outsideFirst50=20)
                expected = [(1, 1), (2, 1), (3, 2), (4, 1)]
            else:
                check(facts == registrations(lab), '主库全量排序不符')
                args.update(pages=pages(facts, 1, 25, 50))
                expected = list(enumerate([1, 50, 25, 1, 1, 50, 1], 1))
            args.update(size=size)
            if not restore:
                owner.call('POST', '/api/auth/logout', expect=204)
            ledger = m.counts(lab)
            check(ledger[3:] == (size, size-23 if restore else size), '主库样本登记或终态不符')
            result.update(size=size, totalPages=(size+19)//20, accessiblePages=50, ledger=ledger)
            with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
                check(response.status == 200 and response.read() == (current/'dist/index.html').read_bytes(),
                      '没有取得对应页面')
            child = subprocess.run(['node', str(SCRIPT)], cwd=a.WEB, env=dict(
                os.environ, WP05_ORIGIN=web.origin, WP05_EVIDENCE=str(proof)), capture_output=True,
                input=json.dumps(args), text=True, timeout=175)
            stats = json.loads(child.stdout)
            observations(result, stats, layout)
            if child.returncode:
                result.update(step=int(stats['step']), line=int(stats['line']))
                raise RuntimeError('实包查询或布局未通过')
            readings = stats['rows']
            check(len(readings) == len(expected) and (not layout or len(stats['widths']) == len(SHOTS)) and all(
                len(row) == 5 and row[:2] == list(index) and all(math.isfinite(n) and n > 0 for n in row[2:])
                for index, row in zip(expected, readings, strict=True)),
                '浏览器样本不齐')
            if restore:
                restored(lab, owner, earlier, original, ledger, result)
                owner.call('POST', '/api/auth/logout', expect=204)
            else:
                check(m.counts(lab) == ledger, '读取期间存在写入')
            check(connections(lab)[1:] == (0, 0), '存在资源未还')
            result.update(readings=readings)
    finally:
        result.update(screenshots={p.name: a.digest(p) for p in sorted(proof.glob('*.png'))})
    check(sorted(result['screenshots']) == sorted(name + '.png' for name in shots)
          and current == bundles()['s4'] and a.digest(SCRIPT) == script, '截图或受控输入不符')


if __name__ == '__main__':
    suite({'layout': view, 'thousand': view, 'deep': view, 'filtered': view, 'restore': view})
