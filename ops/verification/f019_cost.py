"""S0a 服务端实测。仅运行指定 review-04 实包与自建临时库，不接受地址、凭据或制品路径。"""
import argparse
from contextlib import redirect_stdout
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import traceback
from types import SimpleNamespace
from unittest.mock import patch

import f019_cost_sql as sql
import ux_r3_cost as original
import ux_r3_manual as entry
from t03_http import server
from t04_mysql import APP, IMAGE, LOGIN, Lab, check, run, success
from t04_r02 import FRESH
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, GrantBrowser, request
from wp05_reliability_http import counts


ROOT = APP / '.local/evidence/wp05-f019-a'
JAR = '6c3acd6feee168331622fd7e268c168294e47f21b8cd199dbccc128935d756aa'
MYSQL = 'sha256:07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b'


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inputs():
    """服务端独立复跑，保留原清单、JAR 源输入、SQL 和工具核对。无需读取正在开发的页面源码。"""
    entry.configure()
    manual = entry.manual
    index = manual.EVIDENCE / 'manual.sha256'
    manual.verify(APP.parent, index)
    manual.verify(APP, manual.BACKEND / 'inputs.sha256')
    manual.verify(manual.DELIVERY, manual.DELIVERY / 'checksums.sha256')
    java = Path(os.environ['JAVA_HOME']) / 'bin/java'
    version = run([java, '-version'])
    check(version.returncode == 0 and '"21.0.6"' in version.stderr, 'JDK 不符')
    image = success(run(['docker', 'image', 'inspect', IMAGE, '--format', '{{.Id}}']), '核验镜像')
    check(digest(manual.BACKEND / 'server.jar') == JAR and image == MYSQL, '镜像或服务包不符')
    check(not any(k.startswith(('SPRING_', 'PLATFORM_', 'REFERENCE_')) or
                  k in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS') for k in os.environ),
          '拒绝外部运行覆盖')
    return manual


def history(lab, manual, suite, result):
    """沿用原实包、样本、预热、顺序、逐项回执和深页断言。在同一稳态边界旁路采集摘要。"""
    measure, snapshot = original.measure, original.snapshot

    def measured(source, admin, previous, case, page=1, **options):
        windows = []

        def collect(instance, db):
            check(instance is lab and db == FRESH, '非本轮业务库')
            windows.append(sql.snapshot(lab))
            return snapshot(instance, db)

        with patch.object(original, 'snapshot', collect), redirect_stdout(io.StringIO()) as out:
            measure(source, admin, previous, case, page, **options)
        row = json.loads(out.getvalue())
        row['cost'] = sql.delta(*windows, result['shapes'])
        check(row['cost']['selects'] == original.ROUNDS * row['perRequest']['selects'], '查询总数不符')
        if case == 'repeat20':
            ledger = counts(lab)
            row['trace'] = {}
            with sql.trace(lab, result['shapes'], row['trace']):
                sample = request(admin, 'GET', OPS + '/history')
            check(len(sample['items']) == 20 and not sample['hasNext'] and ledger == counts(lab),
                  '单次核对失败')
        result['samples'].append(row)
        print(case, page, 'HTTP 中位毫秒', row['medianMs'], 'SELECT/次', row['perRequest']['selects'], flush=True)
        if case == 'protected10000':
            from f019_cost_cases import additional_subjects
            additional_subjects(lab, admin)
            measured(lab, admin, False, 'protected10126')

    with patch.object(original, 'measure', measured):
        original.exercise(lab, manual, False, {'history': None, 'protected': 10000}[suite])


def exercise(lab, manual, suite, result):
    if suite in ('history', 'protected'):
        history(lab, manual, suite, result)
        return
    manual.launch(lab)
    lab.assert_lab()
    lab.s['first_id'] = 12344
    lab.save()
    lab.provision(manual.DELIVERY)
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(20)
    args = SimpleNamespace(jar=manual.BACKEND / 'server.jar', tool=manual.BACKEND / 'tool.jar')
    manual.deploy(lab, args)
    if suite == 'mixed':
        from f019_cost_mixed import mixed
        mixed(lab, args.jar, result)
        return
    from f019_cost_cases import organization
    with server(lab, str(args.jar), FRESH, PLATFORM_AUTH_ACCESS_TTL='20m',
                JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as web:
        organization(lab, GrantBrowser(web, LOGIN, lab.s['first']), result)


def execute(suite):
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    manual = inputs()
    check(ROOT.resolve() == ROOT, '拒绝链接目录')
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(ROOT.stat().st_mode & 0o077 == 0 and ROOT.stat().st_uid == os.getuid(), '非私有目录')
    folder = Path(tempfile.mkdtemp(dir=ROOT, prefix=f's0a-{suite}-'))
    print('新批次', folder.name, flush=True)
    result = dict(suite=suite, start=datetime.now().astimezone().isoformat(), jar=JAR, image=MYSQL,
                  manifest=digest(manual.EVIDENCE / 'manual.sha256'), shapes={}, samples=[],
                  scripts={p.name: digest(p) for p in sorted(Path(__file__).parent.glob('f019_cost*.py'))})
    with tempfile.TemporaryDirectory(dir=folder, prefix='mysql-') as work:
        lab = Lab(work)
        try:
            exercise(lab, manual, suite, result)
            check(connections(lab) == (0, 0, 0), '退出后连接或事务未归零')
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本次独占容器')
                check(not success(run(['docker', 'ps', '-aq', '--filter', 'id=' + lab.s['container']]),
                                  '核验容器回收'), '仍有本批实例')
                print('已回收本批独占容器', flush=True)
    result['end'] = datetime.now().astimezone().isoformat()
    with (folder / 'samples.json').open('x', encoding='utf-8') as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', choices=('history', 'protected', 'organization', 'mixed'))
    try:
        execute(parser.parse_args().suite)
    except (Exception, KeyboardInterrupt) as error:
        # 不回显异常文本、库路径、回执、凭据或语句。
        print('未完成', type(error).__name__,
              [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.__traceback__)],
              file=sys.stderr)
        sys.exit(1)
