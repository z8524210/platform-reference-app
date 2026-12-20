"""S4 沿用旧实包场景。由原入口负责新装和独立逐项断言，用本轮实包和本轮隔离目录。"""
from contextlib import redirect_stdout
import io
import json
from statistics import median
from unittest.mock import patch

import f019_cost_sql as sql
from f019_cost import history
from f019_org_cost import MANUAL
from f019_s4_lab import suite
from role02_cost import summarize
from t04_mysql import check
from t04_r02 import FRESH
import ux_r3_cost as old
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, request, check_receipt
from wp05_reliability_http import counts
from f019_cost_mixed import timed


def original(lab, service, result):
    check(service == MANUAL.BACKEND and result['case'] in ('history', 'protected'), '非本次验证范围')
    result.update(samples=[], shapes={})
    history(lab, MANUAL, result['case'], result)
    if result['case'] == 'history':
        pages = [s for s in result['samples'] if s['case'].startswith('deep')]
        check([item['page'] for item in pages] == [6, 251, 501, 505], '深页样本遗漏')
        for item in pages:
            check(len(item['steadyMs']) == 20 and item['cost']['byKind']['history'] == 40
                  and 0 < item['perRequest']['historyExamined'] * 20 <= 880, '原续页定位成本不符')


def read_cost(lab, result, read, page):
    """原四次冷读及预热、20 次稳态。另测单次，防止少读、多读或检查行异常被平均数掩盖。"""
    check(old.ROUNDS == 20, '原样本轮数不符')
    ledger = counts(lab)
    warm = [read() for _ in range(4)]
    before = sql.snapshot(lab)
    samples = [read() for _ in range(20)]
    cost = sql.delta(before, sql.snapshot(lab), result['shapes'])
    shapes = result['shapes']
    kinds = summarize(cost, shapes)
    check(not kinds['writes'] and not kinds['summaries'], '不应写入或补查目录')
    # history 类保留原始合计。只分解实际命中顺位证明的语句，不按固定数字倒扣。
    def parts(metrics):
        edge, rows = [], []
        # performance_schema 把列名 active 当作关键字，标准摘要是 ACTIVE。只识别实测的完整语句。
        prefix = ('SELECT ACTIVE , `created_at` , `row_seq` FROM `reference_grant_operation` '
                  'WHERE `scope_id` = ? AND `actor_id` = ? AND `slot` = ? '
                  'ORDER BY ACTIVE DESC , `created_at` DESC , `row_seq` DESC LIMIT ? OFFSET ?')
        for key, values in metrics['statements'].items():
            kind, shape = shapes[key]
            if kind == 'history':
                target = edge if shape == prefix else rows
                target.append(values)
        check(len(edge) == 1, '顺位证明 SQL 不唯一')
        return edge[0], [sum(col) for col in zip(*rows, strict=True)]

    bound, seek = parts(cost)
    fields = dict(page=page, warmMs=warm, steadyMs=samples, medianMs=median(samples),
                  p95Ms=sorted(samples)[18], maxMs=max(samples), cost=cost, edge=bound, seek=seek)
    result['samples'].append(fields)
    check(bound[0] == bound[2] == 20 and 0 < bound[1] <= 980*20, '定界检查行或数量不符')
    # 每一轮各自从独占库的摘要取差，诊断读数不混入稳态计时。
    single = fields['single'] = []
    before = sql.snapshot(lab)
    for _ in range(20):
        read()
        after = sql.snapshot(lab)
        window, detail = parts(sql.delta(before, after, shapes))
        single.append([window, detail])
        check(window[0] == window[2] == 1 and 0 < window[1] <= 980, '单次顺位证明未受限')
        before = after
    check(counts(lab) == ledger and connections(lab)[1:] == (0, 0), '读后写入或未归还')
    check(kinds['history'] == bound[0]+seek[0], '合计与分项不符')
    if page > 1:
        check(seek[0] == 40 and 0 < seek[1] <= 880, '原定位和续读超过限制')
        check(all(detail[0] == 2 and 0 < detail[1] <= 44 for _, detail in single), '单次定位异常')
    fields['combined'] = [sum(v) for v in zip(bound, seek, strict=True)]
    fields['originalTotalWithinLimit'] = kinds['history'] == 40 and 0 < fields['combined'][1] <= 880
    print('READ', page, 'seek', seek[:2], 'window', bound[:2], 'combined', fields['combined'][:2],
          'median', fields['medianMs'], 'max', fields['maxMs'], flush=True)


