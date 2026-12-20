"""S0a 专用。仅从独占库取规范化形状和数值，不取语句原文、定位参数或业务正文。"""
from collections import Counter
from contextlib import contextmanager
import hashlib
import re

from t04_mysql import check
from t04_r02 import FRESH
from wp05_reliability_cost import classify


def category(shape):
    """只认确切的事务隔离级别变量。不得将无法解释的读或连接命令合并给驱动。"""
    sql = re.sub(r'[\s`]', '', shape.lower())
    if not sql.startswith(('select', 'with')):
        if sql.startswith('set'):
            if 'autocommit' in sql:
                return 'autoCommit'
            if 'transactionisolationlevel' in sql:
                return 'isolationLevel'
            if 'transactionread' in sql:
                return 'accessMode'
            return 'setOther'
        if sql.startswith(('commit', 'rollback')):
            return 'rollback' if sql.startswith('rollback') else 'commit'
        return 'unknownCommand'
    if sql in ('select@@session.transaction_isolation', 'select@@transaction_isolation'):
        return 'isolationRead'
    if 'reference_grant_operation' in sql:
        return 'history'
    if 'frompermission_subject_role' in sql and 'joinpermission_role_permission' in sql:
        return 'actions'
    if 'frompermission_rolewhere' in sql:
        return 'role'
    if 'frompermission_definition' in sql:
        return 'permission'
    if 'fromauth_' in sql:
        return 'auth'
    if 'fromorganization_unit' in sql:
        return 'children' if 'parent_id' in sql.partition('where')[2] else 'unit'
    if 'fromreference_warehousew' in sql:
        return 'warehouseCount' if sql.startswith('selectcount(') else 'warehousePage'
    key = classify(shape)
    return 'unknownSelect' if key == 'other' else key


def snapshot(lab):
    """采集连接不选业务库。按形状差分保留次数、行数、皮秒与异常，不累计建库和断言。"""
    result = lab.query(f"""
        SELECT DIGEST_TEXT, COUNT_STAR, SUM_ROWS_EXAMINED, SUM_ROWS_SENT, SUM_TIMER_WAIT, SUM_ERRORS
          FROM performance_schema.events_statements_summary_by_digest
         WHERE SCHEMA_NAME='{FRESH}' AND DIGEST_TEXT IS NOT NULL;
        SELECT 'TX', COUNT_STAR, COUNT_READ_ONLY, COUNT_READ_WRITE, SUM_TIMER_WAIT, 0
          FROM performance_schema.events_transactions_summary_by_user_by_event_name
         WHERE USER='runtime' AND EVENT_NAME='transaction';
        SELECT 'LOST', VARIABLE_VALUE, 0, 0, 0, 0 FROM performance_schema.global_status
         WHERE VARIABLE_NAME='Performance_schema_digest_lost'""")
    totals = {}
    for line in result.splitlines():
        name, *values = line.split('\t')
        key = name.strip()
        check(len(values) == 5 and key not in totals, '摘要重复或缺项')
        totals[key] = list(map(int, values))
    check(totals.pop('LOST')[0] == 0 and 'TX' in totals, '摘要丢失或无事务计量')
    return totals


def identify(shape):
    return hashlib.sha256(shape.encode()).hexdigest()[:12]


