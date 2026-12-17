"""WP05 修正第四阶段。用 grant-v1 配置原测量岗位，在独占合成库逐个核对新目录及旧列表。

每组只测一轮作成本诊断。计时包含 HTTP 及解码，不在本阶段判断分位数或同环境回退率。
"""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import platform
import re
import secrets
import tempfile
from time import perf_counter
from unittest.mock import patch

import wp05_directory
from t03_http import server
from t04_mysql import LOGIN, Lab, check, run, success
from t04_r02 import FRESH, ROLES, USERS
from t05 import deploy
from wp05_auth import ACCOUNT_FIELDS, DIRECTORY, context, person
from wp05_directory import directory, get
from wp05_directory_cost import DUTIES, expected, fill, reference, verify_rows
from wp05_grant_cost import connections
from wp05_reliability_client import GrantBrowser
from wp05_reliability_cost import classify, launch, sha


def snapshot(lab):
    """仅采集已归一化的 SQL 类别。观察连接不选业务库，不计入 HTTP 窗口。"""
    counters = Counter(), Counter()
    records = lab.query(f"""SELECT DIGEST_TEXT,COUNT_STAR,SUM_ROWS_SENT
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME='{FRESH}' AND DIGEST_TEXT LIKE 'SELECT %'""")
    for line in records.splitlines():
        digest, calls, rows = line.split('\t')
        compact = re.sub(r'[`\s]', '', digest.lower())
        key = ('count' if compact.startswith('selectcount(') and 'fromuser_account' in compact
               else classify(digest))
        counters[0][key] += int(calls)
        counters[1][key] += int(rows)
    return counters


def relations(lab):
    """从夹具单独计算每页的主体配置、去重角色与授权行总数。首户具有独立系统保护。"""
    bindings = defaultdict(set)
    for row in lab.query('SELECT subject_id, role_id FROM permission_subject_role WHERE scope_id=0', FRESH).splitlines():
        user, role = row.split('\t')
        bindings[user].add(role)
    permissions = Counter(lab.query('SELECT role_id FROM permission_role_permission WHERE scope_id=0', FRESH).splitlines())
    return bindings, permissions


def full_page(client, params):
    page = get(client, params, path=USERS)['data']
    check(set(page) == {'request', 'totalItems', 'items'}
          and page['request'] == dict(pageSize=params.get('pageSize', 20), pageNumber=params.get('pageNumber', 1)),
          '完整列表分页协议异常')
    # 仅在内存中投影共同字段，测试不记录人员明细。
    for row in page['items']:
        check(set(row) == ACCOUNT_FIELDS, '完整列表减少或增加了资料字段')
        row['nickname'] = row.pop('profile')['nickname']
    return page


def measure(results, lab, source, client, duty, case, params, *, full=False):
    records, bindings, permissions = source
    target = expected(records, params)
    before, prior = snapshot(lab)
    start = perf_counter()
    page = full_page(client, params) if full else directory(client, **params)
    ms = round((perf_counter() - start) * 1000, 2)
    after, current = snapshot(lab)
    calls, rows = after - before, current - prior
    verify_rows(page, duty, target)

    ids = [user for user, *_ in target[1]] if duty != 'D' else []
    roles = {role for user in ids if user != '10001' for role in bindings[user]}
    kind = 'list' if full else 'directory'
    result = dict(accounts=len(records), duty=duty, case=case, source=kind, size=page['request']['pageSize'],
                  total=target[0], returned=len(target[1]), ms=ms, calls=calls, rows=rows,
                  subjects=len(ids), roles=len(roles), selects=sum(calls.values()))
    results.append(result)
    label = f'{len(records)} {duty} {case} {kind}'
    check(calls['count'] == rows['count'] == 1 and not calls['userOther']
          and calls['directory'] == int(not full and bool(target[1]))
          and calls['page'] == int(full and bool(target[1]))
          and rows['directory'] + rows['page'] == len(target[1]), label + ' 计数、取页或列投影不符')
    check(calls['p1'] == int(bool(ids)) and rows['p1'] == sum(len(bindings[user]) for user in ids)
          and calls['p2Roles'] == calls['p2'] == int(bool(roles)) and rows['p2Roles'] == len(roles)
          and rows['p2'] == sum(permissions[role] for role in roles), label + ' 保护批读次数或实际行数不符')
    # 非纯查询有一次固定的操作者系统角色核对。目标配置不得退回逐项读取。
    check(calls['memberRoles'] == int(duty != 'D') and not calls['permissions']
          and not calls['p3'] and not calls['userBatch'], label + ' 额外目标读取')
    check(calls['eligibility'] == (7 if duty == 'D' else 9 + 2 * (calls['p1'] + calls['p2'])),
          label + ' 操作者独立资格核验次数不符')
    return page


