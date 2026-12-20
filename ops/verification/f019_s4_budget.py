"""S4 本机固定预算。A 同库交错，C 与 B 分组绝对值。保留全部预热和稳态，不丢弃超时。"""
from contextlib import ExitStack
from functools import partial
import math
from statistics import median

import f019_cost_sql as sql
from f019_org_cost import BASE, row_wait
from f019_s4_facts import BOUNDARIES, day, fixture, query
from f019_s4_lab import suite
import role02
from role02_cost import host, summarize
from t03_http import server
from t04_mysql import LOGIN, check
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_client import GrantBrowser
from wp05_reliability_http import counts

ROUNDS = 30
WARM = 4


def stats(samples):
    values = sorted(time_ms for time_ms, _ in samples)
    check(len(values) == ROUNDS, '主组样本不足')
    return dict(n=len(values), median=median(values), p95=values[math.ceil(.95*len(values))-1],
                maximum=max(values), errors=sum(reply != 'ok' for _, reply in samples))


def prepare(lab, result, kind, size):
    result.update(size=size, kind=kind, groups={}, shapes={}, misses=[], rounds=ROUNDS)
    return fixture(lab, kind, size) if size else []


def group(lab, result, clients, name, expected, mode, page, filters=None):
    """用相同的页和目录偏好调用。先完成冷读与预热，再对整个稳态窗口逐个请求计时。"""
    check(name not in result['groups'], '组名重复')
    paired = mode == 'a'
    check((len(clients) == 2) == paired, '新旧对照配置不符')
    names = list(clients)
    check(names == (['R03', 'S4'] if paired else ['S4']), '缺少实包或调用顺序不符')
    tests = {key: dict(warm=[], steady=[]) for key in names}
    report = result['groups'][name] = dict(mode=mode, page=page, visible=len(expected), clients=tests)
    ledger = counts(lab)
    waits = row_wait(lab)
    for index in range(WARM+ROUNDS):
        category = 'warm' if index < WARM else 'steady'
        if index == WARM:
            before = sql.snapshot(lab)
        for key in (names[::-1] if index % 2 else names):
            sample = query(clients[key], expected, mode, page, filters, bounded=key == 'S4')
            tests[key][category].append(sample)
    changes = sql.delta(before, sql.snapshot(lab), result['shapes'])
    kinds = summarize(changes, result['shapes'])
    report['combinedCost'] = changes
    report['rowWait'] = [b-a for a, b in zip(waits, row_wait(lab), strict=True)]
    check(counts(lab) == ledger and connections(lab)[1:] == (0, 0), '读后写入或未归还')
    check(report['rowWait'] == [0, 0], '出现行锁等待')
    for key in names:
        item = tests[key]
        totals = item['summary'] = stats(item['steady'])
        if totals['errors'] or any(r != 'ok' for _, r in item['warm']):
            result['misses'].append([name, key, 'response'])
        limit = 3000 if mode == 'exact' else 500
        if totals['p95'] > limit or (mode == 'exact' and totals['maximum'] >= 5000):
            result['misses'].append([name, key, 'budget'])
        print(name, key, totals, flush=True)
    if paired:
        change = tests['S4']['summary']['median'] / tests['R03']['summary']['median'] - 1
        report['regression'] = change
        if change > .2:
            result['misses'].append([name, 'S4', 'median'])
    # 一次页面最多一次投影。由夹具预读的可见页期望确定应取到的员工数。
    count = ROUNDS*len(names)
    nonempty = bool(expected[(page-1)*20:page*20])
    check(kinds['summaries'] == (count if nonempty else 0), '员工投影发生遗漏或多读')
    check(kinds['history'] >= count, '缺少实际流水读取')


def finish(result):
    check(not result['misses'], '保留超预算项，须归因复验')


def pair(lab, service, result, kind, size):
    """只为原快速查询对照同开两个只读进程。会话独立，轮流发请求，不并行改业务状态。"""
    rows = prepare(lab, result, kind, size)
    check(len(rows) == size, 'R03 对照需要全可见样本')
    with ExitStack() as stack:
        clients = {}
        for label, backend in [('R03', BASE), ('S4', service)]:
            web = stack.enter_context(server(lab, str(backend/'server.jar'), FRESH,
                                             PLATFORM_AUTH_ACCESS_TTL='20m', **role02.OPTIONS))
            clients[label] = GrantBrowser(web, LOGIN, lab.s['first'])
        check(clients['R03'].web.port != clients['S4'].web.port, '对照回环端口不独立')
        pages = min(50, (len(rows)+19)//20)
        for page in dict.fromkeys([1, max(1, (pages+1)//2), max(1, pages)]):
            group(lab, result, clients, 'page-'+str(page), rows, 'a', page)
        for client in clients.values():
            client.call('POST', '/api/auth/logout', expect=204)
    finish(result)


def standard(lab, service, result, kind, size):
    """先查全部留存，再查包含同一目标的筛选范围。空、折页及万笔末个开放页都不提前结束计数。"""
    rows = prepare(lab, result, kind, size)
    with host(lab, service, lab.s['first']) as client:
        ask = partial(group, lab, result, {'S4': client})
        pages = min(50, max(1, (len(rows)+19)//20))
        if kind == 'calendar':
            for i, n in enumerate(BOUNDARIES):
                key = 'cut-'+str(n)
                local = rows[:n]
                filters = {'from': day(i), 'action': 'REVOKE_ROLE'}
                ask(key, local, 'exact', min(50, max(1, (len(local)+19)//20)), filters)
                if n in (0, 1, 21, 1000, 10001):
                    for page in dict.fromkeys([1, min(50, max(1, (len(local)+19)//20))]):
                        ask(key+'-fast-'+str(page), local, 'fast', page, filters)
            return finish(result)
        if kind == 'sparse':
            for action in ('ASSIGN_ROLE', 'REVOKE_ROLE', 'ENABLE_ROLE'):
                matches = [row for row in rows if row[1] == action]
                for mode in ('fast', 'exact'):
                    for page in dict.fromkeys([1, min(50, max(1, (len(matches)+19)//20))]):
                        ask(action+'-'+mode+'-'+str(page), matches, mode, page, dict(action=action))
            return finish(result)
        filters = {'from': '1000-01-01', 'to': '9999-12-31', 'action': 'REVOKE_ROLE'}
        for page in dict.fromkeys([1, pages]):
            ask('full-'+str(page), rows, 'exact', page)
            ask('filtered-'+str(page), rows, 'exact', page, filters)
            ask('fast-'+str(page), rows, 'fast', page, filters)
        if pages > 3:
            ask('middle', rows, 'exact', (pages+1)//2)
    finish(result)


if __name__ == '__main__':
    cases = {}
    for kind, size in [('same', 0), ('same', 21), ('same', 1000), ('same', 10000), ('both', 1000), ('both', 10001),
                       ('calendar', 10001), ('sparse', 10001), ('dense', 10000), ('one', 10000),
                       ('all', 10000), ('cycle127', 10000), ('tail', 10000)]:
        name = kind+str(size)
        cases[name] = partial(standard, kind=kind, size=size)
        if kind in ('same', 'both'):
            cases['pair-'+name] = partial(pair, kind=kind, size=size)
    # 按本人实际积累量取整库样本。与筛选子集、超万笔存量、同人重复和每笔不同角色分开看。
    for size in (20, 100, 500, 1000, 10001):
        cases['distinct'+str(size)] = partial(standard, kind='distinct', size=size)
    for size in (999, 1001):
        cases['both'+str(size)] = partial(standard, kind='both', size=size)
    suite(cases)
