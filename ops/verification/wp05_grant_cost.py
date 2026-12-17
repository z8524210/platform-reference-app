"""WP05 A26 真实授权扫描。仅在脚本自建的独占临时 MySQL 中合成两组账号，结果只含类别和数字。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from t04_mysql import DB, LOGIN, Lab, check, run, success
from t04_r02 import Browser, FRESH, ROLES, start


PATH = '/api/admin/user-directory'
ROW = {'id', 'username', 'nickname', 'status', 'actions', 'protectedAccount'}
PRODUCTS = '/api/admin/products'


def fixture(lab, db, admin, size):
    """一个目标角色。每十人一名成员，其中每十名成员一人停用，成员横跨全部分页。"""
    lab.assert_lab()
    check(db in (DB, FRESH) and size in (1000, 10000)
          and lab.query('SELECT id FROM user_account', db) == '12344', '需要本轮独占新库')
    role = admin.role('wp05-scan', [])
    seed = admin.create('wp05-prototype', secrets.token_hex(24))
    check(seed == '12345' and role.isdecimal(), '样本起点或角色不符')
    # 批量合成只用于隔离的容量夹具。凭据只复制无任何角色的随机测试户摘要，原文不入 SQL。
    lab.query(f"""
        SET SESSION cte_max_recursion_depth=10000;
        INSERT INTO user_account(id,username,nickname,status,eligibility_version,create_time,create_by,update_time,update_by)
        WITH RECURSIVE seq(n) AS (SELECT 3 UNION ALL SELECT n+1 FROM seq WHERE n<{size})
        SELECT 12343+n,CONCAT('wp05.test',n),'同名人员',IF(MOD(n,100)=0,'DISABLED','NORMAL'),
               IF(MOD(n,100)=0,2,1),NOW(6),12344,NOW(6),12344 FROM seq;
        INSERT INTO user_credential(user_id,password_hash,create_time,create_by,update_time,update_by)
        SELECT a.id,c.password_hash,NOW(6),12344,NOW(6),12344
        FROM user_account a JOIN user_credential c ON c.user_id=12345 WHERE a.id>12345;
        INSERT INTO permission_subject_role(scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
        SELECT 0,id,{role},NOW(6),12344,NOW(6),12344 FROM user_account WHERE MOD(id-12343,10)=0;
    """, db)
    check(lab.query('SELECT COUNT(*) FROM user_account a JOIN user_credential c ON a.id=c.user_id', db)
          == str(size), '总户数不符')
    return role


def statement_counts(lab, db):
    """差分前后仅在管理连接读取规范化摘要，不启用语句原文采集。"""
    rows = lab.query(f"""SELECT DIGEST_TEXT,COUNT_STAR FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME='{db}' AND DIGEST_TEXT LIKE 'SELECT %'""")
    counts = Counter()
    for row in rows.splitlines():
        statement, calls = row.split('\t')
        sql = re.sub(r'[`\s]', '', statement.lower())
        fields = sql.split('from', 1)[0]
        if 'fromuser_account' in sql:
            if fields.startswith('selectcount('):
                key = 'count'
            elif fields == 'selectid,status,eligibility_version':
                key = 'eligibility'
            elif fields == 'selectid,username,nickname,status':
                key = 'directory'
            elif 'orderbyid' in sql and 'limit' in sql:
                key = 'page'
            else:
                key = 'accountOther'
        elif 'frompermission_subject_rolesjoinpermission_roler' in sql and 'orderbyr.id' in sql:
            key = 'memberRoles'
        elif 'frompermission_role_permissionbjoinpermission_definitionp' in sql:
            key = 'permissions'
        elif 'joinreference_warehouse_scope_item' in sql:
            key = 'scopeRevision'
        else:
            key = 'other'
        counts[key] += int(calls)
    return counts


def connections(lab):
    row = lab.query("""SELECT COUNT(*), COALESCE(SUM(t.processlist_command<>'Sleep'),0),
        COALESCE(SUM(tx.state='ACTIVE'),0) FROM performance_schema.threads t
        LEFT JOIN performance_schema.events_transactions_current tx ON tx.thread_id=t.thread_id
        WHERE t.processlist_user='runtime'""")
    return tuple(map(int, row.split('\t')))


def request(client, method, path, body=None):
    """预取 CSRF，避免将额外 GET 与管理写等待混在一起。写请求只发送一次。"""
    headers = {'Authorization': 'Bearer ' + client.token}
    if method != 'GET':
        headers.update({'Origin': client.web.origin, 'X-XSRF-TOKEN': client.call('GET', '/api/auth/csrf')['token']})
    if body is not None:
        headers['Content-Type'] = 'application/json'
    message = Request(f'http://127.0.0.1:{client.web.port}' + path, method=method, headers=headers,
                      data=None if body is None else json.dumps(body).encode())

    def send():
        begin = time.perf_counter()
        try:
            with client.opener.open(message, timeout=900) as reply:
                result = json.loads(reply.read())
                check(reply.status == 200 and result.get('code') == '0', '未收到成功回执')
        except HTTPError as error:
            with error:
                raise RuntimeError(f'{method} HTTP {error.code}') from None
        return result['data'], begin, time.perf_counter()
    return send


def parked_requests(pid):
    """只数当前脚本直接子进程管理过滤器的读写锁等待，不落盘线程栈。"""
    command = Path(os.environ['JAVA_HOME']) / 'bin/jcmd'
    stack = success(run([command, pid, 'Thread.print'], timeout=15), '检查本轮后端等待')
    return waiting_counts(stack)


def waiting_counts(stack):
    waiting = Counter()
    for thread in stack.split('\n\n'):
        if 'ManagementRequestFilter.doFilterInternal' not in thread or 'WAITING (parking)' not in thread:
            continue
        for key in ('ReadLock', 'WriteLock'):
            if 'ReentrantReadWriteLock$' + key + '.lock(' in thread:
                waiting[key] += 1
    return dict(waiting)


def milliseconds(seconds):
    return round(seconds * 1000, 2)


def measure(lab, db, observe, reader, writer, code, action=None, scan=False):
    """校准只发两个伴随请求。敏感操作观察到分页后加压。普通 PUT 观察到权限核对后加压。"""
    read = request(reader, 'GET', PATH + '?userId=12345&pageNumber=1&pageSize=20')
    write = request(writer, 'POST', PRODUCTS, {'name': '测试', 'code': code, 'unit': '个'})
    before = statement_counts(lab, db)
    samples = [connections(lab)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        target = pool.submit(action) if action else None
        overlap = scan or code == 'DIRECTORY-PUT'
        if overlap:
            signal = 'page' if scan else 'memberRoles'
            while not target.done() and not (statement_counts(lab, db) - before)[signal]:
                time.sleep(.03)
            if target.done():
                target.result()
                raise RuntimeError('未能定位扫描起点')
        side = pool.submit(read)
        if overlap:
            time.sleep(.05)
        change = pool.submit(write)
        waiting = {}
        if overlap:
            time.sleep(.1)
            waiting = observe()
            while not target.done():
                samples.append(connections(lab))
                time.sleep(.25)
        main = target.result() if target else None
        page, product = side.result(), change.result()
    counts = statement_counts(lab, db) - before
    samples.append(connections(lab))
    check(samples[-1][1:] == (0, 0), '请求后仍有运行语句或活动事务')
    rows = page[0]['items']
    check(page[0]['totalItems'] == len(rows) == 1 and set(rows[0]) == ROW and rows[0]['id'] == '12345',
          '伴随目录结果或字段不符')
    check(lab.query(f"SELECT id FROM reference_product WHERE code='{code}'", db) == product[0]['id'], '伴随写未唯一落库')
    metrics = dict(step=code, sql=dict(counts), samples=len(samples), waiting=waiting,
                   peak=list(map(max, zip(*samples))), idle=samples[-1],
                   readMs=milliseconds(page[2]-page[1]), writeMs=milliseconds(product[2]-product[1]))
    if main:
        metrics.update(mainMs=milliseconds(main[2]-main[1]), readStartMs=milliseconds(page[1]-main[1]),
                       writeStartMs=milliseconds(product[1]-main[1]))
    print(json.dumps(metrics, sort_keys=True), flush=True)
    return main[0] if main else None, counts


def verify_size(lab, jar, db, size, repeat):
    # 只登记现有启动器创建的直接子进程，避免按名称匹配或访问其他验证批次。
    pids = []
    launch = subprocess.Popen

    def capture(command, *args, **kwargs):
        proc = launch(command, *args, **kwargs)
        if command == [lab.java, '-jar', str(jar)]:
            pids.append(str(proc.pid))
        return proc

    with patch.object(subprocess, 'Popen', capture), start(lab, jar, db) as (web, admin):
        check(len(pids) == 1, '本轮 JVM 不唯一')
        pid = pids[0]
        parked_requests(pid)
        reader, writer = (Browser(web, LOGIN, lab.s['first']) for _ in range(2))
        exercise(lab, db, size, admin, reader, writer, lambda: parked_requests(pid), repeat)


def exercise(lab, db, size, admin, reader, writer, observe, repeat):
    rid = fixture(lab, db, admin, size)
    catalog = admin.catalog()
    check(catalog['user:read']['sensitive'] and not catalog['user:directory:read']['sensitive'], '新装策略错误')
    role = f'{ROLES}/{rid}'
    full = role + '/permissions/' + catalog['user:read']['id']
    directory = role + '/permissions/' + catalog['user:directory:read']['id']
    members = size // 10
    effective = members * 9 // 10
    print(f'users={size} members={members} active={effective}', flush=True)
    _, baseline = measure(lab, db, observe, reader, writer, 'ALONE')
    confirmed = []
    for name, path, kind in [('DIRECTORY', directory, 'NONE'), ('FULL', full, 'TEXT'),
                             ('RESTORE', role + '/status', 'CHECK')]:
        scan = kind != 'NONE'
        if scan and repeat and size == 10000:
            print('仅补测万级目录绑定。敏感授权与恢复须查全量批次。')
            return
        if kind == 'CHECK':
            check(request(admin, 'PUT', path, {'enabled': False})()[0]['enabled'] is False, '未停用目标角色')
        elif kind == 'TEXT':
            check(request(admin, 'DELETE', directory)()[0] is True and admin.call('GET', role + '/permissions') == [],
                  '未重置普通目录绑定')
        audits = int(lab.query('SELECT COUNT(*) FROM permission_audit', db))
        body = None
        for method in ('GET', 'PUT'):
            route = path + '/impact' if method == 'GET' else path
            result, sql = measure(lab, db, observe, reader, writer, name + '-' + method,
                                  request(admin, method, route, body), scan)
            if method == 'GET':
                check(result['kind'] == kind and result['accounts'] == (members if scan else 0)
                      and result['effective'] == (effective if scan else 0), '确认类型或真实影响人数错误')
                if scan:
                    body = {'fingerprint': result['fingerprint'], 'answer': '我已了解该风险' if kind == 'TEXT' else kind}
                    if kind == 'CHECK':
                        body = {'enabled': True, 'confirmation': body}
            else:
                check(result['enabled'] is True if kind == 'CHECK' else result is True, '提交未生效')
                if scan:
                    action = 'BIND_PERMISSION' if kind == 'TEXT' else 'ENABLE_ROLE'
                    confirmed.append(f'{action}\t{kind}\t{members}\t{effective}')
            check(lab.query('''SELECT action,confirmation_type,account_count,effective_count
                      FROM reference_grant_confirmation ORDER BY id''', db).splitlines() == confirmed,
                  '确认流水重复、人数或类型错误')
            delta = sql - baseline
            check(delta['page'] == (size // 20 if scan else 0) and delta['memberRoles'] >= (size if scan else 0)
                  and delta['scopeRevision'] == (members if scan else 0), '未覆盖真实分页、关系或仓库范围')
            check(int(lab.query('SELECT COUNT(*) FROM permission_audit', db)) == audits + (method == 'PUT'),
                  '权限写次数错误')
        permissions = admin.call('GET', role + '/permissions')
        check([p['code'] for p in permissions] == ['user:read' if scan else 'user:directory:read'], '终态绑定不符')
        totals = lab.query(f"""SELECT COUNT(*),SUM(a.status='NORMAL'),SUM(a.status='DISABLED')
            FROM permission_subject_role s JOIN user_account a ON a.id=s.subject_id
            JOIN permission_role r ON r.id=s.role_id WHERE r.enabled=1 AND s.role_id={rid}""", db)
        check(totals == f'{members}\t{effective}\t{members-effective}', '停用关系或生效成员丢失')
        print(f'PASS {name} {kind} members={members} active={effective} auditDelta=1', flush=True)


def main():
    from t05 import deploy
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('--linux', action='store_true', help='在本轮 MySQL 的 Linux 网络空间内仅走回环')
    parser.add_argument('--repeat', action='store_true', help='补测千级全部操作和万级普通目录绑定，须先完成全量')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-grant-') as work:
        lab = Lab(work)
        try:
            lab.start_lab('+08:00')
            lab.assert_lab()
            lab.s['first_id'] = 12344
            lab.save()
            lab.provision(args.delivery)
            deploy(lab, args)
            for db, size in ((FRESH, 10000), (DB, 1000)):
                if args.linux:
                    from wp05_grant_cost_linux import verify_linux
                    verify_linux(lab, args.jar, db, size, args.repeat)
                else:
                    verify_size(lab, args.jar, db, size, args.repeat)
                check(connections(lab) == (0, 0, 0), '后端退出仍持有连接')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                print('已回收本轮 MySQL')


if __name__ == '__main__':
    main()
