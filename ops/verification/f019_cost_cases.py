"""S0a 组织数量、形状与边界。固定二十仓及两项按钮权限，对照各仓关联的不同组织数。"""
import math
import secrets
from statistics import median
import time

import f019_cost_sql as sql
from t04_mysql import check
from t04_r02 import FRESH
from t05 import UNITS, WAREHOUSES, details, warehouse
from ux_r3_cost import ROUNDS
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, request
from wp05_reliability_http import counts


def additional_subjects(lab, admin):
    """在同一保护目标的长段与可见项之间另插入 126 个不同目标，跨过 100 人排除及成员分页边界。"""
    lab.assert_lab()
    check(counts(lab)[3:] == (10021, 10021), '仅允许在本轮保护组追加容量夹具')
    actor, role = int(lab.s['first_id']), int(admin.role('many-hidden', []))
    # 账户走真实入口。与 governance_fixture 一样，业务端不能制造受保护管理员，仅在新库补造关系。
    ids = [int(admin.create(f'f019.person{i:03d}', secrets.token_hex(20))) for i in range(126)]
    check(len(set(ids)) == 126 and actor not in ids, '保护对象不符')
    check(lab.query("""SELECT MAX(created_at) < (SELECT MIN(created_at) - INTERVAL 1 MICROSECOND
              FROM reference_grant_operation WHERE slot='R' AND family='SUBJECT_ROLE')
              FROM reference_grant_operation WHERE slot='R' AND family='ROLE_PERMISSION'""", FRESH) == '1',
          '容量组与可见组之间无可用时刻')
    lab.assert_lab()
    data = lab.query(f"""
        CREATE TEMPORARY TABLE samples AS
            SELECT id AS uid,RANDOM_BYTES(16) AS op FROM user_account WHERE id IN ({','.join(map(str, ids))});
        SET @at_time=(SELECT MAX(created_at) + INTERVAL 1 MICROSECOND FROM reference_grant_operation
                       WHERE slot='R' AND family='ROLE_PERMISSION');
        START TRANSACTION;
        INSERT INTO permission_subject_role
            (scope_id,subject_id,role_id,membership_id,tenant_version,create_time,create_by,update_time,update_by)
            SELECT 0,s.uid,r.id,NULL,NULL,NOW(6),{actor},NOW(6),{actor} FROM samples s CROSS JOIN permission_role r
             WHERE r.scope_id=0 AND r.code='system-admin' AND r.enabled=1;
        SELECT ROW_COUNT();
        INSERT INTO reference_warehouse_scope
            (subject_id,read_mode,write_mode,version,create_time,create_by,update_time,update_by)
            SELECT uid,'ALL','NONE',1,NOW(6),{actor},NOW(6),{actor} FROM samples;
        SELECT ROW_COUNT();
        INSERT INTO reference_grant_operation
            (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,protocol,action,expected,
             confirmation_type,parameter_hash,predecessor,created_at,closed_at)
            SELECT op,'R',0,'SUBJECT_ROLE',uid,{role},{actor},RANDOM_BYTES(16),'grant-v1','REVOKE_ROLE',0,
                   'NONE',RANDOM_BYTES(32),UNHEX(REPEAT('00',16)),@at_time,@at_time FROM samples ORDER BY uid;
        SELECT ROW_COUNT();
        INSERT INTO reference_grant_operation
            (operation_id,slot,scope_id,family,key1,key2,actor_id,protocol,action,expected,result,reason,created_at)
            SELECT op,'T',0,'SUBJECT_ROLE',uid,{role},{actor},'grant-v1','REVOKE_ROLE',0,
                   'NOT_EXECUTED','REJECT',@at_time FROM samples ORDER BY uid;
        SELECT ROW_COUNT();
        COMMIT;
        SELECT LOWER(HEX(op)) FROM samples ORDER BY uid LIMIT 1""", FRESH).splitlines()
    check(data[:-1] == ['126'] * 4 and counts(lab)[3:] == (10147, 10147), '多保护目标构造不完整')
    admin.web.secret_values.add(data[-1])
    request(admin, 'GET', OPS + '/result', headers={'X-Grant-Operation': data[-1]}, expect=403)


