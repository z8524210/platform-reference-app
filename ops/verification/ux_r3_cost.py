"""F019/F025 历史查证成本。默认本批，--previous 使用封存 review-03。只在本进程新建的隔离库运行。"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
from statistics import median
import sys
import tempfile
import time
import traceback
from types import SimpleNamespace

APP = Path(__file__).resolve().parents[2]
ROOT = APP / '.local/ux-r3-20261219'
BASE = ROOT / 'baseline' / APP.name
ROUNDS = 20


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def inputs(previous):
    """上一版必须从同一份私有副本导入全部夹具，不能混入在改工作区的部署或测试代码。"""
    if previous:
        index = Path('docs/evidence/ux-r2/manual.sha256')
        require((BASE / index).resolve() == BASE / index
                and (BASE / index).read_bytes() == (APP / index).read_bytes(), '原清单不一致')
        sys.path[0] = str(BASE / 'ops/verification')
        import ux_r2_manual as entry
    else:
        import ux_r3_manual as entry
    entry.configure()
    manual = entry.manual
    require(manual.APP == (BASE if previous else APP), '使用了异版夹具')
    manual.preflight()
    return manual


def snapshot(lab, db):
    """只读取新库规范化摘要和汇总计数。计量连接不选择业务库，不计入差分。"""
    from wp05_reliability_cost import classify
    rows = lab.query(f"""SELECT DIGEST_TEXT, COUNT_STAR, SUM_ROWS_EXAMINED, SUM_ROWS_SENT
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME='{db}' AND DIGEST_TEXT REGEXP '^(SELECT|WITH|INSERT|UPDATE|DELETE|REPLACE) '""")
    totals = Counter()
    for line in rows.splitlines():
        digest, calls, examined, sent = line.split('\t')
        sql = re.sub(r'[`\s]', '', digest.lower())
        if not sql.startswith(('select', 'with')):
            totals['writes'] += int(calls)
            continue
        if 'reference_grant_operation' in sql:
            kind = 'history'
            totals['historyExamined'] += int(examined)
            totals['historySent'] += int(sent)
        elif 'frompermission_subject_role' in sql and 'joinpermission_role_permission' in sql:
            kind = 'actions'
        elif 'frompermission_rolewhere' in sql:
            kind = 'role'
        elif 'frompermission_definition' in sql:
            kind = 'permission'
        elif 'fromauth_' in sql:
            kind = 'auth'
        else:
            kind = classify(digest)
        totals[kind] += int(calls)
        totals['selects'] += int(calls)
    return totals


def old_history(lab, db, role, permission):
    """仅给独占库的空角色合成一万笔同时间的旧版未执行记录，测试深页顺序，不模拟真实成功或审计。"""
    lab.assert_lab()
    role, permission = int(role), int(permission)
    require(lab.query(f'SELECT COUNT(*) FROM reference_grant_operation '
                      f"WHERE family='ROLE_PERMISSION' AND key1={role}", db) == '0', '容量角色被占用')
    # 临时表只存本连接的随机二进制值。用上条终态作前序，历史名称列缺失或 NULL。
    lab.query(f"""
        SET SESSION cte_max_recursion_depth=10000;
        CREATE TEMPORARY TABLE seeds (n INT PRIMARY KEY, op BINARY(16) NOT NULL);
        INSERT INTO seeds WITH RECURSIVE nums(n) AS
            (SELECT 1 UNION ALL SELECT n+1 FROM nums WHERE n<10000)
            SELECT n, RANDOM_BYTES(16) FROM nums;
        SET @when = NOW(6) - INTERVAL 1 DAY;
        START TRANSACTION;
        INSERT INTO reference_grant_operation
            (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,protocol,action,expected,
             confirmation_type,parameter_hash,predecessor,created_at,closed_at)
            SELECT op,'R',0,'ROLE_PERMISSION',{role},{permission},12344,RANDOM_BYTES(16),'grant-v1',
                'UNBIND_PERMISSION',0,'NONE',RANDOM_BYTES(32),
                COALESCE(LAG(op) OVER (ORDER BY n),UNHEX(REPEAT('00',16))),@when,@when
            FROM seeds ORDER BY n;
        INSERT INTO reference_grant_operation
            (operation_id,slot,scope_id,family,key1,key2,actor_id,protocol,action,expected,result,reason,created_at)
            SELECT op,'T',0,'ROLE_PERMISSION',{role},{permission},12344,'grant-v1',
                'UNBIND_PERMISSION',0,'NOT_EXECUTED','REJECT',@when FROM seeds ORDER BY n;
        COMMIT;
        """, db)


def measure(lab, admin, previous, case, page=1, hidden=False, deep=False):
    """按独立主库预期逐号核查顺序和可见性。只计一次本机 HTTP 开始至解码，不含夹具和断言。"""
    from t04_r02 import FRESH
    from wp05_reliability_client import OPS, check_receipt, request
    from wp05_reliability_http import counts
    from wp05_grant_cost import connections
    offset = (page - 1) * 20
    # 只有受控缺完整读取组隐藏人员授予。旧版在物理分页后剔除，新版须先过滤再取可见页。
    condition = " AND action<>'ASSIGN_ROLE'" if hidden and not previous else ''
    if case.startswith('protected'):
        condition = " AND family<>'SUBJECT_ROLE'"
    rows = lab.query(f"""SELECT LOWER(HEX(operation_id)),action,key1,key2 FROM reference_grant_operation
        WHERE actor_id=12344 AND scope_id=0 AND slot='R'{condition}
        ORDER BY active DESC,created_at DESC,row_seq DESC LIMIT {22 if offset else 21} OFFSET {max(offset-1, 0)}""", FRESH)
    expected = [line.split('\t') for line in rows.splitlines()]
    header = {}
    if offset:
        anchor = expected.pop(0)[0]
        if not previous:
            header['X-Grant-After'] = 'C' + anchor
    more = len(expected) > 20
    expected = [item for item in expected[:20] if not hidden or item[1] != 'ASSIGN_ROLE']
    path = OPS + (f'/recent?pageNumber={page}' if previous else '/history')

    def sample():
        begin = time.perf_counter_ns()
        body = request(admin, 'GET', path, headers=header, timeout=15)
        ms = (time.perf_counter_ns() - begin) / 1e6
        if previous:
            receipts = body
        else:
            require(set(body) == {'items', 'hasNext'} and body['hasNext'] is more, '续页判断与主库不一致')
            receipts = [item['receipt'] for item in body['items']]
            for item in body['items']:
                require(set(item) == {'receipt', 'roleName', 'roleCode', 'permissionName', 'permissionCode'},
                        '历史字段不符')
                role = item['roleName'], item['roleCode']
                perm = item['permissionName'], item['permissionCode']
                require(role == (None, None) if deep else all(role), '登记时角色信息不符')
                require(perm == (None, None) if deep or item['receipt']['action'] == 'ASSIGN_ROLE'
                        else all(perm), '登记时权限信息不符')
        require(len(receipts) == len(expected), '记录数不符')
        for row, (identity, action, first, second) in zip(receipts, expected, strict=True):
            target = (dict(subjectId=first, roleId=second, permissionId=None) if action == 'ASSIGN_ROLE'
                      else dict(subjectId=None, roleId=first, permissionId=second))
            check_receipt(dict(target=target, action=action), row, 'CLOSED',
                          'NOT_EXECUTED' if deep else 'CHANGED', identity)
        return round(ms, 3)

    ledger = counts(lab)
    first = sample()
    warm = [sample() for _ in range(3)]
    before = snapshot(lab, FRESH)
    values = [sample() for _ in range(ROUNDS)]
    after = snapshot(lab, FRESH)
    require(after >= before, '计数器重置')
    delta = after - before
    require(delta['history'] >= ROUNDS and delta['writes'] == 0 and counts(lab) == ledger,
            '查证统计缺失或改写数据')
    if deep and not previous:
        # 本组全可见。一次定位加至多 21 笔登记，每笔读取登记和终态各一行。
        # 同时刻的大段旧行必须从上页尾续读，不能按已结常量重新排序或跳过前面整段。
        require(delta['history'] == 2 * ROUNDS and 0 < delta['historyExamined'] <= 44 * ROUNDS,
                '已结续查未按索引定位和限量读取')
    require(connections(lab)[1:] == (0, 0), '查证结束仍有活动连接或事务')
    print(json.dumps(dict(case=case, page=page, rows=len(expected), hasNext=None if previous else more,
                          firstMs=first, warmMs=warm, steadyMs=values, medianMs=round(median(values), 3),
                          p95Ms=sorted(values)[math.ceil(.95 * ROUNDS) - 1], maxMs=max(values),
                          perRequest={k: v / ROUNDS for k, v in sorted(delta.items())})), flush=True)


def exercise(lab, manual, previous, volume):
    """真实办理 81 项。先反复添加、解除同一权限，再授予 40 户，最后为 20 个角色分别添加。"""
    from t03_http import server
    from t04_r02 import FRESH, ROLES, USERS
    from wp05_auth import DIRECTORY, READ, without_system_permission
    from wp05_reliability_http import counts
    manual.launch(lab)
    lab.assert_lab()
    lab.s['first_id'] = 12344
    lab.save()
    lab.provision(manual.DELIVERY)
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(20)
    args = SimpleNamespace(jar=manual.BACKEND / 'server.jar', tool=manual.BACKEND / 'tool.jar')
    manual.deploy(lab, args)
    with server(lab, str(args.jar), FRESH, PLATFORM_AUTH_ACCESS_TTL='20m',
                JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as web:
        admin = manual.GrantBrowser(web, manual.LOGIN, lab.s['first'])
        permission = admin.catalog()[DIRECTORY]['id']
        repeated = ROLES + '/' + admin.role('same-role', []) + '/permissions/' + permission
        if volume:
            # 独立压力组与正常业务分开。先建 21 项真实操作，再合成连续受保护的旧行。
            from t05 import governance_fixture
            from ux_r3_history import old_records
            for n in range(21):
                require(admin.grant(repeated) if not n % 2 else admin.call('DELETE', repeated), '同目标办理失败')
            uid, _ = governance_fixture(lab, admin)
            old_records(lab, admin, uid, admin.role('protected-check', []), True, volume=volume)
            require(counts(lab)[3:] == (21 + volume, 21 + volume), '保护组样本不完整')
            measure(lab, admin, False, f'protected{volume}')
            return
        measure(lab, admin, previous, 'zero')
        for n in range(1, 22):
            require(admin.grant(repeated) if n % 2 else admin.call('DELETE', repeated), '同对象办理失败')
            if n in (1, 20, 21):
                measure(lab, admin, previous, 'repeat' + str(n))
        measure(lab, admin, previous, 'repeat21-end', page=2)
        role = admin.role('member-role', [])
        for n in range(40):
            subject = admin.create(f'person{n:03d}', secrets.token_hex(20))
            require(admin.grant(f'{USERS}/{subject}/roles/{role}'), '人员授予失败')
            if n == 19:
                measure(lab, admin, previous, 'people20')
        roles = [admin.role(f'target-{n}', [permission]) for n in range(20)]
        require(len(set(roles)) == 20 and counts(lab)[3:] == (81, 81), '历史样本不完整')
        measure(lab, admin, previous, 'roles20')
        with without_system_permission(lab, READ):
            for page in range(1, 6 if previous else 4):
                measure(lab, admin, previous, 'hidden40', page, hidden=True)
        old_history(lab, FRESH, admin.role('old-role', []), permission)
        require(counts(lab)[3:] == (10081, 10081), '容量样本不完整')
        measure(lab, admin, previous, 'deep-start', 6, deep=True)
        measure(lab, admin, previous, 'deep-middle', 251, deep=True)
        measure(lab, admin, previous, 'deep', 501, deep=True)
        measure(lab, admin, previous, 'deep-end', 505, deep=True)
        require(counts(lab)[3:] == (10081, 10081), '退出时登记或终态数量变化')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--previous', action='store_true', help='复测封存的整改前版本')
    mode.add_argument('--protected', type=int, choices=(1000, 10000), help='独立的连续受保护旧行样本')
    args = parser.parse_args()
    previous = args.previous
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    try:
        manual = inputs(previous)
        root = ROOT / 'cost'
        require(root.resolve() == root, '拒绝链接目录')
        root.mkdir(mode=0o700, exist_ok=True)
        require(root.stat().st_mode & 0o077 == 0 and root.stat().st_uid == os.getuid(), '非私有证据目录')
        print(json.dumps(dict(previous=previous, at=datetime.now().isoformat(), rounds=ROUNDS,
                              script=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                              jar=hashlib.sha256((manual.BACKEND / 'server.jar').read_bytes()).hexdigest())), flush=True)
        with tempfile.TemporaryDirectory(prefix='mysql-', dir=root) as temp:
            lab = manual.Lab(temp)
            try:
                exercise(lab, manual, previous, args.protected)
            finally:
                if lab.s.get('container'):
                    lab.assert_lab()
                    manual.success(manual.run(['docker', 'stop', lab.s['container']]), '回收本次隔离库')
    except (Exception, KeyboardInterrupt) as error:
        # 只报失败位置，避免异常文本、SQL、回执及凭据进入证据。
        print('未完成', type(error).__name__,
              [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.__traceback__)], file=sys.stderr)
        return 1
    print('测量结束，已回收独占资源。', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
