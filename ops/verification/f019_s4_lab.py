"""F019 查询专项的本机实包入口。只接受受限目录新批次和显式核准过的服务、工具、构建输入。"""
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

from f019_cost import MYSQL, digest
from f019_org_cost import MANUAL, PREVIOUS, prepare
import role02
from t04_mysql import APP, Lab, check, run, success
from wp05_grant_cost import connections


def inputs(service, args):
    check(service.resolve() == service and service.is_dir(), '制品目录异常')
    for filename, expected in [('server.jar', args.sha256), ('tool.jar', args.tool), ('inputs.sha256', args.inputs)]:
        path = service / filename
        check(path.resolve() == path and digest(path) == expected, '实际制品不符')
    MANUAL.verify(APP, service / 'inputs.sha256')


def execute(args, case, fresh):
    service = args.backend
    inputs(service, args)
    prepare(service / 'server.jar', args.sha256)
    MANUAL.BACKEND = service
    output = args.output
    check(output.is_absolute() and output.resolve() == output and not output.exists()
          and output.parent.stat().st_uid == os.getuid() and output.parent.stat().st_mode & 0o077 == 0,
          '取证目录必须独占')
    output.mkdir(mode=0o700)
    imported = {Path(module.__file__).resolve() for module in tuple(sys.modules.values())
                if getattr(module, '__file__', None)}
    scripts = {p.name: digest(p) for p in sorted(imported) if p.parent == Path(__file__).resolve().parent}
    start = time.monotonic()
    result = dict(start=datetime.now().astimezone().isoformat(), jar=args.sha256, tool=args.tool, inputs=args.inputs,
                  previous=PREVIOUS, image=MYSQL, scripts=scripts, case=args.case, passed=False, released=False)
    try:
        with tempfile.TemporaryDirectory(dir=output, prefix='mysql-') as temp:
            lab = Lab(temp)
            try:
                if fresh:
                    role02.fresh(lab, secrets.token_hex(24))
                case(lab, service, result)
                result['connections'] = connections(lab)
                check(result['connections'] == (0, 0, 0), '退出仍有资源占用')
            finally:
                if lab.s.get('container'):
                    lab.assert_lab()
                    success(run(['docker', 'stop', lab.s['container']]), '回收本次独占库')
                    check(not success(run(['docker', 'ps', '-aq', '--filter', 'id='+lab.s['container']]),
                                      '核对本批容器'), '容器未回收')
                    result['released'] = True
                    print('CLEAN', args.case, flush=True)
        inputs(service, args)
        check(all(digest(Path(__file__).parent / name) == h for name, h in scripts.items()), '核验辅助脚本变动')
        result['passed'] = True
    finally:
        result.update(end=datetime.now().astimezone().isoformat(), seconds=round(time.monotonic()-start, 3))
        with (output / 'observed.json').open('x') as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        print('PASS' if result['passed'] else 'FAIL', args.case, result['seconds'],
              digest(output / 'observed.json'), flush=True)


def suite(cases, *, fresh=True):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--tool', required=True)
    parser.add_argument('--inputs', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('case', choices=sorted(cases))
    args = parser.parse_args()
    try:
        execute(args, cases[args.case], fresh)
    except (Exception, KeyboardInterrupt) as exc:
        # 不输出带路径实参的原始异常、凭据、日志或请求正文。
        print('FAIL', type(exc).__name__, [(Path(f.filename).name, f.lineno, f.name)
              for f in traceback.extract_tb(exc.__traceback__)], file=sys.stderr)
        sys.exit(1)
