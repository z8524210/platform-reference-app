"""精确统计中紧急收权和后到的真实访问。保留未重叠样本，不延长读锁凑数。"""
from concurrent.futures import ThreadPoolExecutor
import math
import os

import f019_cost_mixed as mixed
from f019_s4_facts import SEARCH, fixture
from f019_s4_lab import suite
from role02_cost import PREFERENCE
from t04_mysql import check
from wp05_auth import DIRECTORY
from wp05_grant_cost import connections
from wp05_reliability_client import request
from wp05_reliability_http import complete, counts


def p95(values):
    return sorted(values)[math.ceil(.95*len(values))-1]


def summary(samples):
    """进入主锁区间才计重叠。等待写和后到读各自按实际进入时点判格。"""
    result = {}
    for action, enabled in (('grant', True), ('revoke', False)):
        group = [item for item in samples if item['grant'] == enabled]
        writes = [item for item in group if item['overlap']]
        reads = [item for item in group if item['followingOverlap']]
        data = result[action] = dict(attempts=len(group), overlapping=len(writes), following=len(reads))
        if writes and reads:
            for category, events in (('read', group), ('waitMs', writes), ('ms', writes), ('followingMs', reads),
                                     ('heldMs', group)):
                values = [item[category] for item in events]
                data[category] = [p95(values), max(values)]
    return result


def overlap(lab, service, result, size):
    """同一办理人两个实际会话。第三个会话持有刚要改变资格的员工身份。"""
    result.update(size=size, samples=[], startup=[], observer=mixed.SHA)
    expected = fixture(lab, 'both', size)
    with mixed.observe(lab, service/'server.jar') as (actors, fd), ThreadPoolExecutor(6) as pool:
        reader, writer, _ = actors
        permission = reader.catalog()[DIRECTORY]['id']
        job = reader.role('staff-directory', [])
        complete(reader, f'{mixed.ROLES}/{job}/permissions/{permission}', 'NONE')
        uid, employee, _ = mixed.person(reader.web, reader, 'qa.f019x')
        target = f'{mixed.USERS}/{uid}/roles/{job}'
        directory = f'{mixed.PATH}?userId={uid}&pageNumber=1&pageSize=20'
        mixed.context(employee, set())
        ledger = counts(lab)
        check(ledger[3:] == (len(expected)+1, len(expected)+1), '基数错位')

        def history(pending, total):
            body = request(reader, 'GET', SEARCH+'mode=exact&page=1', headers={**PREFERENCE, 'X-Grant-View': 'retained'},
                           expect=(200, 503))
            if isinstance(body, str):
                return body
            check(body['items'][0]['receipt'] == pending and len(body['items']) == 20, '待核优先')
            check(body['view'] == 'retained' and body['total'] == str(total)
                  and body['totalPages'] == str((total+19)//20)
                  and body['hasNext'] and not body['outOfRange'], '统计错误')
            return 'ok'

        def issue(enable, total):
            review = mixed.preview(writer, target, enable)
            envelope = mixed.register(writer, review)
            args = mixed.execution(target, review, envelope)
            csrf = writer.call('GET', '/api/auth/csrf')['token']
            start = os.fstat(fd).st_size
            first = pool.submit(mixed.timed, history, envelope['receipt'], total)
            mixed.wait_for(fd, start, b'R', b'acquired')
            update = pool.submit(mixed.timed, request, writer, *args, csrf=csrf)
            mixed.wait_for(fd, start, b'W', b'enter')
            last = pool.submit(mixed.timed, request, employee, 'GET', directory, expect=200 if enable else 403)
            reply, ms = update.result()
            status, rd = first.result()
            observed, late = last.result()
            if enable:
                check(observed['totalItems'] == 1 and [r['id'] for r in observed['items']] == [uid],
                      '授予后可见范围不符')
            else:
                check(observed == 'PERMISSION_ACCESS_DENIED', '收权后禁止披露')
            item = dict(grant=enable, result=status, ms=ms, read=rd, followingMs=late,
                        **mixed.metrics(fd, start, 'RWR'))
            a, v, c = item['lockNs']
            check(a[3] <= v[2] <= v[3] <= c[2], '互斥时序')
            item.update(overlap=a[2] <= v[1] < a[3], followingOverlap=a[2] <= v[1] <= c[1] < a[3],
                        waitMs=(v[2]-v[1])/1e6, heldMs=(a[3]-a[2])/1e6)
            mixed.finish(writer, review, envelope, 'CHANGED', reply)
            mixed.context(employee, {DIRECTORY} if enable else set())
            return item

        for index in range(3+90):
            samples = result['startup'] if index < 3 else result['samples']
            for enable in (True, False):
                item = issue(enable, ledger[3]+index*2+2-int(enable))
                samples.append(item)
                print('READ-WRITE-READ', index, enable, item['result'], item['read'], item['overlap'],
                      round(item['waitMs'], 3), item['borrowed'], flush=True)
                check(item['result'] == 'ok', '重叠读取错误')
            n = (index+1)*2
            check(counts(lab) == (ledger[0]+n, *ledger[1:3], ledger[3]+n, ledger[4]+n), '终态与审计数量核对')
            check(connections(lab)[1:] == (0, 0), '在途连接')
            if index >= 3 and (index-2) % 30 == 0:
                totals = result['summary'] = summary(samples)
                if all(min(row['overlapping'], row['following']) >= 30 for row in totals.values()):
                    break
        else:
            raise RuntimeError('90 轮不足 30 次真实重叠')
        check(result['summary']['revoke']['waitMs'][0] <= 2000, '收权等待 P95 超过 2 秒')
        for group in result['summary'].values():
            check(group['read'][0] <= 3000 and group['read'][1] < 5000, '精确查询预算未满足')
            for category in ('ms', 'followingMs'):
                check(group[category][0] <= 5000 and group[category][1] < 8000, '伴随调用预算未满足')


if __name__ == '__main__':
    suite({str(n): (lambda lab, service, result, rows=n: overlap(lab, service, result, rows))
           for n in (1000, 10001)})
