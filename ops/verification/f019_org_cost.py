"""F019 S2b/c 组织对照。使用 R03 已核实的合成库方案，逐次新建独占 MySQL 和回环 JVM。"""
import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import traceback
from unittest.mock import patch
from zipfile import ZipFile

import f019_cost_cases as cases
import f019_cost_sql as sql
import role02
from f019_cost import MYSQL, digest
from t03_http import server
from t04_mysql import APP, IMAGE, LOGIN, Lab, check, run, success
from t04_r02 import FRESH
from t05 import UNITS, WAREHOUSES
from wp05_auth import without_system_permission
from wp05_grant_cost import connections
from wp05_reliability_client import GrantBrowser, request

BASE = APP / '.local/role02-20261220/r03/backend21'
PREVIOUS = '8dde65caf1c1cda04cca514a8a0ecaf65c8472c99198e3662228d9a1ea0a0e62'
MANUAL = role02.m
ROUNDS = 30


def prepare(jar, expected):
    """核实封存 R03、部署包、镜像、显式指定的本地候选实包，不依赖当前前端。"""
    check(not sys.flags.optimize and APP == Path.cwd(), '请从应用仓根执行')
    check(not any(k.startswith(('SPRING_', 'PLATFORM_', 'REFERENCE_')) or
                  k in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS') for k in os.environ),
          '拒绝外部运行覆盖')
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    role02.a.entry.configure()
    MANUAL.BACKEND = BASE
    frozen = APP / '.local/role02-final/platform-reference-app'
    MANUAL.verify(frozen.parent, frozen / 'docs/evidence/role02/manual.sha256')
    MANUAL.verify(frozen, BASE / 'inputs.sha256')
    for name in ('server.jar', 'tool.jar', 'inputs.sha256'):
        original = BASE / name
        check(original.resolve() == original and digest(original) == digest(frozen / original.relative_to(APP)),
              'R03 版本不符')
    check(digest(BASE / 'server.jar') == PREVIOUS, '对照不符')
    MANUAL.verify(MANUAL.DELIVERY, MANUAL.DELIVERY / 'checksums.sha256')
    java = Path(os.environ['JAVA_HOME']) / 'bin/java'
    version = run([java, '-version'])
    check(version.returncode == 0 and '"21.0.6"' in version.stderr, 'JDK 不符')
    image = success(run(['docker', 'image', 'inspect', IMAGE, '--format', '{{.Id}}']), '核验镜像')
    check(image == MYSQL and jar.resolve() == jar and jar.is_file() and digest(jar) == expected, '候选或镜像不符')
    with ZipFile(jar) as package:
        check('BOOT-INF/classes/application-local.yml' not in package.namelist(), '仅测正式后端')
    print('PASS 受控服务', expected, flush=True)


@contextmanager
def host(lab, jar, result, **overrides):
    """仅跟踪本次启动的正式 JVM。100 ms 采样堆内存，不将采样上界当作实际分配总量。"""
    pids = []
    popen = subprocess.Popen

    def capture(command, **options):
        process = popen(command, **options)
        if command == [lab.java, '-jar', str(jar)]:
            pids.append(process.pid)
        return process

    with patch.object(subprocess, 'Popen', capture), server(
            lab, str(jar), FRESH, PLATFORM_AUTH_ACCESS_TTL='20m', **role02.OPTIONS, **overrides) as web:
        check(len(pids) == 1, '应为唯一回环服务进程')
        admin = GrantBrowser(web, LOGIN, lab.s['first'])
        jstat = Path(os.environ['JAVA_HOME']) / 'bin/jstat'
        with tempfile.TemporaryFile(dir=lab.work, mode='w+t') as stream:
            proc = popen([jstat, '-gc', str(pids[0]), '100'], stdout=stream, stderr=subprocess.DEVNULL)
            try:
                yield admin
                admin.call('POST', '/api/auth/logout', expect=204)
            finally:
                proc.terminate()
                proc.wait(timeout=10)
            stream.seek(0)
            names = stream.readline().split()
            used = [names.index(k) for k in ('S0U', 'S1U', 'EU', 'OU')]
            samples = [sum(float(row[k]) for k in used) for line in stream
                       if len(row := line.split()) == len(names)]
            result['heap'].append(dict(samples=len(samples), maxKiB=max(samples)))
    check(connections(lab) == (0, 0, 0), '退出后仍有服务连接或事务')


def row_wait(lab):
    values = lab.query("""SELECT VARIABLE_NAME, VARIABLE_VALUE FROM performance_schema.global_status
        WHERE VARIABLE_NAME IN ('Innodb_row_lock_time', 'Innodb_row_lock_waits') ORDER BY VARIABLE_NAME""")
    stats = [int(row.split('\t')[1]) for row in values.splitlines()]
    check(len(stats) == 2, '缺少行锁等待资料')
    return stats


def measure_reads(lab, admin, result):
    def empty(payload):
        check(payload['totalItems'] == 0 and not payload['items'], '空仓不符')

    # 复用 S0a 的二十仓、按钮、树序、越界与逐行断言。每个标准成功组单独保留 30 次。
    with patch.object(cases, 'ROUNDS', ROUNDS):
        cases.measure(lab, admin, result, 'warehouse-0', WAREHOUSES + '?pageNumber=1&pageSize=20', empty)
        cases.organization(lab, admin, result)
    path = WAREHOUSES + '?pageNumber=1&pageSize=20'
    with without_system_permission(lab, 'warehouse:read'):
        before = sql.snapshot(lab)
        request(admin, 'GET', path, expect=403)
        denied = sql.delta(before, sql.snapshot(lab), result['shapes'])
        check(not {'unit', 'children', 'warehousePage', 'warehouseCount'}.intersection(denied['byKind']),
              '仓库拒绝时读取了组织或列表')
        result['denied'] = denied
    check(len(request(admin, 'GET', path)['items']) == 20, '恢复权限后仓库不可用')
    plans = []
    for fields, where, order in [('id,name', 'id', 'id'), ('*', 'parent_id', 'parent_id,sort_order,id')]:
        keys = ','.join(str(i) for i in range(2, 22 if where == 'id' else 102))
        limit = '' if where == 'id' else ' LIMIT 1'
        plan = lab.query(f'EXPLAIN SELECT {fields} FROM organization_unit WHERE scope_id=0 AND '
                         f'{where} IN ({keys}) ORDER BY {order}{limit}', FRESH).split('\t')
        check(len(plan) == 12, '计划字段不符')
        plans.append(dict(key=plan[6], access=plan[4], rows=plan[9], extra=plan[11]))
    result['plans'] = plans


def move(lab, admin, result):
    """在宽树容量实验结束后固定 1,001 个移动节点。按响应核查版本、落库父级、同事务审计和锁窗口。"""
    lab.assert_lab()
    lab.query('UPDATE organization_unit SET parent_id=NULL WHERE id BETWEEN 1002 AND 4097 AND scope_id=0', FRESH)
    check(lab.query('SELECT COUNT(*) FROM organization_unit WHERE parent_id=1', FRESH) == '1000', '移动范围不符')
    check(lab.query('SELECT COUNT(*) FROM organization_audit', FRESH) == '0', '非空组织审计')
    version = 1
    elapsed, locks, waits = [], [], []
    for index in range(-4, ROUNDS):
        parent = str(1002 + index % 2)
        csrf = admin.call('GET', '/api/auth/csrf')['token']
        # 只对独占库开启数值事件，必须和摘要计数一致。每轮单独核对以防历史环形缓冲区覆盖。
        trace = {}
        with sql.trace(lab, result['shapes'], trace):
            start = time.perf_counter_ns()
            change = request(admin, 'PUT', UNITS + '/1/move', dict(version=version, parentId=parent),
                             csrf=csrf, timeout=30)
            elapsed.append(round((time.perf_counter_ns() - start) / 1e6, 3))
        version += 1
        check(change['id'] == '1' and change['version'] == version, '移动返回错误')
        actual = lab.query('SELECT parent_id,version FROM organization_unit WHERE id=1;'
                           'SELECT COUNT(*) FROM organization_audit WHERE unit_id=1', FRESH).split()
        check(actual == [parent, str(version), str(version - 1)], '主库或审计不符')
        # 取加锁语句结束至同一连接下次提交开始的保守窗口，另列加锁语句耗时。均不等同于竞争等待。
        window = lab.query("""SELECT MIN(c.TIMER_START)-s.TIMER_END,s.TIMER_WAIT
            FROM performance_schema.events_statements_history_long s
            JOIN performance_schema.events_statements_history_long c
              ON s.THREAD_ID=c.THREAD_ID AND s.EVENT_ID < c.EVENT_ID AND c.DIGEST_TEXT='COMMIT'
            WHERE s.DIGEST_TEXT LIKE '%organization_write_lock%' AND s.DIGEST_TEXT LIKE '%FOR UPDATE%'
            GROUP BY s.THREAD_ID,s.EVENT_ID,s.TIMER_END,s.TIMER_WAIT""").split()
        check(len(window) == 2, '缺少作用域锁窗口')
        locks.append(round(int(window[0]) / 1e9, 3))
        waits.append(round(int(window[1]) / 1e9, 3))
    result['move'] = dict(warm=elapsed[:4], httpMs=elapsed[4:], scopeToCommitMs=locks[4:],
                          acquireStatementMs=waits[4:], lastTrace=trace, audits=version-1)
    check(connections(lab)[1:] == (0, 0), '写入结束后仍有活动事务')
    print('PASS 作用域锁与移动', version-1, flush=True)


def large_pages(lab, admin, result):
    """独立配置大页测试只验证边界和真实查询数量，单列，不与默认配置时延混算。"""
    lab.assert_lab()
    lab.query("""INSERT INTO reference_warehouse(code,name,organization_id,enabled,version,
                create_time,create_by,update_time,update_by)
        SELECT CONCAT('Additional',id),name,id,1,1,NOW(6),12344,NOW(6),12344 FROM organization_unit
        WHERE scope_id=0 AND id BETWEEN 21 AND 101 ORDER BY id""", FRESH)
    for count in (100, 101):
        path = WAREHOUSES + f'?pageNumber=1&pageSize={count}'
        before = sql.snapshot(lab)
        page = request(admin, 'GET', path, timeout=30)
        cost = sql.delta(before, sql.snapshot(lab), result['shapes'])
        records = [(v['organizationId'], v['organizationName'], v['canEdit'], v['canToggle'])
                   for v in page['items']]
        check(page['totalItems'] == 101 and records == [(str(i), '部门' + str(i), True, True)
              for i in range(101, 101 - count, -1)], '跨批顺序或名称错误')
        result['largePages'][count] = cost
        print('PASS 大页', count, 'SELECT', cost['selects'], flush=True)


def execute(args):
    prepare(args.jar, args.sha256)
    if args.check:
        return
    output = args.output
    check(output.is_absolute() and output.resolve() == output and not output.exists()
          and output.parent.stat().st_uid == os.getuid() and output.parent.stat().st_mode & 0o077 == 0,
          '取证目录必须独占')
    output.mkdir(mode=0o700)
    imported = {Path(module.__file__).resolve() for module in tuple(sys.modules.values())
                if getattr(module, '__file__', None)}
    scripts = {p.name: digest(p) for p in sorted(imported) if p.parent == Path(__file__).resolve().parent}
    result = dict(start=datetime.now().astimezone().isoformat(), jar=args.sha256, image=MYSQL, rounds=ROUNDS,
                  samples=[], shapes={}, heap=[], largePages={}, scripts=scripts)
    with tempfile.TemporaryDirectory(dir=output, prefix='mysql-') as temp:
        lab = Lab(temp)
        try:
            role02.fresh(lab, secrets.token_hex(24))
            with host(lab, args.jar, result) as admin:
                before = row_wait(lab)
                measure_reads(lab, admin, result)
                move(lab, admin, result)
                result['waitMsCount'] = [b-a for a, b in zip(before, row_wait(lab), strict=True)]
            with host(lab, args.jar, result, PLATFORM_PAGINATION_MAX_PAGE_SIZE='101') as admin:
                large_pages(lab, admin, result)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本次独占数据库')
                check(not success(run(['docker', 'ps', '-aq', '--filter', 'id=' + lab.s['container']]),
                                  '核对容器'), '容器未回收')
                print('PASS 独占库已回收', flush=True)
            result['end'] = datetime.now().astimezone().isoformat()
            with (output / 'observed.json').open('x') as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
    check(digest(args.jar) == args.sha256, '计量期间制品改变')
    check(all(digest(Path(__file__).parent / name) == sha for name, sha in scripts.items()),
          '计量期间辅助脚本变动')
    print('PASS 取证', digest(output / 'observed.json'), flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--jar', type=Path, default=BASE / 'server.jar')
    cli.add_argument('--sha256', default=PREVIOUS)
    cli.add_argument('--output', type=Path, required=True)
    cli.add_argument('--check', action='store_true')
    try:
        execute(cli.parse_args())
    except (Exception, KeyboardInterrupt) as exc:
        print('FAIL', type(exc).__name__, [(Path(f.filename).name, f.lineno)
              for f in traceback.extract_tb(exc.__traceback__)], file=sys.stderr)
        sys.exit(1)
