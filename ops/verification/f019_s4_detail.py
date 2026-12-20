"""S4 同一实包下的分批边界、并发连接与调用时点。诊断观察器和正式预算分组隔离。"""
from datetime import date, timedelta
import os
from urllib.parse import urlencode

import f019_cost_mixed as mixed
import f019_cost_sql as sql
from f019_s4_facts import SEARCH, fixture, query
from f019_s4_lab import suite
from role02_cost import PREFERENCE, summarize
from t04_mysql import check
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_client import request
from wp05_reliability_http import counts


def key_facts(lab):
    """按日排布两种真实键集。新建数据仅在启动服务前写入指定的独占库。"""
    fixture(lab, 'both', 1025)
    lab.assert_lab()
    check(not lab.sql("""
        START TRANSACTION;
        UPDATE reference_grant_operation
           SET created_at=TIMESTAMP('2020-01-01')+INTERVAL (key2-400001) DAY
         WHERE family='SUBJECT_ROLE' AND slot='R' AND actor_id=12344;
        INSERT INTO permission_definition(id,code,name,enabled,create_time,create_by,update_time,update_by)
        SELECT key2+100000,concat('check:action',key2),'模拟动作',1,NOW(6),12344,NOW(6),12344
          FROM reference_grant_operation WHERE slot='R' AND actor_id=12344;
        CREATE TEMPORARY TABLE f019_key_sample AS
        SELECT RANDOM_BYTES(16) AS op,key2 AS rid,created_at,closed_at
          FROM reference_grant_operation WHERE slot='R' AND actor_id=12344;
        INSERT INTO reference_grant_operation
          (operation_id,slot,scope_id,family,key1,key2,action,actor_id,registration_key,protocol,expected,
           confirmation_type,parameter_hash,predecessor,created_at,closed_at)
        SELECT op,'R',0,'ROLE_PERMISSION',rid,rid+100000,'UNBIND_PERMISSION',12344,RANDOM_BYTES(16),'grant-v1',0,
            'NONE',RANDOM_BYTES(32),UNHEX(REPEAT('00',16)),created_at,closed_at FROM f019_key_sample;
        INSERT INTO reference_grant_operation
          (operation_id,slot,scope_id,family,key1,key2,action,actor_id,protocol,expected,result,reason,created_at)
        SELECT op,'T',0,'ROLE_PERMISSION',rid,rid+100000,'UNBIND_PERMISSION',12344,'grant-v1',0,
            'NOT_EXECUTED','REJECT',closed_at FROM f019_key_sample;
        COMMIT""", FRESH).returncode and counts(lab)[3:] == (2050, 2050), '合成关系批量样本未就绪')
    result = {}
    for action in ('REVOKE_ROLE', 'UNBIND_PERMISSION'):
        data = lab.query(f"""SELECT LOWER(HEX(operation_id)),action,key1,key2
             FROM reference_grant_operation WHERE slot='R' AND actor_id=12344 AND scope_id=0 AND action='{action}'
             ORDER BY created_at DESC,row_seq DESC""", FRESH).splitlines()
        result[action] = [e.split('\t') for e in data]
        check(len(data) == 1025 and len({r[2] for r in result[action]}) == len({r[3] for r in result[action]}) == 1025,
              '目标键未覆盖')
    return result


def keys_read(client, facts, action, number):
    upper = (date(2020, 1, 1) + timedelta(days=number-1)).isoformat()
    expected = facts[action][-number:]
    if action == 'REVOKE_ROLE':
        return query(client, expected, 'exact', filters={'action': action, 'to': upper}, bounded=True)
    args = dict(mode='exact', page='1', action=action, to=upper)
    body, elapsed = mixed.timed(request, client, 'GET', SEARCH+urlencode(args), headers={**PREFERENCE, 'X-Grant-View': 'retained'})
    expect = dict(args, view='retained', hasNext=True, total=str(number), totalPages=str((number+19)//20),
                  outOfRange=False, currentUsers=[])
    check({k: v for k, v in body.items() if k != 'items'} == expect, '权限批读数量或投影错误')
    for row, (op, _, role, permission) in zip(body['items'], expected[:20], strict=True):
        r = row['receipt']
        check((r['operationId'], r['action'], r['state'], r['result']) ==
              (op, action, 'CLOSED', 'NOT_EXECUTED') and r['target'] ==
              dict(subjectId=None, roleId=role, permissionId=permission), '权限批读目标不符')
    return elapsed, 'ok'


def sample(lab, fd, result, name, callback):
    mark = counts(lab)
    shapes = result['shapes']
    item = result['single'][name] = {}
    before = sql.snapshot(lab)
    with sql.trace(lab, shapes, item):
        offset = os.fstat(fd).st_size
        item['ms'], code = callback()
        item.update(mixed.metrics(fd, offset, 'R'))
    item['cost'] = sql.delta(before, sql.snapshot(lab), shapes)
    kinds = summarize(item['cost'], shapes)
    check(code == 'ok' and counts(lab) == mark and connections(lab)[1:] == (0, 0), '单次只读未核平')
    return kinds


def edges(lab, service, result):
    facts = key_facts(lab)
    result.update(observer=mixed.SHA, shapes={}, single={})
    with mixed.observe(lab, service / 'server.jar') as (actors, fd):
        client = actors[0]
        for action in facts:
            people = action == 'REVOKE_ROLE'
            for size in (99, 100, 101, 1024, 1025):
                name = ('user' if people else 'permission') + str(size)
                kinds = sample(lab, fd, result, name, lambda: keys_read(client, facts, action, size))
                parts = sum((min(1024, size-k)+99)//100 for k in range(0, size, 1024))
                check(kinds.get('role') == parts and kinds.get('permission', 0) == (0 if people else parts)
                      and kinds.get('p3', 0) == ((size+1023)//1024 if people else 0)
                      and kinds.get('summaries', 0) == int(people) and kinds.get('history') == 1+size//1024,
                      '未按实际分段和不同键数批量读取')


def pressure(lab, service, result):
    facts = fixture(lab, 'both', 1000)
    result.update(observer=mixed.SHA, shapes={}, single={}, concurrency={})
    with mixed.observe(lab, service / 'server.jar') as (actors, fd):
        client = actors[0]
        for mode in ('a', 'fast', 'exact'):
            def read():
                ms, outcome = query(client, facts, mode, 26, None if mode == 'a' else {'action': 'REVOKE_ROLE'},
                                    bounded=True)
                check(outcome == 'ok', '同人并发查询未得到正确全页')
                return ms, outcome

            sample(lab, fd, result, mode, read)
            item = result['concurrency'][mode] = {}
            mixed.parallel_reads(lab, fd, read, item)


if __name__ == '__main__':
    suite({'keys': edges, 'parallel': pressure})
