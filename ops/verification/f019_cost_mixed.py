"""独立的 S0a 诊断进程。读写顺序取自过滤器，借还取自封存 Hikari 指标观察器。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import os
import re
import subprocess
from threading import Barrier
import time
from unittest.mock import patch

import f019_cost_sql as sql
from t04_mysql import APP, check
from t04_r02 import CONTEXT, FRESH, ROLES, USERS
from t05 import governance_fixture
from ux_r3_history import old_records
from wp05_auth import DIRECTORY, context, person
from wp05_grant_cost import PATH, connections
from wp05_reliability_client import OPS, execution, preview, register, request
from wp05_reliability_cost import LOCK, host, lock_metrics
from wp05_reliability_http import complete, counts, finish


OBSERVER = APP.parent / '.local-archive/wp05/reliability-stage5-20261217-002/profile/host-observer.jar'
SHA = '13c49eace0629c13a698a6d1b67aed726e7012f88dfb428aef854ae1532038ca'
HISTORY = OPS + '/history'


@contextmanager
def observe(lab, jar):
    """只加载旧诊断的 Hikari 回调，不装字节码探针。启动器仍负责凭据扫描和子进程回收。"""
    check(OBSERVER.resolve() == OBSERVER and hashlib.sha256(OBSERVER.read_bytes()).hexdigest() == SHA,
          '诊断观察器不符')
    popen = subprocess.Popen

    def with_metrics(command, **opts):
        if command == [lab.java, '-jar', str(jar)]:
            command = [lab.java, '-Dloader.path=' + str(OBSERVER), '-cp', str(jar),
                       'org.springframework.boot.loader.launch.PropertiesLauncher']
        return popen(command, **opts)

    with patch.object(subprocess, 'Popen', with_metrics), host(lab, jar, FRESH) as (actors, fd):
        check(b'host-pool max=10' in os.pread(fd, os.fstat(fd).st_size, 0), '未收到连接池上限')
        yield actors, fd


def metrics(fd, offset, modes):
    locks = lock_metrics(fd, offset, len(modes))
    check(''.join(v['mode'] for v in locks) == modes, '需按实际进入顺序对应请求')
    body = os.pread(fd, os.fstat(fd).st_size - offset, offset)
    events = re.findall(rb'host-pool (acquire|release|timeout) ([-0-9 ]+)', body)
    active, peak, waiting, times = 0, 0, 0, []
    for event, row in events:
        _, current, elapsed, _, _, _, _, waiters = map(int, row.split())
        active += 1 if event == b'acquire' else -1
        check(event != b'timeout' and current == active and 0 <= active <= 10, '借还异常或超时')
        peak, waiting = max(peak, current), max(waiting, waiters)
        if event == b'acquire':
            times.append(elapsed)
    check(times and active == 0 and len(events) == 2 * len(times), '窗口末借还不平')
    start = locks[0]['enter']
    relative = [[v['mode'], v['enter'] - start, v['acquired'] - start, v['released'] - start] for v in locks]
    return dict(lockNs=relative, borrowed=len(times), peak=peak, waitersAtCallbacks=waiting,
                acquireMaxNs=max(times), acquireSumNs=sum(times))


def timed(fn, *args, **kwargs):
    start = time.perf_counter_ns()
    value = fn(*args, **kwargs)
    return value, round((time.perf_counter_ns() - start) / 1e6, 3)


def wait_for(fd, offset, mode, event):
    limit = time.monotonic() + 3
    while time.monotonic() < limit:
        if any(m == mode and e == event for _, e, _, m in LOCK.findall(os.pread(fd, 65536, offset))):
            return
        time.sleep(.0005)
    raise RuntimeError('未观测到过滤器事件')


def parallel_reads(lab, fd, history, result):
    """同一已登录身份对同一定位发起只读请求。主动加并发观察满额与恢复，不修改池或超时设置。"""
    ledger = counts(lab)
    result['parallelReads'] = []
    for n in (1, 5, 8, 1):
        barrier = Barrier(n, timeout=5)

        def read():
            barrier.wait()
            return timed(history)[1]

        with ThreadPoolExecutor(n) as pool:
            start = os.fstat(fd).st_size
            jobs = [pool.submit(read) for _ in range(n)]
            values = [job.result() for job in jobs]
        stats = metrics(fd, start, 'R' * n)
        check(ledger == counts(lab) and connections(lab)[1:] == (0, 0), '并发查询后核销失败')
        result['parallelReads'].append(dict(ms=values, **stats))
        print('并发读', n, '峰值', stats['peak'], '等待者采样峰值', stats['waitersAtCallbacks'], flush=True)


def batch(lab, client, fd, permission, result):
    """同人三笔分别登记和成功执行。逐笔核对业务结果。单列观察查询和三次权限刷新成本。"""
    paths = [f"{ROLES}/{client.role(f'group-{i}', [])}/permissions/{permission}" for i in range(3)]
    before = counts(lab)
    pending = []
    for path in paths:
        review = preview(client, path)
        check(review['kind'] == 'NONE', '普通确认不符')
        pending.append((path, review, register(client, review)))
    first = request(client, 'GET', HISTORY)
    check([item['receipt'] for item in first['items'][:3]] == [v[2]['receipt'] for v in pending[::-1]],
          '未按原号找回三笔未决')
    closed = []
    for path, review, envelope in pending:
        reply = request(client, *execution(path, review, envelope))
        closed.append(finish(client, review, envelope, 'CHANGED', reply))
    after = counts(lab)
    check(after == (before[0] + 3, *before[1:3], before[3] + 3, before[4] + 3), '三笔核销不平')
    result['batch'] = []
    expected = set(client.catalog())
    for key in ('history', 'accessContext', 'accessContext', 'accessContext'):
        snap = sql.snapshot(lab)
        start = os.fstat(fd).st_size
        if key == 'history':
            reply, ms = timed(request, client, 'GET', HISTORY)
            check([item['receipt'] for item in reply['items'][:3]] == closed[::-1], '三笔办结遗漏或错序')
        else:
            reply, ms = timed(client.call, 'GET', CONTEXT)
            check(set(reply['permissions']) == expected, '权限刷新不符')
        stats = metrics(fd, start, 'R')
        cost = sql.delta(snap, sql.snapshot(lab), result['shapes'])
        result['batch'].append(dict(case=key, ms=ms, cost=cost, **stats))
    check(counts(lab) == after and connections(lab)[1:] == (0, 0), '三笔复核后核销失败')
    print('三笔终态与权限刷新核对成功', flush=True)


def mixed(lab, jar, result):
    """真实授予和撤销，凭原员工令牌核实后到读。只测执行 POST/PUT/DELETE 段，准备请求在窗外。"""
    result['observer'] = SHA
    with observe(lab, jar) as (actors, fd), ThreadPoolExecutor(3) as pool:
        reader, writer, _ = actors
        permission = reader.catalog()[DIRECTORY]['id']
        role = reader.role('staff-directory', [])
        complete(reader, f'{ROLES}/{role}/permissions/{permission}', 'NONE')
        uid, employee, _ = person(reader.web, reader, 'qa.f019')
        context(employee, set())
        target = f'{USERS}/{uid}/roles/{role}'
        directory = f'{PATH}?userId={uid}&pageNumber=1&pageSize=20'
        batch(lab, reader, fd, permission, result)
        path = f"{ROLES}/{reader.role('mixed-seed', [])}/permissions/{permission}"
        rows = [complete(reader, path, 'NONE', i % 2 == 0) for i in range(21)]
        protected, _ = governance_fixture(lab, reader)
        old_records(lab, reader, protected, reader.role('hidden-mixed', []), True, volume=10000)
        anchor = complete(reader, path, 'NONE', False)

        def history():
            body = request(reader, 'GET', HISTORY, headers={'X-Grant-After': 'C' + anchor['operationId']})
            check(body['hasNext'] and [v['receipt'] for v in body['items']] == rows[:0:-1],
                  '保护区间后的可见序列不符')

        parallel_reads(lab, fd, history, result)
        ledger = counts(lab)
        for index in range(24):
            # 首次、三次预热和随后 20 轮。两种负载交替先后，授权后本轮即撤销。
            for concurrent in ((False, True) if index % 2 == 0 else (True, False)):
                for enable in (True, False):
                    review = preview(writer, target, enable)
                    check(review['kind'] == 'NONE', '仅目录授予或撤销不应含风险确认')
                    envelope = register(writer, review)
                    args = execution(target, review, envelope)
                    csrf = writer.call('GET', '/api/auth/csrf')['token']
                    start = os.fstat(fd).st_size
                    if concurrent:
                        first = pool.submit(timed, history)
                        wait_for(fd, start, b'R', b'acquired')
                    update = pool.submit(timed, request, writer, *args, csrf=csrf)
                    if concurrent:
                        wait_for(fd, start, b'W', b'enter')
                        last = pool.submit(timed, request, employee, 'GET', directory, expect=200 if enable else 403)
                    reply, write_ms = update.result()
                    item = dict(round=index, grant=enable, paired=concurrent, executionMs=write_ms)
                    if concurrent:
                        item['historyMs'] = first.result()[1]
                        directory_result, item['employeeMs'] = last.result()
                        if enable:
                            check(directory_result['totalItems'] == 1
                                  and [r['id'] for r in directory_result['items']] == [uid],
                                  '授予后的员工读取范围不符')
                    item.update(metrics(fd, start, 'RWR' if concurrent else 'W'))
                    if concurrent:
                        a, b, c = item['lockNs']
                        check(a[3] <= b[2] and b[3] <= c[2], '写未独占或后到读越过排队写')
                        item['overlap'] = b[1] < a[3] and c[1] < a[3]
                    finish(writer, review, envelope, 'CHANGED', reply)
                    context(employee, {DIRECTORY} if enable else set())
                    result['samples'].append(item)
            total = (index + 1) * 4
            check(counts(lab) == (ledger[0] + total, *ledger[1:3], ledger[3] + total, ledger[4] + total),
                  '审计、登记或终态与执行不符')
            check(connections(lab)[1:] == (0, 0), '未归还连接或事务')
            if index in (0, 3, 13, 23):
                print('读写对照完成轮数', index + 1, flush=True)
