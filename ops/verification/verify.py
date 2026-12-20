"""L3 仓库授权单例。必须从可信工程执行，只允许本机新装。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
import traceback

from t04_r02 import FRESH, start, preview_server
from wp05_grant_cost import connections
import role02
import wh_cases as cases
from wh_inputs import APP, Refusal, browser_ready, candidate, digest, regular, require, tools
from wh_lab import Batch, pending, prepare, recover, release

HELP = """WH-01 仅查东仓，WH-02 两仓可见仅改东，WH-03 两仓可见仅改西，WH-04 同名跨页、冲突与回执丢失。
仅限已批准的本机合成环境。每例写独立 tmpfs MySQL 8.4.13（2 CPU / 2 GiB）和短期私有目录，
JDK 21.0.6、Python 3.11+ -B、Docker、OpenSSL、S06 服务及开户工具、C01 实包、五项 SQL。
WH-04 另需整改页面、Vite、Node 22.16.0、Playwright、Chrome。说明见 docs/warehouse-verification.md。
python3 -B ops/verification/verify.py run --case WH-02 --candidate /绝对目录 --data ops/verification/warehouse.json
结果 .local/evidence/l3-verify-01/<批次>/summary.json。预检拒绝不建批，失败先查首败和回收状态，
未知写入不得重提。原进程已停且归属唯一时用 recover --batch 原批次号，只回收不续跑。"""


def failure(error):
    trace = traceback.extract_tb(error.__traceback__)
    facts = dict(kind=type(error).__name__, location=[f'{Path(f.filename).name}:{f.lineno}' for f in trace[-5:]])
    if isinstance(error, cases.Mismatch):
        facts.update(error.facts)
    elif isinstance(error, Refusal):
        facts.update(step=str(error))
    else:
        status = re.search(r'expected (\d{3}), got (\d{3})', str(error))
        if status:
            facts.update(expected=int(status[1]), actual=int(status[2]))
        else:
            facts.update(expected='完成当前步骤并取得证据', actual='异常中止，后续未证')
    return facts


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), '样本字段重复，按示例修正')
    return dict(pairs)


def sample(case, path):
    require(not path.is_relative_to(APP / '.local') and regular(path) and path.stat().st_size <= 512 and path.suffix == '.json', '需要独立的合成 JSON 原件')
    data = json.loads(path.read_text(), object_pairs_hook=unique)
    cases.validate(case, data)
    return data


def exercise(lab, base, case, data):
    secret = secrets.token_hex(24)
    # 复用 ROLE-02 新装链，显式指向本批原件，不调用其历史对照入口。
    role02.m.DELIVERY = base / 'sql'
    role02.m.BACKEND = base
    role02.fresh(lab, secret)
    lab.note(phase='登录与夹具', databases=['t04run', FRESH], port=lab.s['port'])
    jar = base / 'server.jar'
    runtime = (preview_server(lab, jar, base / 'page/dist', lab.work / 'preview', **role02.OPTIONS)
               if case == 'WH-04' else start(lab, jar, FRESH))
    with runtime as (web, owner):
        lab.note(service=web.port)
        owner.call('POST', '/api/auth/logout', expect=204)
        try:
            cases.execute(lab, web, case, data)
        except BaseException as exc:
            lab.note(first=failure(exc))
            if lab.record.get('target'):
                uid = lab.record['target']
                try:
                    lab.note(observed=lab.query(f"""SELECT version,read_mode,write_mode FROM reference_warehouse_scope
                        WHERE subject_id={uid}; SELECT COUNT(*) FROM audit_event WHERE module_code='warehouse'
                        AND action_code='scope.change' AND resource_id='{uid}' AND result='SUCCESS';
                        SELECT id,version,update_by FROM reference_warehouse ORDER BY id""", FRESH).splitlines())
                except Exception:
                    lab.note(missing='主库查证不可用，写入结果未知')
            raise


def run_one(case, base, path):
    require(APP == Path.cwd(), '请在独立 L3 副本根运行')
    os.umask(0o077)
    os.environ.update(TZ='Asia/Shanghai', CI='true')
    prepare()
    residue = pending()
    require(not residue, '先核对原批次残留 ' + str(residue))
    browser = case == 'WH-04'
    data = sample(case, path)
    versions = tools(browser)
    inputs = candidate(base, browser)
    inputs['sample'] = digest(path)
    require(sample(case, path) == data, '样本预检期间变化')
    if browser:
        browser_ready()
    if os.getpgrp() != os.getpid():
        os.setpgid(0, 0)
    batch = secrets.token_hex(12)
    started = time.monotonic()
    lab = Batch(batch, dict(case=case, reused='S06/C01 预制包' + ('、整改页面' if browser else ''),
                            measured='独占新装、真实授权与审计、' + ('浏览器' if browser else '员工 HTTP 读写'),
                            missing='未选用例与正式阶段门禁不在本批', inputs=inputs, versions=versions, passed=False, released=False,
                            start=datetime.now().astimezone().isoformat()))
    print('BEGIN', case, lab.output.relative_to(APP), flush=True)
    try:
        exercise(lab, base, case, data)
        lab.note(phase='复核输入')
        require({**candidate(base, browser), 'sample': digest(path)} == inputs and tools(browser) == versions,
                '运行期间输入发生变化，结果无效')
    except BaseException as error:
        if 'first' not in lab.record:
            lab.note(first=failure(error))
        else:
            if failure(error) != lab.record['first']:
                lab.note(exitError=failure(error))
    finally:
        if lab.s.get('port'):
            try:
                value = connections(lab)
                lab.note(connections=value)
                cases.equal('运行连接、非空闲及活动事务', (0, 0, 0), value)
            except BaseException as error:
                lab.note(connectionError=failure(error))
        try:
            release(lab.record)
            lab.note(released=True)
        except BaseException as error:
            lab.note(cleanupError=failure(error))
        passed = lab.record['released'] and not any(k in lab.record for k in ('first', 'connectionError', 'exitError'))
        lab.note(passed=passed, seconds=round(time.monotonic()-started, 3),
                 next='只覆盖所选例' if passed else '核对首败、缺证及残留，未知写不重提，仅补受影响项')
        print('PASS' if passed else 'FAIL', case, lab.record['seconds'], 'released', lab.record['released'],
              lab.record.get('first', {}), lab.record.get('cleanupError', {}))
    return 0 if passed else 1


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True, dest='action')
    run = sub.add_parser('run')
    run.add_argument('--case', required=True, choices=[*cases.CASES, 'WH-04'])
    run.add_argument('--candidate', type=Path, required=True)
    run.add_argument('--data', type=Path, required=True)
    repair = sub.add_parser('recover')
    repair.add_argument('--batch', required=True)
    args = parser.parse_args()
    try:
        if args.action == 'recover':
            prepare()
            return recover(args.batch)
        return run_one(args.case, args.candidate.absolute(), args.data.absolute())
    except Exception as error:
        print('REFUSED', failure(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
