"""L3 独立业务用例。必须从可信工程执行，只允许本机新装。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import traceback
from types import SimpleNamespace

from t04_r02 import FRESH, start, preview_server
from wp05_grant_cost import connections
import role02
import a22_cases as a22
import wh_cases as cases
import wp05_reliability_http as wp05
from time_01 import comments
from wh_inputs import APP, Refusal, browser_ready, candidate, digest, regular, require, tools
from wh_lab import Batch, RUNS, pending, prepare, recover, release

HELP = """WH-01 仅查东仓，WH-02 两仓可见仅改东，WH-03 两仓可见仅改西，WH-04 同名跨页、冲突与回执丢失。
A22-01 登记准备时失权恢复，A22-02 登记前关窗，A22-03 已登记执行前关窗。三例均需浏览器。
WP05-GOV 新协议岗位，WP05-SCOPE 范围与多来源，WP05-DENSE 高关联。沿用原样本，不含 Maven IT。
batch 指定一项或多项业务，逐例独占单库、记录退出，首败即停。不能替代双库、IT 或原协议验证。
仅限已批准的本机合成环境。每例写独立 tmpfs MySQL 8.4.13（2 CPU / 2 GiB）和短期私有目录，
JDK 21.0.6、Python 3.11+ -B、Docker、OpenSSL、S06 服务及开户工具、C01 实包、五项 SQL。
WH-04 另需整改页面、Vite、Node 22.16.0、Playwright、Chrome。说明见 docs/warehouse-verification.md。
python3 -B ops/verification/verify.py run --case WH-02 --candidate /绝对目录 --data ops/verification/warehouse.json
结果 .local/evidence/l3-verify-01/<批次>/summary.json。预检拒绝不建批，失败先查首败和回收状态，
未知写入不得重提。原进程已停且归属唯一时用 recover --batch 原批次号，只回收不续跑。"""
CHOICES = (*cases.CASES, 'WH-04', *a22.CASES, *wp05.BUSINESS)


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
    if case in wp05.BUSINESS:
        require(path is None, 'WP05 原专项只允许内置夹具')
        return None
    require(path is not None, '需要对应的合成样本')
    require(not path.is_relative_to(APP / '.local') and regular(path) and path.stat().st_size <= 512 and path.suffix == '.json', '需要独立的合成 JSON 原件')
    try:
        data = json.loads(path.read_text(), object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise Refusal('样本格式无效，请检查 JSON') from exc
    (a22 if case in a22.CASES else cases).validate(case, data)
    return data


def exercise(lab, base, case, data, timing):
    secret = secrets.token_hex(24)
    # 复用 ROLE-02 新装链，显式指向本批原件，不调用其历史对照入口。
    role02.m.DELIVERY = base / 'sql'
    role02.m.BACKEND = base
    mark = time.monotonic()
    role02.fresh(lab, secret)
    timing['install'] = round(time.monotonic() - mark, 3)
    lab.note(phase='登录与夹具', port=lab.s['port'])
    jar = base / 'server.jar'
    if case in wp05.BUSINESS:
        # 原专项自行启动服务、建立独立身份并查主库，无需再启动外层服务。
        lab.note(phase='WP05 实库业务', scenario=wp05.BUSINESS[case])
        mark = time.monotonic()
        try:
            comments(lab)
            wp05.business(lab, SimpleNamespace(jar=jar, it_repo=None), wp05.BUSINESS[case])
            lab.note(ledger=wp05.counts(lab), active=len(a22.pending(lab)))
        finally:
            timing['businessWithService'] = round(time.monotonic() - mark, 3)
        return
    runtime = (preview_server(lab, jar, base / 'page/dist', lab.work / 'preview', **role02.OPTIONS)
               if case == 'WH-04' or case in a22.CASES else start(lab, jar, FRESH))
    mark = time.monotonic()
    with runtime as (web, owner):
        timing['service'] = round(time.monotonic() - mark, 3)
        mark = time.monotonic()
        lab.note(service=web.port)
        owner.call('POST', '/api/auth/logout', expect=204)
        try:
            (a22 if case in a22.CASES else cases).execute(lab, web, case, data)
        except BaseException as exc:
            lab.note(first=failure(exc))
            if case in a22.CASES:
                try:
                    lab.note(observed=a22.counts(lab), active=len(a22.pending(lab)))
                except Exception:
                    lab.note(missing='授权主库事实未知，禁止重提')
            elif lab.record.get('target'):
                uid = lab.record['target']
                try:
                    lab.note(observed=lab.query(f"""SELECT version,read_mode,write_mode FROM reference_warehouse_scope
                        WHERE subject_id={uid}; SELECT COUNT(*) FROM audit_event WHERE module_code='warehouse'
                        AND action_code='scope.change' AND resource_id='{uid}' AND result='SUCCESS';
                        SELECT id,version,update_by FROM reference_warehouse ORDER BY id""", FRESH).splitlines())
                except Exception:
                    lab.note(missing='主库查证不可用，写入结果未知')
            raise
        finally:
            timing['business'] = round(time.monotonic() - mark, 3)


def inputs_for(case, base, browser, path):
    inputs = candidate(base, browser)
    if path is not None:
        inputs['sample'] = digest(path)
    else:
        inputs['fixture'] = wp05.BUSINESS[case]
    return inputs


def run_one(case, base, path=None, *, single_db=False):
    preflight = time.monotonic()
    require(APP == Path.cwd(), '请在独立 L3 副本根运行')
    os.umask(0o077)
    os.environ.update(TZ='Asia/Shanghai', CI='true')
    prepare()
    residue = pending()
    require(not residue, '先核对原批次残留 ' + str(residue))
    browser = case == 'WH-04' or case in a22.CASES
    data = sample(case, path)
    versions = tools(browser)
    inputs = inputs_for(case, base, browser, path)
    require(sample(case, path) == data, '样本预检期间变化')
    if browser:
        browser_ready()
    if os.getpgrp() != os.getpid():
        os.setpgid(0, 0)
    batch = secrets.token_hex(12)
    started = time.monotonic()
    timing = {'preflight': round(started - preflight, 3)}
    lab = Batch(batch, dict(case=case, purpose='business', timing=timing, reused='S06/C01 预制包' + ('、整改页面' if browser else ''),
                            measured='独占新装、真实授权与审计、' + ('浏览器' if browser else '员工 HTTP 读写'),
                            missing='未选用例与正式阶段门禁不在本批', inputs=inputs, versions=versions, passed=False, released=False,
                            start=datetime.now().astimezone().isoformat()))
    if single_db:
        lab.schemas = (FRESH,)
    print('BEGIN', case, lab.output.relative_to(APP), flush=True)
    try:
        lab.note(databases=lab.schemas)
        exercise(lab, base, case, data, timing)
        mark = time.monotonic()
        lab.note(phase='复核输入')
        require(inputs_for(case, base, browser, path) == inputs and tools(browser) == versions,
                '运行期间输入发生变化，结果无效')
        timing['recheck'] = round(time.monotonic() - mark, 3)
    except BaseException as error:
        if 'first' not in lab.record:
            lab.note(first=failure(error))
        else:
            if failure(error) != lab.record['first']:
                lab.note(exitError=failure(error))
    finally:
        mark = time.monotonic()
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
        timing['cleanup'] = round(time.monotonic() - mark, 3)
        passed = lab.record['released'] and not any(k in lab.record for k in ('first', 'connectionError', 'exitError', 'cleanupError'))
        lab.note(passed=passed, seconds=round(time.monotonic()-started, 3),
                 next='只覆盖所选例' if passed else '核对首败、缺证及残留，未知写不重提，仅补受影响项')
        print('PASS' if passed else 'FAIL', case, lab.record['seconds'], 'released', lab.record['released'],
              lab.record.get('first', {}), lab.record.get('cleanupError', {}))
    return 0 if passed else 1


def record_exit(case, base, path, single_db):
    """可选调用方只执行原单例一次。仅给本次 BEGIN 绑定的摘要追加独立退出记录。"""
    cmd = [sys.executable, '-B', __file__, 'run', '--case', case, '--candidate', str(base)]
    if path is not None:
        cmd.extend(['--data', str(path)])
    if single_db:
        cmd.append('--single-db')
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as child:
        first = child.stdout.readline()
        print(first, end='', flush=True)
        for line in child.stdout:
            print(line, end='', flush=True)
        status = child.wait()
    started = re.fullmatch(r'BEGIN [A-Z0-9-]+ \.local/evidence/l3-verify-01/([0-9a-f]{24})\n', first)
    if started and first.startswith('BEGIN ' + case + ' '):
        batch = started[1]
        summary = RUNS / batch / 'summary.json'
        if not regular(summary):
            raise OSError('批次摘要缺失，退出记录无法绑定')
        with (summary.parent / 'exit.json').open('x') as output:
            json.dump(dict(batch=batch, exit=status, sha256=digest(summary)), output)
        return (status if status >= 0 else 1), summary
    if status == 0:
        raise OSError('缺 BEGIN，无法取得本批退出证据')
    return (status if status >= 0 else 1), None


def batch(args):
    """先核全组选项，防止第二例缺样本时已经启动第一例。每例仍独立核验制品及回收。"""
    require(len(set(args.cases)) == len(args.cases), '同批用例重复，需要重复取证时请另起批次')
    require(bool(args.a22) == any(c in a22.CASES for c in args.cases), 'A22 用例与 --a22 样本须配套')
    require(not args.warehouse or any(c.startswith('WH-') for c in args.cases), '未选择仓库用例')
    paths = {}
    for case in args.cases:
        path = args.a22 if case in a22.CASES else None
        if case.startswith('WH-'):
            path = args.warehouse or Path(__file__).with_name('warehouse.json')
        paths[case] = path.absolute() if path else None
        sample(case, paths[case])
    import reconcile
    opts = [arg for case in args.cases for arg in ('--selected', case)]
    for case in args.need:
        opts.extend(('--need', case))
    summaries = []
    for index, case in enumerate(args.cases):
        try:
            status, summary = record_exit(case, args.candidate.absolute(), paths[case], True)
        except OSError as error:
            print('调用或退出取证失败，先查原批，不重提', failure(error), file=sys.stderr)
            status, summary = 1, None
        if summary:
            summaries.append(str(summary))
        if status:
            remaining = args.cases[index+1:]
            print('停止于', case, '退出', status, '未执行', remaining, file=sys.stderr)
            for key in remaining:
                opts.extend(('--not-run', key))
            break
    review = reconcile.main(opts + summaries, selection_only=not args.need)
    return status or review


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True, dest='action')
    run = sub.add_parser('run')
    run.add_argument('--case', required=True, choices=CHOICES)
    run.add_argument('--candidate', type=Path, required=True)
    run.add_argument('--data', type=Path, help='WH 和 A22 必填，WP05 使用原专项夹具')
    run.add_argument('--single-db', action='store_true', help='只建本例业务新库，不用于双库取证')
    run.add_argument('--record-exit', action='store_true', help='由外层调用方留本地 exit.json 供只读对账')
    group = sub.add_parser('batch', help='只跑指定业务，逐例单库隔离，保留退出记录')
    group.add_argument('cases', nargs='+', choices=CHOICES)
    group.add_argument('--need', action='append', choices=CHOICES, default=[],
                       help='独立应验项，可重复，仅用于批末核对。省略时只核已选项')
    group.add_argument('--candidate', type=Path, required=True)
    group.add_argument('--warehouse', type=Path, help='WH 样本，默认 warehouse.json')
    group.add_argument('--a22', type=Path, help='选择 A22 时必填')
    repair = sub.add_parser('recover')
    repair.add_argument('--batch', required=True)
    args = parser.parse_args()
    if args.action == 'batch' or (args.action == 'run' and args.record_exit):
        try:
            if args.action == 'batch':
                require(APP == Path.cwd(), '请在独立 L3 副本根运行')
                return batch(args)
            status, _ = record_exit(args.case, args.candidate.absolute(), args.data.absolute() if args.data else None,
                                    args.single_db)
            return status
        except Refusal as error:
            print('REFUSED', failure(error), file=sys.stderr)
            return 2
        except OSError as error:
            print('调用或退出取证失败，先查原批，不重提', failure(error), file=sys.stderr)
            return 1
    try:
        if args.action == 'recover':
            prepare()
            return recover(args.batch)
        return run_one(args.case, args.candidate.absolute(), args.data.absolute() if args.data else None,
                       single_db=args.single_db)
    except Exception as error:
        print('REFUSED', failure(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
