"""F019 组织低成本组等量复测。让双方 JVM 先前承担的业务请求及 SQL 规模相同。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
import traceback
from unittest.mock import patch

from f019_org_cost import (BASE, PREVIOUS, MYSQL, Lab, FRESH, WAREHOUSES, UNITS, check, cases,
                           digest, host, prepare, request, role02, run, success, ROUNDS)


def seed(lab):
    """仅对尚无组织和仓库的本次独占库建 64 层单链、20 个同组织仓，同一组业务行供双方读取。"""
    lab.assert_lab()
    check(lab.query('SELECT COUNT(*) FROM organization_unit;'
                    'SELECT COUNT(*) FROM reference_warehouse', FRESH).split() == ['0', '0'], '夹具必须为空')
    rows = lab.query("""
        INSERT INTO organization_unit(id,scope_id,parent_id,code,name,sort_order,enabled,version,
                                      create_time,create_by,update_time,update_by)
        WITH RECURSIVE nums(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM nums WHERE n<64)
        SELECT n,0,IF(n=1,NULL,n-1),CONCAT('Tree',n),CONCAT('部门',n),MOD(n,3),1,1,
               NOW(6),12344,NOW(6),12344 FROM nums ORDER BY n;
        SELECT ROW_COUNT();
        INSERT INTO reference_warehouse(id,code,name,organization_id,enabled,version,
                                        create_time,create_by,update_time,update_by)
        SELECT id,CONCAT('Depot',id),CONCAT('仓库',id),1,1,1,NOW(6),12344,NOW(6),12344
        FROM organization_unit WHERE id<=20 ORDER BY id;
        SELECT ROW_COUNT()""", FRESH)
    check(rows.split() == ['64', '20'], '复测夹具不完整')


def validate(case, payload):
    if case == 'chain-64':
        actual = [(r['id'], r['parentId'], r['sortOrder']) for r in payload]
        check(actual == [(str(i), str(i-1) if i > 1 else None, i % 3) for i in range(1, 65)], '单链树序变化')
    else:
        count = 0 if case == 'warehouse-0' else 20
        check(payload['totalItems'] == count and
              [(r['id'], r['organizationId'], r['organizationName'], r['canEdit'], r['canToggle'])
               for r in payload['items']] == [(str(i), '1', '部门1', True, True) for i in range(count, 0, -1)],
              '空页、同组织仓或按钮不符')


def group(lab, admin, case, batch):
    """额外预热十六次，保留全部样本；原测量助手独立计算随后的 1 + 3 + 30 次和 SQL 差分。"""
    path = UNITS if case == 'chain-64' else WAREHOUSES + '?pageNumber=1&pageSize=20'
    warm = []
    for _ in range(16):
        start = time.perf_counter_ns()
        payload = request(admin, 'GET', path, timeout=30)
        warm.append(round((time.perf_counter_ns()-start) / 1e6, 3))
        validate(case, payload)
    with patch.object(cases, 'ROUNDS', ROUNDS):
        cases.measure(lab, admin, batch, case, path, lambda item: validate(case, item), trace=True)
    batch['samples'][-1]['additionalWarmMs'] = warm


def execute(args):
    prepare(args.jar, args.sha256)
    output = args.output
    check(output.is_absolute() and output.resolve() == output and output.parent.stat().st_mode & 0o077 == 0
          and output.parent.stat().st_uid == os.getuid(), '需个人独占目录')
    output.mkdir(mode=0o700)
    scripts = {p.name: digest(p) for p in (Path(__file__), Path(__file__).with_name('f019_org_cost.py'),
                                           Path(cases.__file__), Path(cases.sql.__file__))}
    result = dict(start=datetime.now().astimezone().isoformat(), baseline=PREVIOUS, candidate=args.sha256,
                  scripts=scripts, image=MYSQL, groups=[])
    with tempfile.TemporaryDirectory(dir=output, prefix='mysql-') as temp:
        lab = Lab(temp)
        try:
            role02.fresh(lab, secrets.token_hex(24))
            for empty in (True, False):
                if not empty:
                    seed(lab)
                for position, previous in enumerate((True, False, False, True), 1):
                    jar = BASE / 'server.jar' if previous else args.jar
                    check(digest(jar) == (PREVIOUS if previous else args.sha256), '服务包变动')
                    batch = dict(position=position, previous=previous, samples=[], shapes={}, heap=[])
                    result['groups'].append(batch)
                    with host(lab, jar, batch) as admin:
                        order = ('warehouse-1', 'chain-64')
                        for case in (('warehouse-0',) if empty else order if position <= 2 else order[::-1]):
                            group(lab, admin, case, batch)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收独占数据库')
                check(not success(run(['docker', 'ps', '-aq', '--filter', 'id=' + lab.s['container']]),
                                  '核对容器'), '容器未回收')
                print('PASS 复测独占库已回收', flush=True)
            result['end'] = datetime.now().astimezone().isoformat()
            with (output / 'control.json').open('x') as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
    check(all(digest(Path(__file__).parent / name) == sha for name, sha in scripts.items()), '助手变动')
    print('PASS 等量复测', digest(output / 'control.json'), flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--jar', type=Path, required=True)
    cli.add_argument('--sha256', required=True)
    cli.add_argument('--output', type=Path, required=True)
    try:
        execute(cli.parse_args())
    except (Exception, KeyboardInterrupt) as exc:
        print('FAIL', type(exc).__name__, [(Path(f.filename).name, f.lineno)
              for f in traceback.extract_tb(exc.__traceback__)], file=sys.stderr)
        sys.exit(1)