def at_depth(lab, admin, result, previous_page):
    """原表样本及深度。超过 50 页拒绝定位，准确计数，第 50 页不可误报末页。"""
    rows = [s.split('\t') for s in lab.query("""SELECT LOWER(HEX(operation_id)),action,key1,key2
        FROM reference_grant_operation WHERE slot='R' AND actor_id=12344 AND scope_id=0
        ORDER BY created_at DESC,row_seq DESC""", FRESH).splitlines()]
    check(len(rows) == 10081, '样本总数不符')
    page = {6: 6, 251: 25, 501: 49, 505: 50}[previous_page]
    if previous_page > 50:
        outside = rows[(previous_page-1)*20-1][0]
        check(request(admin, 'GET', OPS+'/history', headers={'X-Grant-After': 'C'+outside}, expect=409)
              == 'REFERENCE_GRANT_CHANGED', '原深页定位未失效')
        exact = request(admin, 'GET', OPS+'/search?mode=exact&page='+str(previous_page),
                        headers={'X-Grant-View': 'retained'})
        check(exact == dict(mode='exact', page=str(previous_page), view='retained', items=[], hasNext=False,
                            total='10081', totalPages='505', outOfRange=True), '原范围外页号意外披露')
        result['oldPages'].append(previous_page)
    offset = (page-1)*20
    headers = {'X-Grant-After': 'C'+rows[offset-1][0]}
    expected = rows[offset:offset+20]
    check(len(expected) == 20 and all(row[1] == 'UNBIND_PERMISSION' for row in expected), '同刻夹具不符')

    def read():
        body, ms = timed(request, admin, 'GET', OPS+'/history', headers=headers, timeout=15)
        check(set(body) == {'items', 'hasNext'} and body['hasNext'] is True, '旧响应或末页不符')
        for item, (op, action, role, permission) in zip(body['items'], expected, strict=True):
            fields = {'roleName', 'roleCode', 'permissionName', 'permissionCode'}
            check(set(item) == fields | {'receipt'} and all(item[k] is None for k in fields), '深页旧快照不符')
            target = dict(subjectId=None, roleId=role, permissionId=permission)
            check_receipt(dict(target=target, action=action), item['receipt'], 'CLOSED', 'NOT_EXECUTED', op)
        return ms

    read_cost(lab, result, read, page)


def window(lab, service, result):
    """同一真实初始化流程。短组仍调用原断言，改口径的样本保留整表数据、原锚与原始成本。"""
    check(service == MANUAL.BACKEND and result['case'] == 'seek', '来源错误')
    result.update(samples=[], shapes={}, short=[], oldPages=[])
    measure = old.measure

    def observe(source, admin, previous, case, page=1, **options):
        check(source is lab and not previous, '本轮仅验现版本')
        if options.get('deep'):
            at_depth(lab, admin, result, page)
        else:
            with redirect_stdout(io.StringIO()) as output:
                measure(source, admin, previous, case, page, **options)
            result['short'].append(json.loads(output.getvalue()))

    with patch.object(old, 'measure', observe):
        old.exercise(lab, MANUAL, False, None)
    check([s['page'] for s in result['samples']] == [6, 25, 49, 50], '覆盖缺失')
    check(result['oldPages'] == [251, 501, 505] and len(result['short']) == 10, '原样本遗漏')


if __name__ == '__main__':
    suite({'history': original, 'protected': original, 'seek': window}, fresh=False)
