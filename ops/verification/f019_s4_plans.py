"""在同批实库中核对本人流水实际命中行、分段计划与受控排序反例。只保存结构，禁记实参。"""
from datetime import datetime, timedelta
import re

import f019_cost_sql as sql
from f019_org_cost import host, row_wait
from f019_s4_facts import fixture, query
from f019_s4_lab import suite
from role02_cost import summarize
from t04_mysql import APP, check
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_http import counts

ACTIONS = ('REVOKE_ROLE', 'ASSIGN_ROLE', 'BIND_PERMISSION', 'UNBIND_PERMISSION',
           'DISABLE_ROLE', 'ENABLE_ROLE', 'ENABLE_PERMISSION', 'DISABLE_PERMISSION')
BASE = """
    SELECT LOWER(HEX(r.operation_id)), r.family, r.key1, r.key2, r.actor_id, r.action, r.confirmation_type,
           LOWER(HEX(r.parameter_hash)),LOWER(HEX(r.confirmation_hash)),LOWER(HEX(r.predecessor)),
           r.created_at,r.expires_at,r.claimed_at,r.closed_at,t.result,
           t.actor_id=r.actor_id AND t.scope_id=r.scope_id AND t.family=r.family AND t.key1=r.key1
              AND t.key2=r.key2 AND t.action=r.action AND t.predecessor IS NULL,
           r.row_seq,r.role_name,r.role_code,r.permission_name,r.permission_code
    FROM reference_grant_operation r
    LEFT JOIN reference_grant_operation t ON t.operation_id=r.operation_id AND t.slot='T'
    WHERE r.slot='R' AND r.scope_id=0 AND r.actor_id=?
"""


def inspect(lab, statement, *, key_only=False):
    """仅使用合成主库上的原运行权限。传统计划仅存别名、访问类型、所选索引、预估行数和排序标记。"""
    answer = lab.sql('EXPLAIN FORMAT=TRADITIONAL '+statement, FRESH, 'runtime')
    check(answer.returncode == 0, '主库查询计划读取失败')
    report = {}
    for line in answer.stdout.strip().splitlines():
        values = line.split('\t')
        check(len(values) == 12 and values[2] in ('r', 't') and
              re.fullmatch('[a-zA-Z_0-9]+', values[6]) and re.fullmatch('[a-z_]+', values[4]),
              '未登记的访问方式')
        report[values[2]] = dict(access=values[4], index=values[6], estimated=int(values[9]),
                                 filesort='filesort' in values[11], temporary='temporary' in values[11],
                                 covering='Using index' in values[11] and 'Using index condition' not in values[11])
    check(set(report) == ({'r'} if key_only else {'r', 't'}), '流水与终态两表访问计划不齐')
    return report


def observe(lab, result, name, check_response):
    before = sql.snapshot(lab)
    wait = row_wait(lab)
    ms, code = check_response()
    cost = sql.delta(before, sql.snapshot(lab), result['shapes'])
    kinds = summarize(cost, result['shapes'])
    result['checks'][name] = dict(ms=ms, cost=cost, status=code)
    check(code == 'ok' and kinds['history'] and connections(lab)[1:] == (0, 0) and row_wait(lab) == wait,
          '查询或锁状态与预期不符')