def delta(before, after, shapes):
    """只登记发生变化的形状。若不满足无实参白名单直接停止，不在异常里回显形状。"""
    check(before.keys() <= after.keys(), '摘要被重置')
    result, kinds = {}, Counter()
    for shape, values in after.items():
        diff = [b - a for a, b in zip(before.get(shape, [0] * 5), values, strict=True)]
        check(min(diff) >= 0 and not diff[-1], '计量重置或 SQL 失败')
        if not diff[0] or shape == 'TX':
            continue
        check(re.fullmatch(r'[A-Za-z_0-9`\s=?.,()*<>+!%@/-]+', shape)
              and not re.search(r'[0-9a-fA-F]{24,}', shape), '拒绝保存非预期的形状')
        key = identify(shape)
        kind = category(shape)
        descriptor = [kind, shape]
        check(shapes.setdefault(key, descriptor) == descriptor, '形状键冲突')
        result[key] = diff[:-1]
        kinds[kind] += diff[0]
    tx = [b - a for a, b in zip(before['TX'], after['TX'], strict=True)]
    check(tx[0] == sum(tx[1:3]) > 0, '未观测到数据库事务')
    selects = sum(v[0] for k, v in result.items() if shapes[k][1].startswith(('SELECT', 'WITH')))
    check(selects > 0, '缺少查询')
    return dict(selects=selects, byKind=dict(kinds), statements=result, transactions=tx[:-1])


@contextmanager
def trace(lab, shapes, output):
    """计时组以外取单次事件，前后核销摘要。仅使用当次临时库中 runtime 的完整线程历史。"""
    lab.assert_lab()
    names = "('events_statements_history_long','events_transactions_history_long')"
    change = f"UPDATE performance_schema.setup_consumers SET ENABLED=%s WHERE NAME IN {names}"
    check(lab.query(f"SELECT COUNT(*) FROM performance_schema.setup_consumers "
                    f"WHERE NAME IN {names} AND ENABLED='NO'") == '2', '非初始历史采集状态')
    before = snapshot(lab)
    lab.query(change % "'YES'" + """;
        TRUNCATE TABLE performance_schema.events_statements_history_long;
        TRUNCATE TABLE performance_schema.events_transactions_history_long""")
    try:
        yield
    finally:
        lab.query(change % "'NO'")
    summary = delta(before, snapshot(lab), shapes)
    transactions = lab.query("""SELECT e.THREAD_ID,e.EVENT_ID,e.NESTING_EVENT_ID,e.STATE,e.ACCESS_MODE,
            e.ISOLATION_LEVEL,e.AUTOCOMMIT,e.TIMER_WAIT FROM performance_schema.events_transactions_history_long e
            JOIN performance_schema.threads t ON t.THREAD_ID=e.THREAD_ID WHERE t.PROCESSLIST_USER='runtime'
            ORDER BY e.TIMER_START,e.THREAD_ID,e.EVENT_ID""")
    events = lab.query(f"""SELECT e.THREAD_ID,e.EVENT_ID,e.NESTING_EVENT_ID,e.DIGEST_TEXT,e.TIMER_WAIT
            FROM performance_schema.events_statements_history_long e JOIN performance_schema.threads t
            ON t.THREAD_ID=e.THREAD_ID WHERE t.PROCESSLIST_USER='runtime' AND e.CURRENT_SCHEMA='{FRESH}'
            AND e.DIGEST_TEXT IS NOT NULL ORDER BY e.TIMER_START,e.THREAD_ID,e.EVENT_ID""")
    handles, tx, starts = {}, {}, {}
    report, sequence = [], []
    for row in transactions.splitlines():
        thread, event, start, state, mode, level, auto, elapsed = row.split('\t')
        index = len(report) + 1
        tx[thread, event] = index
        if start != 'NULL':
            starts[thread, start] = index
        report.append([handles.setdefault(thread, len(handles) + 1), state, mode, level, auto, int(elapsed)])
    for row in events.splitlines():
        thread, event, parent, shape, elapsed = row.split('\t')
        key = identify(shape.strip())
        check(key in shapes, '无对应摘要的事件')
        index = starts.get((thread, event), tx.get((thread, parent), 0))
        sequence.append([handles.setdefault(thread, len(handles) + 1), index, key, int(elapsed)])
    check(len(report) == summary['transactions'][0] and
          Counter(event[2] for event in sequence) == {k: v[0] for k, v in summary['statements'].items()},
          '单次事件与摘要计数不一致')
    output.update(transactions=report, sequence=sequence)
