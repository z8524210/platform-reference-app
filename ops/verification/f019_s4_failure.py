"""S4 保护性失败。排队、借出、等待和中断都要在主库和过滤器两端核收，不用前端超时作结论。"""
from concurrent.futures import ThreadPoolExecutor
import os
import re
import time

import f019_cost_mixed as mixed
from f019_s4_facts import SEARCH, fixture, query
from f019_s4_lab import suite
from role02_cost import PREFERENCE
from t04_mysql import check
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, check_receipt, request
from wp05_reliability_cost import lock_metrics
from wp05_reliability_http import counts


def wait(lab, condition, count='1'):
    end = time.monotonic()+4
    while lab.query("SELECT COUNT(*) FROM performance_schema.threads WHERE "+condition) != count:
        check(time.monotonic() < end, '未观察到预定等待')
        time.sleep(.01)


def normal(reader, expected):
    ms, ok = query(reader, expected, 'exact', 1)
    check(ok == 'ok', '正常或恢复读取失败')
    return ms


def protect(lab, service, result):
    """同一回环终端四次独立慢读。每组持有 6 秒，核实 5 秒内已取消语句、解锁和归还。"""
    result.update(cases=[], observer=mixed.SHA)
    expected = fixture(lab, 'same', 21)
    ledger = counts(lab)
    scenarios = [
        ('reference_grant_operation', 'REFERENCE_STORAGE_FAILURE'),
        ('permission_role', 'PERMISSION_STORAGE_FAILURE'),
        ('reference_grant_operation', 'client_timeout'),
        ('user_account', 'AUTH_UNAVAILABLE'),
    ]
    with mixed.observe(lab, service/'server.jar') as (actors, fd), ThreadPoolExecutor(3) as pool:
        reader = actors[0]
        result['startup'] = normal(reader, expected)
        for table, target in scenarios:
            abort = target == 'client_timeout'
            holding = pool.submit(lab.query, f'LOCK TABLES {table} WRITE; DO SLEEP(6); UNLOCK TABLES', FRESH)
            wait(lab, "processlist_user='root' AND processlist_state='User sleep'")
            start = os.fstat(fd).st_size
            t = time.monotonic()
            read = pool.submit(request, reader, 'GET', SEARCH+'mode=exact&page=1', headers=PREFERENCE,
                               timeout=.40 if abort else 12, expect=503)
            wait(lab, "processlist_user='runtime' AND processlist_state LIKE 'Waiting for table%'")
            try:
                code = read.result()
            except TimeoutError:
                check(abort, '未计划的超时')
                code = 'client_timeout'
            elapsed = round(1000*(time.monotonic()-t), 3)
            while not any(event == b'released' for _, event, _, _ in mixed.LOCK.findall(os.pread(fd, 100000, start))):
                check(time.monotonic() < t+10, '服务端未释放')
                time.sleep(.01)
            released = not holding.done()
            stats = mixed.metrics(fd, start, 'R')
            active = connections(lab)
            check(active[1:] == (0, 0), '未归还活动连接或事务')
            holding.result()
            result['cases'].append(dict(table=table, abort=abort, code=code, clientMs=elapsed, releasedEarly=released,
                                        active=active, metrics=stats, recoveredMs=normal(reader, expected)))
            print(table, code, elapsed, round(stats['lockNs'][0][3]/1e6, 3), released, active, 'recovered', flush=True)
            check(code == target and released and elapsed < 5000 and stats['lockNs'][0][3] < 5e9,
                  '故障不可误报成功、超时或继续占锁')
            check(ledger == counts(lab), '读取产生写入')


def ordinary_reader(reader, expected):
    """未设置列表专有限时的原只读端点，用相同认证与目录调用稳定占用两层连接。"""
    page, ms = mixed.timed(request, reader, 'GET', OPS+'/recent?pageNumber=1', timeout=15)
    check(len(page) == 20, '旧端点未完整读到第一页')
    for item, (operation, action, subject, role) in zip(page, expected[:20], strict=True):
        target = dict(subjectId=subject, roleId=role, permissionId=None)
        check_receipt(dict(operationId=operation, action=action, target=target), item,
                      'CLOSED', 'NOT_EXECUTED', operation)
    return ms


def exhaust(lab, service, result):
    """五个未设查询限时的旧请求各占用认证与目录两层连接，再验证精确查询和连接恢复。"""
    result.update(cases=[], observer=mixed.SHA)
    expected = fixture(lab, 'same', 21)
    ledger = counts(lab)
    with mixed.observe(lab, service/'server.jar') as (actors, fd), ThreadPoolExecutor(12) as pool:
        reader = actors[0]
        result['startup'] = normal(reader, expected)
        result['priorStartup'] = ordinary_reader(reader, expected)
        for _ in range(2):
            check(connections(lab) == (10, 0, 0), '需满额空闲池')
            start = os.fstat(fd).st_size
            holding = pool.submit(lab.query, 'LOCK TABLES user_account WRITE; DO SLEEP(6); UNLOCK TABLES', FRESH)
            wait(lab, "processlist_user='root' AND processlist_state='User sleep'")
            readers = [pool.submit(ordinary_reader, reader, expected) for _ in range(5)]
            wait(lab, "processlist_user='runtime' AND processlist_state LIKE 'Waiting for table%'", '5')
            blocked = connections(lab)
            check(blocked[:2] == (10, 5), '需独立认证和目录两层连接')
            before = os.fstat(fd).st_size
            code, ms = mixed.timed(request, reader, 'GET', SEARCH+'mode=exact&page=1', headers=PREFERENCE, expect=503)
            released = not holding.done()
            holding.result()
            previous = [future.result() for future in readers]
            ordered = lock_metrics(fd, start, 6)
            check(all(w['mode'] == 'R' for w in ordered), '读写入口异常')
            current = ordered[-1]
            check(all(w['acquired'] < current['enter'] for w in ordered[:-1]), '先后不符')
            records = os.pread(fd, os.fstat(fd).st_size-before, before)
            waiting = len(re.findall(rb'host-pool timeout', records))
            check(connections(lab) == (10, 0, 0), '未归还活动连接或事务')
            result['cases'].append(dict(blocked=blocked, code=code, ms=ms, priorMs=previous, heldMs=current['heldMs'],
                                        releasedEarly=released, timeouts=waiting, recoveredMs=normal(reader, expected)))
            print(code, ms, current['heldMs'], released, blocked, 'timeouts', waiting, 'recovered', flush=True)
            check(code == 'AUTH_UNAVAILABLE' and released and ms < 5000 and waiting == 1, '连接耗尽未按期拒绝')
            check(ledger == counts(lab), '读取产生写入')


if __name__ == '__main__':
    suite({'slow': protect, 'pool': exhaust})