def measure(lab, admin, result, case, url, verify, status=200, trace=False):
    """同原历史口径。HTTP 解码后停止计时，逐次逐行断言。预期拒绝不纳入成功时延。"""
    def sample():
        start = time.perf_counter_ns()
        rows = request(admin, 'GET', url, expect=status, timeout=30)
        elapsed = round((time.perf_counter_ns() - start) / 1e6, 3)
        verify(rows)
        return elapsed

    ledger = counts(lab)
    first = sample()
    warm = [sample() for _ in range(3)] if status == 200 else []
    before = sql.snapshot(lab)
    values = [sample() for _ in range(ROUNDS if status == 200 else 1)]
    cost = sql.delta(before, sql.snapshot(lab), result['shapes'])
    check(not any(result['shapes'][key][1].startswith(('INSERT', 'DELETE', 'UPDATE', 'REPLACE'))
                  for key in cost['statements']), '组织查询写入')
    row = dict(case=case, status=status, firstMs=first, warmMs=warm, steadyMs=values,
               medianMs=round(median(values), 3), maxMs=max(values), cost=cost)
    if status == 200:
        row['p95Ms'] = sorted(values)[math.ceil(.95 * ROUNDS) - 1]
    if trace:
        row['trace'] = {}
        with sql.trace(lab, result['shapes'], row['trace']):
            sample()
    check(counts(lab) == ledger and connections(lab)[1:] == (0, 0), '窗口后核销失败')
    result['samples'].append(row)
    print(case, 'HTTP', status, '中位毫秒', row['medianMs'], 'SELECT/次', cost['selects'] / len(values), flush=True)


def warehouses(lab, admin, result):
    """三组均为同一批仓，通过真实维护入口变更归属，按创建事实独立校对名称、排序与操作项。"""
    path = WAREHOUSES + '?pageNumber=1&pageSize=20'
    saved = [admin.call('POST', WAREHOUSES, warehouse(f'Depot{i:02d}', '1')) for i in range(20)]
    for k in (1, 10, 20):
        expected = []
        for i, row in enumerate(saved):
            node = str(i % k + 1)
            if k > 1:
                updated = admin.call('PUT', WAREHOUSES + '/' + row['id'],
                                     details(dict(row, organizationId=node), f'Depot{i:02d}仓库'))
                check(updated['id'] == row['id'], '变更归属返回异仓')
                saved[i] = updated
            expected.append((row['id'], node, '部门' + node, True, True))

        def verify(page):
            check(page['totalItems'] == 20 and [
                (v['id'], v['organizationId'], v['organizationName'], v['canEdit'], v['canToggle'])
                for v in page['items']] == expected[::-1], '仓库分页或组织名称不符')

        measure(lab, admin, result, f'warehouse-{k}', path, verify, trace=k == 20)


def organization(lab, admin, result):
    """受控容量种子。仅改本次独占库新建空表的合成节点，故意越界的形状不通过业务写入口制造。"""
    lab.assert_lab()
    check(lab.query('SELECT COUNT(*) FROM organization_unit', FRESH) == '0', '夹具须为空')

    def add(low, high):
        lab.assert_lab()
        affected = lab.query(f"""SET SESSION cte_max_recursion_depth=4097;
            INSERT INTO organization_unit(id,scope_id,parent_id,code,name,sort_order,enabled,version,
                                          create_time,create_by,update_time,update_by)
            WITH RECURSIVE nums(n) AS (SELECT {int(low)} UNION ALL SELECT n+1 FROM nums WHERE n<{int(high)})
            SELECT n,0,IF(n=1,NULL,1),CONCAT('Tree',n),CONCAT('部门',n),MOD(n,3),1,1,
                   NOW(6),12344,NOW(6),12344 FROM nums ORDER BY n;
            SELECT ROW_COUNT()""", FRESH)
        check(int(affected) == high - low + 1, '节点数不符')

    def tree(size, chain=False, error=None):
        ids = list(range(1, size + 1))
        if not chain:
            ids[1:] = sorted(ids[1:], key=lambda i: (i % 3, i))
        expected = [(str(i), None if i == 1 else str(i - 1 if chain else 1), i % 3) for i in ids]

        def verify(rows):
            if error:
                check(rows == error, '树越界未明确拒绝')
            else:
                check([(r['id'], r['parentId'], r['sortOrder']) for r in rows] == expected,
                      '树顺序、父子关系或数量不符')

        name = ('chain-' if chain else 'wide-') + str(size)
        measure(lab, admin, result, name, UNITS, verify, 409 if error else 200)

    add(1, 64)
    warehouses(lab, admin, result)
    tree(64)
    lab.assert_lab()
    lab.query("UPDATE organization_unit SET parent_id=id-1 WHERE id BETWEEN 3 AND 64 AND scope_id=0", FRESH)
    tree(64, chain=True)
    add(65, 65)
    lab.query("UPDATE organization_unit SET parent_id=64 WHERE id=65 AND scope_id=0", FRESH)
    tree(65, chain=True, error='ORGANIZATION_TREE_CONFLICT')
    lab.query("UPDATE organization_unit SET parent_id=1 WHERE id BETWEEN 3 AND 65 AND scope_id=0", FRESH)
    add(66, 1001)
    tree(1001)
    add(1002, 4096)
    tree(4096)
    add(4097, 4097)
    tree(4097, error='ORGANIZATION_LIMIT_EXCEEDED')
