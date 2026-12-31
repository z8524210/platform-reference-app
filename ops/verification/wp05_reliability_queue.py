"""受控顺序实验。仅使用 --queue 启动器的临时库和直接子进程，不归入自然重叠统计。"""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import time
from unittest.mock import patch

from t04_mysql import check
from t04_r02 import FRESH, ROLES
from wp05_auth import DIRECTORY, without_system_permission
from wp05_grant_cost import connections, parked_requests
from wp05_reliability_client import OPS, check_registration, lookup, preview, registration, request
from wp05_reliability_cost import LOCK, host, lock_metrics


def await_entry(fd, offset, sequence):
    """每发下一项前，检查本进程上一项已经到达过滤器。"""
    until = time.monotonic() + 4
    while time.monotonic() < until:
        rows = LOCK.findall(os.pread(fd, 100000, offset))
        entered = ''.join(mode.decode() for _, event, _, mode in rows if event == b'enter')
        if entered == sequence and sum(event == b'acquired' for _, event, _, _ in rows) == 1:
            return
        time.sleep(.02)
    raise RuntimeError('未建立指定的先后关系')


def inspect_order(fd, offset, order, lab):
    rows = lock_metrics(fd, offset, len(order))
    check(''.join(row['mode'] for row in rows) == order
          and all(row['inMain'] for row in rows[1:])
          and all(a['released'] <= b['acquired'] for a, b in zip(rows, rows[1:])), '等待或串行顺序不符')
    check(connections(lab)[1:] == (0, 0), '排队后未归还连接或事务')
    print('PASS 受控', order, '两项栈等待，等待毫秒', [r['waitMs'] for r in rows],
          '持锁毫秒', [r['heldMs'] for r in rows], '活动连接和事务归零')
    return rows


def exercise(lab, jar, stop, counts):
    """R07、R08。同人三次真实登录。用一张自有表短时阻塞主请求，不改应用超时或生产锁。"""
    lab.assert_lab()
    pids = []
    popen = subprocess.Popen

    def capture(command, *args, **kwargs):
        proc = popen(command, *args, **kwargs)
        if command == [lab.java, '-jar', str(jar)]:
            pids.append(str(proc.pid))
        return proc

    def query(sql):
        return lab.query(sql, FRESH)

    with patch.object(subprocess, 'Popen', capture), host(lab, jar, FRESH) as (actors, fd), ThreadPoolExecutor(4) as pool:
        check(len(pids) == 1 and not parked_requests(pids[0]), '需要本轮唯一空闲进程')
        first, second, third = actors
        role = ROLES + '/' + first.role('serial-order', [])
        path = role + '/permissions/' + first.catalog()[DIRECTORY]['id']
        before = counts(lab)
        review = preview(second, path)
        body = registration(review)
        csrf = second.call('GET', '/api/auth/csrf')['token']
        offset = os.fstat(fd).st_size
        holding = pool.submit(query, 'LOCK TABLES reference_permission_policy WRITE; DO SLEEP(7); UNLOCK TABLES')
        until = time.monotonic() + 3
        while query("SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='root' "
                    "AND PROCESSLIST_STATE='User sleep'") != '1':
            check(time.monotonic() < until, '等待临时库独占同步点超时')
        read = pool.submit(preview, first, path)
        await_entry(fd, offset, 'R')
        write = pool.submit(request, second, 'POST', OPS, body, csrf=csrf)
        await_entry(fd, offset, 'RW')
        last = pool.submit(request, third, 'GET', OPS + '/recent')
        await_entry(fd, offset, 'RWR')
        expected = {'ReadLock': 1, 'WriteLock': 1}
        check(parked_requests(pids[0]) == expected, '长读后缺少读写栈等待')
        holding.result()
        read.result()
        envelope = write.result()
        check_registration(review, body, envelope)
        pending = envelope['receipt']
        check(last.result() == [pending], '后排读未见前一登记')
        inspect_order(fd, offset, 'RWR', lab)
        closed = stop(second, pending)

        # 登记迟迟未返回时，另一会话查证上次结果，第三会话排队登记不同动作。
        review = preview(first, path)
        body = registration(review)
        other = registration(preview(third, role + '/status', False))
        csrf1, csrf3 = (actor.call('GET', '/api/auth/csrf')['token'] for actor in (first, third))
        query("CREATE TRIGGER wait_registration BEFORE INSERT ON reference_grant_operation "
              "FOR EACH ROW SET @pause_queue = IF(NEW.slot='R',SLEEP(14),0)")
        offset = os.fstat(fd).st_size
        write = pool.submit(request, first, 'POST', OPS, body, csrf=csrf1)
        await_entry(fd, offset, 'W')
        # 刻意阻塞登记期间，已认证的本人和运行状态都可读，登记查证仍必须排队。
        check(second.call('GET', '/api/auth/me')['userId'] == str(lab.s['first_id'])
              and second.call('GET', '/api/system/status')['status'] == 'UP'
              and not write.done(), '本人及状态查询不应等待治理写')
        print('PASS 治理写已获锁且未结束，本人身份和服务状态均按本次在线会话读取')
        read = pool.submit(lookup, second, closed)
        await_entry(fd, offset, 'WR')
        late = pool.submit(request, third, 'POST', OPS, other, expect=403, csrf=csrf3)
        await_entry(fd, offset, 'WRW')
        check(parked_requests(pids[0]) == expected, '长写后缺少查证与写入栈等待')
        with without_system_permission(lab, 'role:disable'):
            envelope = write.result()
            check_registration(review, body, envelope)
            check(read.result() == closed, '查证与已提交结果不符')
            late.result()
        rows = inspect_order(fd, offset, 'WRW', lab)
        check(rows[1]['waitMs'] > 10000 and rows[2]['waitMs'] > 10000, '没有形成十秒以上等待')
        query('DROP TRIGGER wait_registration')
        stop(first, envelope['receipt'])
        check(counts(lab) == (*before[:3], before[3]+2, before[4]+2), '排队后失权登记、业务变化或未决')
        print('PASS 长写后查证原终态，另一动作等待中失权，获锁后 403，零误登记，两笔均已停止')
