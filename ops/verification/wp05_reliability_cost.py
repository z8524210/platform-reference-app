"""WP05 修正第三阶段 H 诊断。每次新建两个样本库，区分单主与伴随。禁止用于外部环境。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import subprocess
import tempfile
import time
from unittest.mock import patch

import t04_mysql
from t03_http import server
from t04_mysql import DB, LOGIN, Lab, check, run, success
from t04_r02 import Browser, FRESH, ROLES
from t05 import deploy
from wp05_grant_cost import PATH, PRODUCTS, ROW, connections, fixture, milliseconds, request


def emit(**record):
    print(json.dumps(record, sort_keys=True, ensure_ascii=False), flush=True)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def launch(lab):
    """只在新容器上限定资源，禁用语句原文。保留规范摘要供事务内的核验批次对照。"""
    def limited(command, **kwargs):
        if command[:2] == ['docker', 'run']:
            command = command[:2] + ['--cpus=2', '--memory=2g'] + command[2:] + [
                '--performance-schema-max-sql-text-length=0',
                '--performance-schema-events-statements-history-long-size=4096']
        return run(command, **kwargs)

    with patch.object(t04_mysql, 'run', limited):
        lab.start_lab('+08:00')
    lab.assert_lab()
    details = success(run(['docker', 'inspect', '--format',
                           '{{.Image}} {{.HostConfig.NanoCpus}} {{.HostConfig.Memory}}',
                           lab.s['container']]), '核对 MySQL 配额')
    image, cores, memory = details.split()
    check((int(cores), int(memory)) == (2_000_000_000, 2**31), '库配额不符')
    check(lab.query("SELECT @@performance_schema_max_sql_text_length") == '0', '必须停用 SQL 原文')
    emit(image=image, cpus=2, memory=int(memory), db=lab.query('SELECT VERSION()'), tz='+08:00')


LOCK = re.compile(rb'grant-lock id=(\d+) event=(enter|acquired|released) t=(-?\d+) mode=([RW])')


@contextmanager
def host(lab, jar, db):
    """沿用原启动和秘密扫描。用 pread 取独占进程日志中的固定数字，不改变共享文件偏移。"""
    for name in ('second', 'changed', 'reset'):
        lab.s.setdefault(name, secrets.token_hex(20))
    logs = []
    popen = subprocess.Popen

    def record(args, **kwargs):
        if args == [lab.java, '-jar', str(jar)]:
            logs.append(kwargs['stdout'].fileno())
        return popen(args, **kwargs)

    settings = {'JAVA_TOOL_OPTIONS': '-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                'SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE': '10',
                'PLATFORM_AUTH_ACCESS_TTL': '20m',
                'SPRING_APPLICATION_JSON': json.dumps({'logging.level.com.platform.reference.iam.auth.ManagementRequestFilter': 'DEBUG'})}
    with patch.object(subprocess, 'Popen', record), server(lab, str(jar), db, **settings) as web:
        check(len(logs) == 1, '诊断 JVM 应唯一')
        actors = [Browser(web, LOGIN, lab.s['first']) for _ in range(3)]
        yield actors, logs[0]


def classify(digest):
    """只看主库归一化形状。分开操作者单读、成员三列批读、反查和原写锁内成员事实。"""
    sql = re.sub(r'[`\s]', '', digest.lower())
    if sql.startswith('select'):
        if 'fromuser_account' in sql:
            if sql.startswith('selectid,status,eligibility_versionfrom'):
                return 'userBatch' if 'whereidin' in sql else 'eligibility'
            if 'orderbyid' in sql and 'limit' in sql:
                return 'directory' if sql.startswith('selectid,username,nickname,statusfrom') else 'page'
            return 'userOther'
        if sql.startswith('selectidfrompermission_rolewhere') and 'code=' in sql and 'forupdate' in sql:
            return 'guardCode'
        if sql.startswith('selectsubject_idfrompermission_subject_rolewhere') and 'forupdate' in sql:
            return 'guardBatch' if 'subject_idin' in sql else 'members'
        if sql.startswith('selectr.id,b.subject_idfrompermission_roler') and 'joinpermission_subject_roleb' in sql:
            return 'p3'
        if sql.startswith('selectb.scope_id,b.subject_id,b.role_id,') and 'frompermission_subject_roleb' in sql:
            return 'p1'
        if sql.startswith('selectidfrompermission_rolewhere') and 'andidin' in sql:
            return 'p2Roles'
        if sql.startswith('selectb.scope_id,b.role_id,b.permission_id,') and 'frompermission_role_permissionb' in sql:
            return 'p2'
        if 'frompermission_subject_rolesjoinpermission_roler' in sql and 'orderbyr.id' in sql:
            return 'memberRoles'
        if 'frompermission_role_permissionbjoinpermission_definitionp' in sql:
            return 'permissions'
        if 'fromreference_permission_policy' in sql:
            return 'policy'
        if sql.startswith('selectu.subject_id,s.subject_id,') and 'joinreference_warehouse_scope' in sql:
            return 'scopeBatch'
        # 当前办理先固定本人版本，再在独立语句核范围。保留旧单读和批读的统计口径。
        if sql.startswith('selectcoalesce((selectversionfromreference_warehouse_scopewhere'):
            return 'scopeVersion'
        if sql.startswith('selectsubject_idfromreference_warehouse_scopewhere') and 'forshare' in sql:
            return 'scopeLock'
        if 'joinreference_warehouse_scope_item' in sql or (
                'fromreference_warehouse_scope_item' in sql and 'joinreference_warehouse_scopeson' in sql):
            return 'scopeRevision'
        if 'frompermission_write_lock' in sql:
            return 'writeLock'
        return 'other'
    if sql.startswith('insertintopermission_audit'):
        return 'audit'
    if sql.startswith('insertintopermission_role_permission'):
        return 'bind'
    return 'dml'


def digest_snapshot(lab, db):
    """只汇总该独占库。采集任务本身不用业务库，无外部流量。"""
    check(db in (DB, FRESH), '未知库')
    rows = lab.query(f"""SELECT DIGEST_TEXT, COUNT_STAR, SUM_ROWS_SENT, SUM_TIMER_WAIT
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME='{db}' AND DIGEST_TEXT REGEXP '^(SELECT|INSERT|UPDATE|DELETE) '""")
    values = [Counter(), Counter(), Counter()]
    for line in rows.splitlines():
        digest, *counters = line.split('\t')
        key = classify(digest)
        for field, count in zip(values, counters, strict=True):
            field[key] += int(count)
    return values


def fact_trace(lab, db):
    """找本次主事务的三个角色查找，按语句次序划分受影响主体批。历史表没有 SQL 原文。"""
    rows = lab.query(f"""SELECT e.THREAD_ID, e.EVENT_ID, e.NESTING_EVENT_ID, e.DIGEST_TEXT, e.ROWS_SENT
        FROM performance_schema.events_statements_history_long e JOIN performance_schema.threads t
          ON e.THREAD_ID=t.THREAD_ID
        WHERE e.CURRENT_SCHEMA='{db}' AND t.PROCESSLIST_USER='runtime' AND e.DIGEST_TEXT IS NOT NULL
        ORDER BY e.TIMER_START,e.THREAD_ID,e.EVENT_ID""")
    phases = []
    sources = []
    order = []
    for line in rows.splitlines():
        thread, event, txn, digest, count = line.split('\t')
        key = classify(digest)
        if key in ('guardCode', 'guardBatch', 'writeLock', 'members', 'bind', 'audit'):
            sources.append((key, int(thread), int(event), None if txn == 'NULL' else int(txn)))
            if key == 'guardCode':
                phases.append(0)
                check(count == '1', '未找到保护角色')
            if key == 'guardBatch':
                check(phases and count == '0', '普通成员不应命中系统保护')
                phases[-1] += 1
            else:
                order.append([key, int(count)])
    # 首条锁语句可能自身开启了事务，因而它的父事件为空。用单独的事务历史核对，
    # 要求全部语句属于同一物理连接、同一次已提交事务。启动语句可为事务的父事件。
    threads = {item[1] for item in sources}
    txns = {item[3] for item in sources if item[3] is not None}
    check(len(threads) == 1 and len(txns) == 1, '未命中单一写入连接及事务')
    thread, txn = next(iter(threads)), next(iter(txns))
    facts = lab.query(f"""SELECT NESTING_EVENT_ID, END_EVENT_ID, STATE, ACCESS_MODE, ISOLATION_LEVEL
        FROM performance_schema.events_transactions_history_long
        WHERE THREAD_ID={thread} AND EVENT_ID={txn}""").split('\t')
    check(len(facts) == 5 and facts[2:4] == ['COMMITTED', 'READ WRITE'], '未核实业务事务提交')
    check(all(parent == txn and event < int(facts[1]) or
              key == 'writeLock' and str(event) == facts[0] and parent is None
              for key, _, event, parent in sources), '写锁或审计未与角色核验同事务')
    return dict(phases=phases, order=order, sourceCount=len(threads), thread=thread, transaction=txn,
                transactionFacts=facts, queryEvents=sources)


def lock_metrics(fd, start, expected):
    deadline = time.monotonic() + 2
    while True:
        rows = LOCK.findall(os.pread(fd, 1_000_000, start))
        if len(rows) >= expected * 3 or time.monotonic() > deadline:
            break
        time.sleep(.002)
    events = {}
    for key, event, stamp, mode in rows:
        events.setdefault(int(key), {'mode': mode.decode()})[event.decode()] = int(stamp)
    check(len(rows) == expected * 3 and len(events) == expected, f'协调事件不完整 events={len(rows)}')
    ordered = sorted(events.values(), key=lambda e: e['enter'])
    first = ordered[0]
    for item in ordered:
        check(item['enter'] <= item['acquired'] <= item['released'], '协调事件乱序')
        item.update(waitMs=round((item['acquired'] - item['enter']) / 1e6, 3),
                    heldMs=round((item['released'] - item['acquired']) / 1e6, 3),
                    inMain=first['acquired'] <= item['enter'] < first['released'])
    return ordered


def timed(lab, db, fd, actors, label, action, *, pair=False, trace=False):
    """伴随窗口由实际获锁事件触发。未重叠和先到均保留，不用按客户端时钟推断的重叠代替。"""
    _, reader, writer = actors
    if pair:
        read = request(reader, 'GET', PATH + '?userId=12345&pageNumber=1&pageSize=20')
        change = request(writer, 'POST', PRODUCTS, {'name': '测试', 'code': label, 'unit': '个'})
    if trace:
        lab.query('TRUNCATE TABLE performance_schema.events_statements_history_long')
    before = digest_snapshot(lab, db)
    samples = [connections(lab)]
    start = os.fstat(fd).st_size
    with ThreadPoolExecutor(max_workers=3) as pool:
        future = pool.submit(action)
        if pair:
            while not future.done() and b'event=acquired ' not in os.pread(fd, 16384, start):
                time.sleep(.0005)
            other_read = pool.submit(read)
            other_write = pool.submit(change)
        while not future.done():
            samples.append(connections(lab))
            time.sleep(.05)
        main = future.result()
        if pair:
            page, product = other_read.result(), other_write.result()
    after = digest_snapshot(lab, db)
    samples.append(connections(lab))
    check(samples[-1][1:] == (0, 0), '结束后存在运行中的 SQL 或事务')
    calls, rows, cost = [end - begin for begin, end in zip(before, after)]
    metrics = dict(label=label, paired=pair, calls=dict(calls), rows=dict(rows),
                   sqlMs={k: round(v / 1e9, 3) for k, v in cost.items()},
                   peak=list(map(max, zip(*samples))), idle=samples[-1], samples=len(samples),
                   start=main[1], stop=main[2], mainMs=milliseconds(main[2] - main[1]))
    if trace:
        metrics.update(fact_trace(lab, db))
    if pair:
        check(page[0]['totalItems'] == len(page[0]['items']) == 1 and set(page[0]['items'][0]) == ROW
              and page[0]['items'][0]['id'] == '12345', '伴随目录应精确命中非成员')
        check(lab.query(f"SELECT id FROM reference_product WHERE code='{label}'", db) == product[0]['id'],
              '伴随写入未唯一落库')
        metrics.update(readMs=milliseconds(page[2] - page[1]), writeMs=milliseconds(product[2] - product[1]),
                       readStartMs=milliseconds(page[1] - main[1]), writeStartMs=milliseconds(product[1] - main[1]))
    emit(**metrics)
    locks = lock_metrics(fd, start, 3 if pair else 1)
    emit(window=label, locks=locks)
    return main[0], metrics


def experiment(lab, args, db, size):
    with host(lab, args.jar, db) as (actors, fd):
        admin = actors[0]
        rid = fixture(lab, db, admin, size)
        catalog = admin.catalog()
        item = catalog['user:directory:read']
        check(not item['sensitive'] and item['id'].isdecimal(), 'D 不是普通权限')
        role = f'{ROLES}/{rid}'
        path = role + '/permissions/' + item['id']
        members = size // 10
        actual = lab.query(f"""SELECT s.subject_id,a.status FROM permission_subject_role s
                JOIN user_account a ON a.id=s.subject_id WHERE s.role_id={rid} ORDER BY s.subject_id""", db)
        expected = [str(12343 + i) + '\t' + ('DISABLED' if i % 100 == 0 else 'NORMAL')
                    for i in range(10, size + 1, 10)]
        check(actual.splitlines() == expected, '成员配置不符')
        emit(users=size, members=members, disabled=members // 10, seed=hashlib.sha256(actual.encode()).hexdigest())
        for pair in (False, True):
            code = 'PAIR' if pair else 'SOLO'
            check(admin.call('GET', role + '/permissions') == [], '起始角色不为空')
            audits = int(lab.query('SELECT COUNT(*) FROM permission_audit', db))
            preview, get = timed(lab, db, fd, actors, code + '-GET', request(admin, 'GET', path + '/impact'), pair=pair)
            check(preview['kind'] == 'NONE' and preview['accounts'] == preview['effective'] == 0
                  and not get['calls'].get('page'), 'D 预览不应扫描')
            check(int(lab.query('SELECT COUNT(*) FROM permission_audit', db)) == audits, '预览发生副作用')
            guarded = args.version == '3.1'
            result, put = timed(lab, db, fd, actors, code + '-PUT', request(admin, 'PUT', path),
                                pair=pair, trace=guarded)
            check(result is True and [p['code'] for p in admin.call('GET', role + '/permissions')]
                  == ['user:directory:read'], '绑定终态错误')
            check(int(lab.query('SELECT COUNT(*) FROM permission_audit', db)) == audits + 1
                  and lab.query('SELECT COUNT(*) FROM reference_grant_confirmation', db) == '0',
                  '普通授权审计或确认次数错误')
            calls = Counter(put['calls'])
            check(not calls['page'] and put['rows'].get('members') == members, '真实受影响主体不完整')
            if guarded:
                check(put['phases'] == [members // 100] * 3 and put['sourceCount'] == 1
                      and calls['guardBatch'] == 3 * (members // 100) and calls['guardCode'] == 3
                      and calls['memberRoles'] < 20, '三次复核批数或业务连接不符')
            else:
                check(calls['memberRoles'] >= 3 * members and not calls['guardBatch'], '旧基线未复现逐人回调')
            emit(passed=code, version=args.version, size=size, auditDelta=1, confirmationDelta=0)
            if not pair:
                check(request(admin, 'DELETE', path)()[0] is True, '未成功复原绑定')
                check(int(lab.query('SELECT COUNT(*) FROM permission_audit', db)) == audits + 2, '复原审计错误')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('--version', choices=['old', '3.1'], required=True)
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    emit(phase=args.version, app=sha(args.jar), bootstrap=sha(args.tool), manifest=sha(args.delivery / 'manifest.txt'),
         driver=sha(Path(__file__)), python=platform.python_version(), arch=platform.machine(),
         jvm=success(run(['java', '-version']), '检查 Java') or run(['java', '-version']).stderr.splitlines()[0])
    with tempfile.TemporaryDirectory(prefix='wp05-diagnostic-') as work:
        lab = Lab(work)
        try:
            launch(lab)
            lab.s['first_id'] = 12344
            lab.save()
            lab.provision(args.delivery)
            deploy(lab, args)
            lab.query("""UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME IN
                      ('events_statements_history_long','events_transactions_current','events_transactions_history_long')""")
            for db, size in ((DB, 1000), (FRESH, 10000)):
                experiment(lab, args, db, size)
                check(connections(lab) == (0, 0, 0), 'JVM 退出后仍持有连接')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                emit(cleanup=True)


if __name__ == '__main__':
    main()
