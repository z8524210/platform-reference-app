"""实包与实库对照。只记录归一化 SQL、事件序号、计数、数据体字节数和耗时，不写入业务数据或参数。"""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from statistics import median
from time import perf_counter_ns
import json
import re
import secrets

import f019_cost_sql as sql
from f019_browser import digest
from t03_http import server
from t04_mysql import APP, LOGIN, check
from t04_r02 import FRESH, ROLES, USERS
from ux_r3_cost import old_history
from ux_r3_history import AFTER, HISTORY, RECENT, cursor, old_records
from wp05_auth import READ, DIRECTORY, without_system_permission
from wp05_grant_cost import connections
from wp05_reliability_client import GrantBrowser, request
from wp05_reliability_http import complete, counts

FIELD = 'X-Reference-Grant-Directory'
PREFERENCE = {FIELD: 'current'}
ROUNDS = 20


@contextmanager
def host(lab, backend, secret):
    with server(lab, str(backend / 'server.jar'), FRESH, PLATFORM_AUTH_ACCESS_TTL='20m',
                JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as web:
        admin = GrantBrowser(web, LOGIN, secret)
        yield admin
        admin.call('POST', '/api/auth/logout', expect=204)
    check(connections(lab) == (0, 0, 0), '服务停止后仍有连接或事务')


def fixtures(lab, admin):
    """办理 60 笔，三页依次为 20 人、同一人 20 笔、无人员。再放入更早的等时刻未执行兼容行。"""
    lab.assert_lab()
    role = admin.role('members', [])
    permission = admin.catalog()[DIRECTORY]['id']
    plain = ROLES + '/' + admin.role('registry', []) + '/permissions/' + permission
    for n in range(20):
        complete(admin, plain, 'NONE', n % 2 == 0)
    people = {}
    for n in range(21):
        name = f'sample{n:03d}'
        uid = admin.create(name, secrets.token_hex(20))
        people[uid] = dict(userId=uid, username=name, nickname=name)
        for i in range(20 if not n else 1):
            complete(admin, f'{USERS}/{uid}/roles/{role}', 'NONE', i % 2 == 0)
    check(counts(lab)[3:] == (60, 60), '合成办理未配平')
    old_history(lab, FRESH, admin.role('earlier', []), permission)
    check(counts(lab)[3:] == (10060, 10060), '旧行与新行不齐')
    return people


def subjects(items):
    return sorted({u for item in items if (u := item['receipt']['target']['subjectId']) is not None}, key=int)


def cases(lab, admin, people):
    """从原契约顺序取得续页位置，再以主库逐条复核。深页单独使用本库定位样本，前端没有直达能力。"""
    pages = []
    rows = lab.query("""SELECT LOWER(HEX(operation_id)) FROM reference_grant_operation
             WHERE slot='R' AND actor_id=12344 AND closed_at IS NOT NULL
             ORDER BY created_at DESC,row_seq DESC LIMIT 10020""", FRESH).splitlines()
    for case, offset, size in [('people20', 0, 20), ('same20', 20, 1), ('plain20', 40, 0), ('deep501', 10000, 0)]:
        headers = {AFTER: 'C' + rows[offset - 1]} if offset else {}
        result = request(admin, 'GET', HISTORY, headers=headers)
        items = result['items']
        check(set(result) == {'items', 'hasNext'} and result['hasNext'] is True
              and [cursor(r) for r in items] == ['C' + row for row in rows[offset:offset + 20]], '顺序不符')
        users = subjects(items)
        check(len(users) == size and all(u in people for u in users), '页内人员数量不符')
        pages.append((case, headers, result, [people[u] for u in users]))
    return pages


def summarize(cost, shapes):
    kinds = Counter()
    for key, (count, _, _, _) in cost['statements'].items():
        kind, text = shapes[key]
        statement = re.sub(r'[\s\W_]+', '', text.lower())
        if statement.startswith('selectidusernamenicknamestatusfromuseraccountwhereidin'):
            kind = 'summaries'
        check(kind not in ('userOther', 'unknownSelect', 'unknownCommand', 'writes'), '未归类或非只读 SQL')
        kinds[kind] += count
    cost['byKind'] = dict(kinds)
    return kinds


def sample(lab, client, variant, case, headers, expected, users, data):
    """首次、三次预热、20 次稳态、另一次事务追踪。请求范围含本机 HTTP 和 JSON 解包。"""
    with_people = variant == 'role02'
    if with_people:
        headers = {**headers, **PREFERENCE}
        expected = dict(expected, currentUsers=users)
    ledger = counts(lab)

    def once():
        start = perf_counter_ns()
        received = request(client, 'GET', HISTORY, headers=headers)
        elapsed = (perf_counter_ns() - start) / 1e6
        check(received == expected, '办理事实、授权、人员或字段不符')
        return round(elapsed, 3)

    first = once()
    warm = [once() for _ in range(3)]
    baseline = sql.snapshot(lab)
    timings = [once() for _ in range(ROUNDS)]
    cost = sql.delta(baseline, sql.snapshot(lab), data['shapes'])
    kinds = summarize(cost, data['shapes'])
    reads = ROUNDS if with_people and users else 0
    check(kinds['summaries'] == reads, '目标批读不是每页零或一次')
    check(cost['selects'] % ROUNDS == 0 and not kinds['rollback'], '语句计量异常')
    tx = {}
    with sql.trace(lab, data['shapes'], tx):
        once()
    check(all(state == 'COMMITTED' for _, state, *_ in tx['transactions']), '只读事务未完成')
    check(counts(lab) == ledger and connections(lab)[1:] == (0, 0), '读取产生写入、活动连接或事务')
    check(Counter(e[2] for e in tx['sequence']) == {k: v[0] / ROUNDS for k, v in cost['statements'].items()},
          '单次追踪与稳态摘要不符')
    info = dict(case=case, version=variant, users=len(users) if with_people else 0, firstMs=first,
                bytes=len(json.dumps(expected, separators=(',', ':'), ensure_ascii=False).encode()),
                warmMs=warm, steadyMs=timings, medianMs=round(median(timings), 3), p95Ms=sorted(timings)[18],
                cost=cost, trace=tx)
    data['samples'].append(info)
    print(case, variant, '中位与 P95 ms', info['medianMs'], info['p95Ms'], 'SELECT',
          cost['selects'] / ROUNDS, '摘要', reads / ROUNDS, '事务', cost['transactions'][0] / ROUNDS, flush=True)


def current_boundaries(lab, client, people, pages, data):
    """只改变本次受控样本。旧协议与协商读取使用相同的身份、筛选和回执。"""
    ledger = counts(lab)
    for fields in [{FIELD: ''}, {FIELD: 'unknown'}, {FIELD: 'current,current'},
                   {FIELD: 'current', FIELD.lower(): 'current'}, {'X-Grant-Directory': 'current'}]:
        request(client, 'GET', HISTORY, headers=fields, expect=400)
    request(client, 'GET', RECENT, headers=PREFERENCE, expect=400)
    with without_system_permission(lab, READ):
        plain = request(client, 'GET', HISTORY)
        rows = plain['items']
        check(len(rows) == 20 and [r['receipt']['action'] for r in rows[:10]] == ['REVOKE_ROLE'] * 10
              and not any(r['receipt']['action'] == 'ASSIGN_ROLE' for r in rows), '授予失权后未正确补页')
        users = [people[u] for u in subjects(rows)]
        check(len(users) == 1, '解除对象不唯一')
        sample(lab, client, 'role02', 'directoryOnly', {}, plain, users, data)
        with without_system_permission(lab, DIRECTORY):
            sample(lab, client, 'role02', 'withoutDirectory', {}, plain, [], data)
        check(request(client, 'GET', HISTORY, headers=PREFERENCE) == dict(plain, currentUsers=users),
              '目录资格恢复未生效')
    with without_system_permission(lab, 'user:role:manage'):
        plain = request(client, 'GET', HISTORY)
        check(plain == pages[2][2], '无动作权仍显示员工办理')
        sample(lab, client, 'role02', 'withoutAssignment', {}, plain, [], data)
    check(counts(lab) == ledger, '协议、失权或恢复改变了办理和审计')
    print('PASS 请求协商、目录单权、失权保留 ID、无动作权与恢复', flush=True)

    # 旧行有合法的账户键但未保存名称。不存在的员工不生成假资料，受保护行不进入投影。
    from t05 import governance_fixture
    missing = str(2**63 - 1)
    role = client.role('older', [])
    old_records(lab, client, missing, role, False)
    protected, _ = governance_fixture(lab, client)
    old_records(lab, client, protected, role, True)
    plain = request(client, 'GET', HISTORY)
    rows = plain['items']
    check(rows[0]['receipt']['target']['subjectId'] == missing and rows[1:] == pages[0][2]['items'][:19]
          and not any(rows[0][key] for key in ('roleCode', 'roleName')), '旧快照或保护过滤不符')
    sample(lab, client, 'role02', 'missingAndProtected', {}, plain,
           [people[u] for u in subjects(rows) if u != missing], data)


def plan(lab, people):
    """取实际合成账户主键的执行计划。仅报告访问方式、索引和行估算。"""
    output = []
    for n in (1, 20):
        ids = ','.join(str(int(v)) for v in list(people)[-n:])
        row = lab.query(f'EXPLAIN SELECT id, username, nickname, status FROM user_account WHERE id IN ({ids})',
                        FRESH).split('\t')
        check(len(row) >= 11 and row[2] == 'user_account', '未取得四列查询计划')
        output.append(dict(keys=n, access=row[4], index=row[6], estimated=int(row[9])))
    return output


def measure(lab, previous, backend, secret):
    result = dict(start=datetime.now().astimezone().isoformat(), rounds=ROUNDS,
                  jars=[digest(package / 'server.jar') for package in (previous, backend)], shapes={}, samples=[])
    check(result['jars'][0] != result['jars'][1], '服务对照制品相同')
    with host(lab, previous, secret) as admin:
        people = fixtures(lab, admin)
        pages = cases(lab, admin, people)
        result['plan'] = plan(lab, people)
        print('人员主键执行计划', result['plan'], flush=True)
        for page in pages:
            sample(lab, admin, 'review-04+a05', *page, result)
    with host(lab, backend, secret) as admin:
        check(cases(lab, admin, people) == pages, '旧调用在新服务上的办理事实不同')
        for page in pages:
            for version in ('headerless', 'role02'):
                sample(lab, admin, version, *page, result)
        current_boundaries(lab, admin, people, pages, result)
    save(result)


def scale(lab, previous, backend, secret):
    """沿用目录验证夹具。固定同一页 20 笔办理，只扩大无关人员，让优化器按实际选择性决定访问方式。"""
    from wp05_directory_cost import fill, reference
    result = dict(start=datetime.now().astimezone().isoformat(), rounds=ROUNDS,
                  jars=[digest(package / 'server.jar') for package in (previous, backend)],
                  shapes={}, samples=[], plans={})
    with host(lab, backend, secret) as admin:
        check(admin.create('control', secrets.token_hex(24)) == '10002', '目录原型不符')
        fill(lab, 45)
        people = {uid: dict(userId=uid, username=name, nickname=nickname)
                  for uid, name, nickname, state in reference(lab)
                  if state == 'NORMAL' and 10003 <= int(uid) <= 10024}
        check(len(people) == 20, '人员样本数量错误')
        role = admin.role('catalog-role', [])
        for uid in people:
            complete(admin, f'{USERS}/{uid}/roles/{role}', 'NONE')
        for n in range(46, 49):
            check(int(admin.create(f'office{n}', secrets.token_hex(24))) == 10000 + n, '扩容前样本主键不符')
        page = request(admin, 'GET', HISTORY)
        check(len(page['items']) == 20 and not page['hasNext'] and subjects(page['items']) == list(people),
              '登记人员与样本不匹配')
        for size in (1000, 10000):
            fill(lab, size)
            result['plans'][size] = plan(lab, people)
            print('扩大目录', size, result['plans'][size], flush=True)
            for mode in ('headerless', 'role02'):
                sample(lab, admin, mode, f'accounts{size}', {}, page, list(people.values()), result)
    with host(lab, previous, secret) as admin:
        sample(lab, admin, 'review-04+a05', 'accounts10000', {}, page, list(people.values()), result)
    save(result)


def save(result):
    result['end'] = datetime.now().astimezone().isoformat()
    proof = APP / '.local/evidence/role02' / ('cost-' + secrets.token_hex(6))
    check(proof.resolve() == proof, '取证路径不合法')
    proof.mkdir(parents=True)
    with (proof / 'cost.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
        stream.write('\n')
    print('PASS 成本取证', proof.name, digest(proof / 'cost.json'), flush=True)
