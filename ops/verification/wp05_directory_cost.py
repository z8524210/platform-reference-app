"""WP05 A26。受控改变行数和角色扇出，在自建临时实例中逐条核对真实 HTTP 结果和 SQL 成本。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import tempfile
from threading import Barrier
from time import perf_counter

from t04_mysql import LOGIN, Lab, check, run, success
from t04_r02 import Browser, FRESH, USERS, start
from t05 import deploy
from wp05_auth import DIRECTORY, READ, RESET, UPDATE, context, person
from wp05_directory import directory
from wp05_grant_cost import connections, statement_counts

STOP, RESTORE = 'user:disable', 'user:restore'
DUTIES = {'D': {DIRECTORY}, 'IT': {DIRECTORY, RESET}, 'HR': {READ, UPDATE, STOP, RESTORE}}
GOVERN = {'user:role:manage', 'warehouse:scope:manage'}


def fill(lab, end):
    """按序扩容，不把开户和赋权耗时混入检索。原型是无角色、随机口令的独立假人。"""
    lab.assert_lab()
    low = int(lab.query('SELECT COUNT(*) FROM user_account', FRESH)) + 1
    check((low, end) in ((3, 45), (49, 1000), (1001, 10000)), '独占样本不符')
    lab.query(f"""
        SET SESSION cte_max_recursion_depth=10000;
        INSERT INTO user_account(id,username,nickname,status,eligibility_version,create_time,create_by,update_time,update_by)
        WITH RECURSIVE seq(n) AS (SELECT {low} UNION ALL SELECT n+1 FROM seq WHERE n<{end})
        SELECT 10000+n,CONCAT('case',LPAD(n,5,'0')),IF(MOD(n,4)=0,'财务专员','同名人员'),
               IF(MOD(n,10)=0,'DISABLED','NORMAL'),IF(MOD(n,10)=0,2,1),NOW(6),10001,NOW(6),10001 FROM seq;
        INSERT INTO user_credential(user_id,password_hash,create_time,create_by,update_time,update_by)
        SELECT a.id,c.password_hash,NOW(6),10001,NOW(6),10001 FROM user_account a
        JOIN user_credential c ON c.user_id=10002 WHERE a.id BETWEEN {10000+low} AND {10000+end}
    """, FRESH)
    check(lab.query('SELECT COUNT(*) FROM user_account a JOIN user_credential c ON a.id=c.user_id', FRESH)
          == str(end), '凭据与人员数不一致')


def reference(lab):
    records = lab.query('SELECT id,username,nickname,status FROM user_account ORDER BY id', FRESH)
    return [line.split('\t') for line in records.splitlines()]


def expected(records, params):
    keyword = params.get('keyword', '').lower()
    rows = [r for r in records if params.get('userId', r[0]) == r[0] and params.get('status', r[3]) == r[3]
            and (keyword in r[1] or keyword in r[2])]
    size = params.get('pageSize', 20)
    offset = (params.get('pageNumber', 1) - 1) * size
    return len(rows), rows[offset:offset+size]


def verify_rows(page, duty, target):
    total, rows = target
    check(page['totalItems'] == total and
          [[r[k] for k in ('id', 'username', 'nickname', 'status')] for r in page['items']] == rows,
          '目录行或总数与独立快照不一致')
    for row in page['items']:
        uid = row['id']
        sensitive = uid in ('10001', '10047', '10048')
        protected = sensitive if duty == 'GOV' else None
        actions = set()
        state = STOP if row['status'] == 'NORMAL' else RESTORE
        if duty == 'GOV':
            actions = {UPDATE} if uid == '10001' else GOVERN | {UPDATE, RESET, state}
        elif duty == 'IT' and not sensitive:
            actions = {RESET}
        elif duty == 'HR':
            if not sensitive:
                actions = {UPDATE, state}
            elif uid == '10048':
                actions = {UPDATE}
        check(row['protectedAccount'] is protected and set(row['actions']) == actions, '保护或操作越界')


def timed(client, duty, params, target):
    begin = perf_counter()
    page = directory(client, **params)
    elapsed = round((perf_counter() - begin) * 1000, 2)
    verify_rows(page, duty, target)
    return elapsed


def measure(lab, client, duty, case, records, params, repeats):
    target = expected(records, params)
    timed(client, duty, params, target)
    before = statement_counts(lab, FRESH)
    times = [timed(client, duty, params, target) for _ in range(repeats)]
    delta = statement_counts(lab, FRESH) - before
    check(delta['count'] == repeats and delta['directory'] == (repeats if target[1] else 0)
          and not delta['accountOther'] and not delta['page'], '计数、取页或投影异常')
    return dict(n=len(records), duty=duty, case=case, total=target[0], rows=len(target[1]),
                ms=times, sql=dict(sorted(delta.items())))


def explain(lab, case, params):
    # 仅复现本夹具固定参数的等价执行计划。以实际 HTTP 的规范化摘要统计执行次数。
    conditions = []
    if 'userId' in params:
        conditions.append('id=' + params['userId'])
    if 'status' in params:
        conditions.append("status='DISABLED'")
    if 'keyword' in params:
        word = params['keyword'].lower()
        test = f"nickname LIKE '%{word}%' ESCAPE '!'"
        if word.isascii():
            test = f"(username LIKE '%{word}%' ESCAPE '!' OR {test})"
        conditions.append(test)
    source = ' FROM user_account' + (' WHERE ' + ' AND '.join(conditions) if conditions else '')
    offset = (params.get('pageNumber', 1) - 1) * 20
    result = {'case': case}
    for label, fields, tail in [('count', 'COUNT(*)', ''),
                                ('page', 'id,username,nickname,status', f' ORDER BY id LIMIT {offset},20')]:
        row = lab.query('EXPLAIN SELECT ' + fields + source + tail, FRESH).split('\t')
        result[label] = [row[4], row[6], row[9], row[11]]
    return result


def concurrent(lab, web, clients, records):
    """独立会话。写入夹具不在四项结果中，每轮核对已提交资料及读写会话终态。"""
    writer = Browser(web, LOGIN, lab.s['first'])
    requests = {'D': {'pageNumber': len(records)//20}, 'IT': {'keyword': '同名'},
                'HR': {'status': 'DISABLED'}, 'GOV': {'keyword': 'CASE0'}}
    targets = {d: expected(records, p) for d, p in requests.items()}
    barrier = Barrier(6, timeout=15)

    def read(d):
        barrier.wait()
        return timed(clients[d], d, requests[d], targets[d])

    def write(name):
        barrier.wait()
        begin = perf_counter()
        data = writer.call('PUT', USERS + '/10002/profile', {'nickname': name})
        check(data['id'] == '10002' and data['profile']['nickname'] == name, '并发写回执不符')
        return round((perf_counter() - begin) * 1000, 2)

    def monitor():
        barrier.wait()
        sql = """SELECT COUNT(*),COALESCE(SUM(t.processlist_command<>'Sleep'),0),
                 COALESCE(SUM(tx.state='ACTIVE'),0) FROM performance_schema.threads t
                 LEFT JOIN performance_schema.events_transactions_current tx ON tx.thread_id=t.thread_id
                 WHERE t.processlist_user='runtime'; DO SLEEP(0.01);"""
        return [list(map(int, r.split('\t'))) for r in lab.query(sql * 60).splitlines()]

    rounds = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i in range(5):
            name = f'变更{len(records)}-{i}'
            metrics = pool.submit(monitor)
            jobs = {d: pool.submit(read, d) for d in clients}
            jobs['write'] = pool.submit(write, name)
            times = {d: f.result() for d, f in jobs.items()}
            samples = metrics.result()
            end = connections(lab)
            check(lab.query('SELECT nickname FROM user_account WHERE id=10002', FRESH) == name
                  and end[1:] == (0, 0), '写入终态或连接未归还')
            rounds.append(dict(ms=times, peak=list(map(max, zip(*samples))), after=end,
                               samples=len(samples), activeSamples=sum(r[1] > 0 for r in samples)))
    return rounds


def verify(lab, args):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.s['first_id'] = 10001
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(24)
    lab.save()
    lab.provision(args.delivery)
    deploy(lab, args)
    result = {'tests': [], 'scale': {}}
    with start(lab, args.jar, FRESH) as (web, admin):
        check(admin.create('control', secrets.token_hex(24)) == '10002', '原型起点不符')
        fill(lab, 45)
        records = reference(lab)
        for size in (1, 5, 10, 20):
            item = measure(lab, admin, 'GOV', 'first', records, {'pageSize': size}, 3)
            print('45', size, item['sql'])
            result['tests'].append(item)
        catalog = admin.catalog()
        clients = {}
        for n, (duty, permissions) in enumerate(DUTIES.items(), start=46):
            uid, client, _ = person(web, admin, 'cost.' + duty.lower())
            rid = admin.role('cost-' + duty.lower(), [catalog[c]['id'] for c in sorted(permissions)])
            check(int(uid) == 10000+n and admin.grant(f'{USERS}/{uid}/roles/{rid}'), '实际岗位授权失败')
            context(client, permissions)
            clients[duty] = client
        clients['GOV'] = admin
        roles = [admin.role('ordinary-' + str(i), [catalog[DIRECTORY]['id']]) for i in (1, 2)]
        records = reference(lab)
        for n in range(3):
            if n:
                check(admin.grant(f'{USERS}/10003/roles/{roles[n-1]}'), '普通角色绑定失败')
            result['tests'].append(measure(lab, admin, 'GOV', f'roles{n}', records, {'userId': '10003'}, 3))
        lab.query("UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_transactions_current'")
        for size in (1000, 10000):
            fill(lab, size)
            low = 10004 if size == 1000 else 11001
            for role, modulus in zip(roles, (3, 6)):
                check(role.isdecimal(), '角色必须为数字')
                lab.query(f"""INSERT INTO permission_subject_role
                    (scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
                    SELECT 0,id,{role},NOW(6),10001,NOW(6),10001 FROM user_account
                    WHERE username LIKE 'case%' AND id>={low} AND MOD(id-10000,{modulus})=0""", FRESH)
            records = reference(lab)
            cases = {'first': {}, 'same': {'keyword': '同名人员'}, 'none': {'keyword': '无匹配人员'},
                     'id': {'userId': str(10000 + size - 1)}, 'disabled': {'status': 'DISABLED'},
                     'contains': {'keyword': 'ASE00'}, 'both': {'keyword': '同名', 'status': 'DISABLED'},
                     'deep': {'pageNumber': size//20}, 'staff': {'pageNumber': 3}}
            info = result['scale'][size] = {
                'disabled': sum(r[3] == 'DISABLED' for r in records),
                'bindings': int(lab.query('SELECT COUNT(*) FROM permission_subject_role', FRESH)),
                'plans': [explain(lab, case, p) for case, p in cases.items()]}
            for case, params in cases.items():
                for duty, client in clients.items():
                    item = measure(lab, client, duty, case, records, params, 5)
                    result['tests'].append(item)
                print('PASS', size, case, item['sql'])
            info['parallel'] = concurrent(lab, web, clients, records)
            print('PASS', size, '4+1')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='wp05-read-') as work:
        lab = Lab(work)
        try:
            result = verify(lab, args)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
    with args.output.open('x') as out:
        json.dump(result, out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    main()