def plans(lab, service, result):
    expected = fixture(lab, 'sparse', 10001)
    file = APP / 'server/src/main/java/com/platform/reference/iam/authorization/GrantOperationStore.java'
    check(' '.join(BASE.split()) in ' '.join(file.read_text().split()), '候选流水投影发生变化')
    check(len(expected) == 10001 and expected[-1][1] == 'ASSIGN_ROLE', '缺少尾部唯一命中')
    check(all(e[1] == 'REVOKE_ROLE' for e in expected[:-1]), '唯一动作分布错误')
    actor = int(lab.s['first_id'])
    role = int(lab.query("SELECT id FROM permission_role WHERE code='system-admin' AND scope_id=0", FRESH))
    cursor = lab.query("""SELECT created_at,row_seq FROM reference_grant_operation
              WHERE scope_id=0 AND actor_id=12344 AND slot='R' AND active IS NULL
              ORDER BY created_at DESC,row_seq DESC LIMIT 1 OFFSET 499""", FRESH)
    stamp, seq = cursor.split('\t')
    mark = datetime.fromisoformat(stamp)
    timestamp = mark.isoformat(' ', timespec='microseconds')
    base = BASE.replace('r.actor_id=?', 'r.actor_id='+str(actor))
    restriction = f""" AND (r.family<>'SUBJECT_ROLE' OR (r.key1<>{actor} AND r.key2<>{role}))
                       AND (r.family NOT IN ('ROLE_STATUS','ROLE_PERMISSION') OR r.key1<>{role})"""
    last = f" AND r.active IS NULL AND (r.created_at<'{timestamp}' OR (r.created_at='{timestamp}' AND r.row_seq<{int(seq)}))"
    order = ' ORDER BY r.active DESC,r.created_at DESC,r.row_seq DESC'
    closed_order = ' ORDER BY r.created_at DESC,r.row_seq DESC'
    day = f" AND r.created_at>='{mark.date()}' AND r.created_at<'{mark.date() + timedelta(days=1)}'"
    enabled = '('+','.join("'"+x+"'" for x in ACTIONS)+')'
    samples = dict(
        fast=(enabled, '', order, 21), full=(enabled, '', order, 1024),
        pending=(enabled, ' AND r.active=1', closed_order, 1024),
        closed=(enabled, ' AND r.active IS NULL', closed_order, 1024),
        after=(enabled, last, closed_order, 1024),
        constantSort=(enabled, last, order, 1024),
        sparse=("('ASSIGN_ROLE')", '', order, 21), empty=("('ENABLE_ROLE')", '', order, 21),
        bounded=("('REVOKE_ROLE')", day, order, 21))
    result.update(plans={}, shapes={}, checks={}, heap=[])
    key = f"""SELECT active,created_at,row_seq FROM reference_grant_operation r
              WHERE scope_id=0 AND actor_id={actor} AND slot='R'{order} LIMIT 1 OFFSET 979"""
    plan = result['plans']['prefix'] = inspect(lab, key, key_only=True)
    check(plan['r']['covering'] and not plan['r']['filesort'] and not plan['r']['temporary'],
          '顺位证明须走覆盖索引且无需排序')
    for name, (actions, condition, sort, limit) in samples.items():
        statement = base+' AND r.action IN '+actions+restriction+condition+sort+' LIMIT '+str(limit)
        result['plans'][name] = inspect(lab, statement)
    ledger = counts(lab)
    with host(lab, service / 'server.jar', result) as admin:
        for label, rows, mode, page, filters in (
                ('first', expected, 'a', 1, None), ('last', expected, 'a', 50, None),
                ('middle', expected, 'exact', 25, None),
                ('overflow', expected, 'exact', 51, None),
                ('oldMiddle', expected, 'exact', 251, None), ('oldLast', expected, 'exact', 501, None),
                ('sparse', expected[-1:], 'fast', 1, dict(action='ASSIGN_ROLE')),
                ('empty', [], 'fast', 1, dict(action='ENABLE_ROLE')),
                ('bounded', expected[:-1], 'fast', 1, {'from': str(mark.date()), 'to': str(mark.date()),
                                                      'action': 'REVOKE_ROLE'})):
            observe(lab, result, label, lambda: query(admin, rows, mode, page, filters, bounded=True))
    check(counts(lab) == ledger, '出现无关写入')


def heap(lab, service, result):
    rows = fixture(lab, 'both', 10001)
    result.update(shapes={}, checks={}, heap=[])
    ledger = counts(lab)
    with host(lab, service / 'server.jar', result) as admin:
        for page in (1, 25, 50):
            observe(lab, result, 'exact'+str(page), lambda: query(admin, rows, 'exact', page, bounded=True))
    check(counts(lab) == ledger, '出现无关写入')


if __name__ == '__main__':
    suite({'plans': plans, 'heap': heap})