def expand(lab, size, roles):
    """复用原目录成本组的分布，分两次增加同一批普通账户与普通配置。"""
    lab.assert_lab()
    fill(lab, size)
    low = 10004 if size == 1000 else 11001
    for role, modulus in zip(roles, (3, 6), strict=True):
        check(role.isdecimal(), '角色必须为数字')
        lab.query(f"""INSERT INTO permission_subject_role
            (scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
            SELECT 0,id,{role},NOW(6),10001,NOW(6),10001 FROM user_account
            WHERE username LIKE 'case%' AND id>={low} AND MOD(id-10000,{modulus})=0""", FRESH)
    records = reference(lab)
    bindings, permissions = relations(lab)
    check(len(records) == size and sum(row[3] == 'DISABLED' for row in records) == size // 10
          and sum(map(len, bindings.values())) == size // 2 + 2, '样本人员、停用或角色关系分布异常')
    return records, bindings, permissions


def compare(results, lab, clients, size, roles):
    source = expand(lab, size, roles)
    cases = {'first': {}, 'same': {'keyword': '同名人员'}, 'none': {'keyword': '无匹配人员'},
             'id': {'userId': str(10000 + size - 1)}, 'disabled': {'status': 'DISABLED'},
             'contains': {'keyword': 'ASE00'}, 'both': {'keyword': '同名', 'status': 'DISABLED'},
             'deep': {'pageNumber': size // 20}, 'staff': {'pageNumber': 3},
             'overflow': {'pageNumber': size // 20 + 1}}
    for case, params in cases.items():
        for duty, client in clients.items():
            page = measure(results, lab, source, client, duty, case, params)
            if case not in ('first', 'staff', 'deep', 'overflow'):
                continue
            if duty in ('D', 'IT'):
                get(client, params, path=USERS, expected=403, code='PERMISSION_ACCESS_DENIED')
            else:
                old = measure(results, lab, source, client, duty, case, params, full=True)
                check(old == page, '同岗同页两种列表的共同字段、目标保护或动作不一致')
    check(connections(lab)[1:] == (0, 0), '本组返回时尚有活动连接或事务')
    print('PASS', size, '四岗目录及旧列表同页核对，纯查询零目标批读')


def verify_actions(lab, clients, it_role):
    """检查保护判定、超长字符串 ID 和真实状态办理，直接以主库事实核准。"""
    lab.assert_lab()
    hr, admin = clients['HR'], clients['GOV']
    # 显示名称不决定资格。保留敏感岗位的已配置、已停用关系，测试恢复后的同岗读。
    role = f'{ROLES}/{it_role}'
    changed = admin.call('PUT', role, {'name': '技术服务岗位'})
    check(changed['name'] == '技术服务岗位', '岗位名称变更未生效')
    lab.query("UPDATE permission_definition SET name='客户保留名称' WHERE code='user:read'", FRESH)
    check(lab.query("SELECT name FROM permission_definition WHERE code='user:read'", FRESH)
          == '客户保留名称', '客户名称样本未生效')
    admin.call('PUT', role + '/status', {'enabled': False})
    context(clients['IT'], set())
    before, _ = snapshot(lab)
    get(clients['IT'], expected=403, code='PERMISSION_ACCESS_DENIED')
    get(clients['IT'], path=USERS, expected=403, code='PERMISSION_ACCESS_DENIED')
    denied = snapshot(lab)[0] - before
    check(not any(denied[k] for k in ('count', 'directory', 'page', 'p1', 'p2')), '失权后仍然查页或目标')
    for duty in ('GOV', 'HR'):
        client = clients[duty]
        params = dict(pageNumber=3, pageSize=16)
        protected = directory(client, **params)
        verify_rows(protected, duty, expected(reference(lab), params))
        check(protected == full_page(client, params), '名称改变、停用角色或末行保护有误')
    for uid in ('10001', '10047', '10048'):
        hr.call('PUT', f'{USERS}/{uid}/status', {'status': 'DISABLED'}, 403)
    check(lab.query('SELECT COUNT(*) FROM user_account WHERE id IN (10001,10047,10048) '
                    "AND status='NORMAL'", FRESH) == '3', '本人、敏感目标或系统账户状态异常')
    admin.grant(role + '/status')
    context(clients['IT'], DUTIES['IT'])
    check(directory(clients['IT'], userId='10003')['totalItems'] == 1, '恢复后无法按权核对')
    print('PASS 角色和权限名称变化、已停用角色与末行保护，失权零业务取页和计数，恢复后可查')
    lab.query('ALTER TABLE user_account AUTO_INCREMENT=9007199254740993', FRESH)
    uid = admin.create('boundary', secrets.token_hex(24))
    check(uid == '9007199254740993', '超长 ID 夹具不符')
    for state, action in (('DISABLED', 'user:restore'), ('NORMAL', 'user:disable')):
        hr.call('PUT', f'{USERS}/{uid}/status', {'status': state}, 204)
        row, = directory(hr, userId=uid)['items']
        last, = full_page(hr, dict(pageNumber=501))['items']
        check(row == last and row['id'] == uid and row['status'] == state
              and set(row['actions']) == {'user:update', action} and row['protectedAccount'] is None
              and lab.query(f'SELECT status FROM user_account WHERE id={uid}', FRESH) == state,
              '超长 ID、状态或可办动作不符')
    check(lab.query('SELECT COUNT(active) FROM reference_grant_operation', FRESH) == '0', '授权夹具存在未决操作')
    print('PASS 本人、敏感和系统账户拒绝，超长 ID 末页及精确检索，停用和恢复终态一致')


def exercise(lab, web, results):
    admin = GrantBrowser(web, LOGIN, lab.s['first'])
    check(admin.create('control', secrets.token_hex(24)) == '10002', '原型起点不符')
    fill(lab, 45)
    source = reference(lab), *relations(lab)
    for size in (1, 5, 10, 20):
        measure(results, lab, source, admin, 'GOV', 'first', {'pageSize': size})
    catalog = admin.catalog()
    clients = {}
    assigned = {}
    for n, (duty, permissions) in enumerate(DUTIES.items(), start=46):
        uid, client, _ = person(web, admin, 'cost.' + duty.lower())
        rid = admin.role('cost-' + duty.lower(), [catalog[c]['id'] for c in sorted(permissions)])
        check(int(uid) == 10000 + n and admin.grant(f'{USERS}/{uid}/roles/{rid}'), '实际岗位授权失败')
        context(client, permissions)
        clients[duty] = client
        assigned[duty] = rid
    clients['GOV'] = admin
    roles = [admin.role('ordinary-' + str(i), [catalog[DIRECTORY]['id']]) for i in (1, 2)]
    records = reference(lab)
    for n in range(3):
        if n:
            check(admin.grant(f'{USERS}/10003/roles/{roles[n-1]}'), '普通角色绑定失败')
        measure(results, lab, (records, *relations(lab)), admin, 'GOV', f'roles{n}', {'userId': '10003'})
    print('PASS 45 户四种页长、48 户 0/1/2 角色对照')
    for size in (1000, 10000):
        compare(results, lab, clients, size, roles)
    verify_actions(lab, clients, assigned['IT'])


def diagnose(lab, args, samples):
    """独立建库，沿用 H 组资源配额，分开保存业务正确性和诊断耗时。"""
    launch(lab)
    lab.s['first_id'] = 10001
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(24)
    lab.save()
    lab.provision(args.delivery)
    deploy(lab, args)
    lab.query("UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_transactions_current'")
    with server(lab, str(args.jar), FRESH, JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as web:
        exercise(lab, web, samples)
    check(connections(lab) == (0, 0, 0), '服务停止后存在未归还连接')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument('output', type=Path, help='尚不存在的 JSON 文件，仅写入脱敏计数及结果')
    parser.add_argument('--contracts', action='store_true', help='另跑原 45 户目录协议、办理和页长验证，按 grant-v1 赋权')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    result = dict(app=sha(args.jar), bootstrap=sha(args.tool), manifest=sha(args.delivery / 'manifest.txt'),
                  driver=sha(Path(__file__)), python=platform.python_version(), arch=platform.machine(),
                  contracts=args.contracts, samples=[], passed=False, cleanup=False)
    with args.output.open('x') as out, tempfile.TemporaryDirectory(prefix='wp05-r4-directory-') as work:
        lab = Lab(work)
        try:
            if args.contracts:
                # 仅将原入口构造的 HTTP 客户端切换到新协议，保留原夹具、入口与判断。
                with patch.object(wp05_directory, 'Browser', GrantBrowser):
                    wp05_directory.verify(lab, args)
            else:
                diagnose(lab, args, result['samples'])
            result['passed'] = True
        finally:
            try:
                if lab.s.get('container'):
                    lab.assert_lab()
                    success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                    result['cleanup'] = True
                    print('已回收本轮 MySQL')
            finally:
                json.dump(result, out, indent=2, ensure_ascii=False)
                out.write('\n')


if __name__ == '__main__':
    main()
