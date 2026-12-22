"""只读核对显式选项。0 仅表示未发现所查差异，1 有待核项，2 输入或读取失败。"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from a22_cases import CASES as A22, window_check
from baseline import compare
from wh_cases import CASES as WH_HTTP, Mismatch
from wp05_checks import checks
from wp05_reliability_http import BUSINESS
from wh_inputs import (BROWSER, PAGE, PINS, PROGRAM, RUNTIME, S06, Refusal, digest, manifest,
                       platform_jars, program_digest, regular)

WH = set(WH_HTTP) | {'WH-04'}
# 只试点历史 S06 两种步骤。可信来源是交付修订中的原表，目录名不能标识批次。
JVM = {'server': 0, 'missing-user': 1}
CASES = WH | set(A22) | set(BUSINESS)
KEYS = CASES | {f'{jdk}:{step}' for jdk in ('17', '21') for step in JVM}


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('字段重复')
    return dict(pairs)


def read(path):
    if not regular(path.absolute()) or path.stat().st_size > 2_000_000:
        raise ValueError('非独立小文件')
    return path.read_bytes()


def json_file(path):
    data = read(path)
    return json.loads(data, object_pairs_hook=unique), sha256(data).hexdigest()


def identities(notes):
    try:
        program = program_digest()
    except Refusal:
        notes.append('验证程序与本地清单不一致，须先核对程序差异')
        program = None
    return dict(server=PINS['server.jar'], tool=PINS['tool.jar'], platform=digest(S06 / 'embedded.tsv'),
                sql=PINS['sql/manifest.txt'], source=digest(S06 / 'inputs.sha256'), program=program)


def counts(values, expected):
    return values == expected and all(type(n) is int for n in values)


def warehouse(item, issues):
    """复核摘要中的独立观察，场景预期沿用原仓库用例。"""
    case = item['case']
    browser = case == 'WH-04'
    stores = item.get('stores', {})
    if (not isinstance(stores, dict) or not all(re.fullmatch('[1-9][0-9]*', stores.get(k, '')) for k in '东西')
            or stores['东'] == stores['西']):
        issues.append('仓库标识缺证或冲突')
        return
    visible, editable = ('东西', '西') if browser else WH_HTTP[case][2:4]
    items = [('W' if k in editable else 'Q') + stores[k] for k in visible]
    chain = [['NONE', 'NONE', []]]
    if browser:
        chain.append(['ALL', 'NONE', []])
    chain.append(['SPECIFIED', 'SPECIFIED' if editable else 'NONE', items])
    if (item.get('scope') != chain or item.get('confirmation') != 'CHECK' or
            not counts([item.get(k) for k in ('audit', 'registrationDelta', 'terminalDelta')], [len(chain)-1, 0, 0])):
        issues.append('仓库主库范围、审计或办理增量缺证或冲突')
    if item.get('visible') != [stores[k] for k in visible] or item.get('editable') != [stores[k] for k in editable]:
        issues.append('员工可见或可改范围缺证或冲突')
    if browser:
        w = item.get('window', {})
        if not counts([item.get('conflictVersion'), item.get('conflictAudit')], [1, 1]):
            issues.append('冲突后主库观察缺证或冲突')
        if (not counts([w.get(k) for k in ('started', 'delivered', 'received')], [1, 1, 0]) or
                w.get('controls') != ['0', '0'] or w.get('method') != 'PUT' or not item.get('target') or
                w.get('target') != item['target'] or
                w.get('serverStatus') != 200 or w.get('conflict') != 409 or w.get('simulatedRead') != 503 or
                not w.get('begin') or not w.get('end') or w.get('parentPending') is not True or
                w.get('falseSuccess') is not False or 'failure' in w):
            issues.append('仓库冲突或单次提交窗口缺证或冲突')
        return
    if case == 'WH-01' and item.get('hidden') != dict(filterTotal=0, tailTotal=1, tailSize=0, detail=[403, 403]):
        issues.append('隐藏仓与尾页观察缺证或冲突')
    for name in '东西':
        write = item.get('writes', {}).get(name, {})
        allow = name in WH_HTTP[case][4]
        pair = write.get('version')
        if (write.get('status') != (200 if allow else 403) or not isinstance(pair, list) or len(pair) != 2
                or not all(isinstance(n, str) and n.isdecimal() for n in pair)
                or int(pair[1]) - int(pair[0]) != int(allow) or not write.get('updateBy')
                or write['updateBy'] != item.get('target' if allow else 'actor')):
            issues.append(name + '仓写入终态缺证或冲突')


def observations(item, issues):
    case = item['case']
    if item.get('released') is not True:
        issues.append('未证回收')
    for key in ('first', 'connectionError', 'exitError', 'cleanupError', 'recovery'):
        if key in item:
            issues.append(key)
    if item.get('passed') is not True:
        issues.append('未通过或未完成')
    if not counts(item.get('connections'), [0, 0, 0]):
        issues.append('连接未清或缺证')
    if case in BUSINESS:
        ledger = item.get('ledger')
        if item.get('scenario') != BUSINESS[case] or item.get('inputs', {}).get('fixture') != BUSINESS[case]:
            issues.append('专项夹具错配')
        if (not isinstance(ledger, list) or len(ledger) != 5 or
                not all(type(value) is int and value >= 0 for value in ledger) or
                not ledger[3] or ledger[3] != ledger[4] or not counts([item.get('active')], [0])):
            issues.append('专项主库计数缺失或未结清')
    elif case in A22:
        w = item.get('window', {})
        try:
            window_check(case, w)
        except Mismatch as error:
            issues.append(error.facts['step'] + '缺证或冲突')
        if w.get('control') == [1, 1] and not counts(w['control'], [1, 1]):
            issues.append('对照计数类型冲突')
        if not w.get('notice') or not w.get('pausedAt'):
            issues.append('提示或受控时点缺证')
        if not all(k in item for k in ('delta', 'active', 'unchanged')):
            issues.append('主库或独立回读缺证')
        elif (not counts(item['delta'], [0, 0, 0, A22[case], 0]) or not counts([item['active']], [A22[case]])
              or item['unchanged'] is not True):
            issues.append('主库或回读冲突')
        if A22[case] and item.get('sameOperation') is not True:
            issues.append('同号缺证')
    else:
        warehouse(item, issues)
    if case in A22 or case == 'WH-04':
        names = [case + '.png'] if case in A22 else ['conflict.png', 'employee.png', 'lost.png', 'same-name.png']
        if not all(re.fullmatch('[0-9a-f]{64}', item.get('images', {}).get(name, '')) for name in names):
            issues.append('缺截图索引或摘要')


def collect_exit(exits, path, owner=None):
    row, _ = json_file(path)
    batch = row['batch']
    if (not re.fullmatch('[a-f0-9]{24}', batch) or type(row.get('exit')) is not int
            or not re.fullmatch('[a-f0-9]{64}', row['sha256'])):
        raise ValueError('退出记录结构无效')
    # 同目录退出记录只属于该摘要，不允许错配后转给另一个批次。
    exits[owner or batch].add((batch, row['sha256'], row['exit']))


def business(paths, reuse, exit_paths, notes, found):
    """先按批次归并全部来源，再核事实。相同内容不重复计数，冲突批次不参与覆盖。"""
    batches = defaultdict(dict)
    sources = defaultdict(set)
    exits = defaultdict(set)
    duplicates = Counter()
    declared = set()
    for path in exit_paths:
        collect_exit(exits, path)
    if sum(map(len, exits.values())) < len(exit_paths):
        notes.append('外层退出记录重复引用，按相同事实计一次')
    for kind, files in (('本轮', paths), ('声明复用', reuse)):
        for path in files:
            item, fingerprint = json_file(path)
            case, batch = item['case'], item['batch']
            if case not in CASES or not re.fullmatch('[a-f0-9]{24}', batch):
                raise ValueError('未知用例或批次')
            if kind == '声明复用':
                declared.add(case)
            if fingerprint in batches[batch]:
                duplicates[batch] += 1
            batches[batch][fingerprint] = item
            sources[batch].add(kind)
            local = path.parent / 'exit.json'
            if path.name == 'summary.json' and local.exists():
                collect_exit(exits, local, batch)

    fixed = identities(notes) if batches else {}
    reused, attempts = set(), defaultdict(list)
    for batch, variants in sorted(batches.items()):
        records = exits.pop(batch, set())
        if duplicates[batch]:
            notes.append(f'{batch} 重复引用 {duplicates[batch]} 次，相同摘要计一次')
        if len(variants) > 1 or len(sources[batch]) > 1 or len(records) > 1:
            reason = ('同批内容冲突' if len(variants) > 1 else
                      '本轮与复用冲突' if len(sources[batch]) > 1 else '外层退出记录冲突')
            for fingerprint, item in sorted(variants.items()):
                notes.append(f"{item['case']}/{batch} {fingerprint[:12]} {reason}，整批不采信")
            continue
        (fingerprint, item), = variants.items()
        kind, = sources[batch]
        case = item['case']
        ref = f'{kind} {case}/{batch}'
        issues = []
        purpose = item.get('purpose')
        if purpose != 'business':
            issues.append('演练' if purpose == 'drill' or item.get('phase', '').startswith('演练') else '历史用途待核')
        observations(item, issues)
        if not records:
            issues.append('缺外层退出记录')
        else:
            (owner, sha, status), = records
            if owner != batch or sha != fingerprint:
                issues.append('退出记录错配')
            if status != 0:
                issues.append(f'退出异常 {status}')
        expected = fixed.copy()
        versions = item.get('versions', {})
        required = RUNTIME
        if case in A22 or case == 'WH-04':
            expected.update(web=PAGE['page/web.sha256'], webInputs=PAGE['page/inputs.sha256'])
            required = RUNTIME | BROWSER
        if (any(versions.get(k) != v for k, v in required.items()) or not versions.get('openssl')
                or not re.fullmatch(r'3\.(1[1-9]|[2-9]\d)\.\d+', versions.get('python', ''))):
            issues.append('运行环境缺证或冲突')
        inputs = item.get('inputs', {})
        for key, value in expected.items():
            if value is None or inputs.get(key) != value:
                issues.append(key + ('差异' if key in inputs else '缺证'))
        sample = BUSINESS.get(case, inputs.get('sample', ''))
        if case not in BUSINESS and not re.fullmatch('[0-9a-f]{64}', sample):
            sample = '-'
            issues.append('样本缺证')
        mode = {('t04matrix',): '独立单库', ('t04run', 't04matrix'): '双库'}.get(tuple(item.get('databases', ())))
        if not mode:
            issues.append('库范围待核')
        print(ref, '样本', sample[:12], mode or '未知库', '声明结果', item.get('passed') is True)
        if issues:
            notes.append(ref + ' ' + '、'.join(issues))
        if purpose == 'business':
            if kind == '本轮':
                found.add(case)  # 关联到执行，不表示成功。
            elif not issues:
                reused.add(case)
            start = datetime.fromisoformat(item['start']) if item.get('start') else None
            failed = item.get('passed') is False or 'first' in item or any(exit_code for _, _, exit_code in records)
            attempts[case].append((start, batch, failed))
    for case, runs in sorted(attempts.items()):
        if len(runs) > 1:
            times = {t for t, _, _ in runs if t and t.tzinfo}
            order = sorted(runs) if len(times) == len(runs) else []
            sequence = ' → '.join(b + ('（失败或中断）' if failed else '') for _, b, failed in order)
            notes.append(f'{case} 多次尝试，核对首败与复验关联 ' + (sequence or '时序待核'))
            reused.discard(case)
    for batch in sorted(exits):
        notes.append(batch + ' 退出记录未关联到输入批次')
    return reused, declared - reused


def jvm(folder, chosen, notes, found):
    """固定历史切片。两张表分别封存，按 JDK 核 server，不能按所在目录归批。"""
    table = read(folder / 'verification.tsv')
    summary = read(folder / 'summary.tsv')
    bound = (sha256(table).hexdigest() == '7ce4080b319ff47d10e95b9ddb413885877df7a52be6f3a5228a70165297dfb8'
             and sha256(summary).hexdigest() == '56ab4b4b434355c64fadd3ea341936f54406cd49037658a5be6365f2fa29e7d8')
    if not bound:
        notes.append('S06 两表来源不匹配，仅列差异，不能关联候选')
    for line, row in enumerate(csv.DictReader(summary.decode().splitlines(), delimiter='\t'), 2):
        if row['module'] == 'server' and row['jdk'] in ('17', '21'):
            if not re.fullmatch('[a-f0-9]{64}', row['newJarSha256']):
                raise ValueError('制品摘要缺失')
            print(f"summary.tsv:{line}", row['jdk'], 'server', row['newJarSha256'][:12])
    seen = set()
    for line, row in enumerate(csv.DictReader(table.decode().splitlines(), delimiter='\t'), 2):
        key = row['JDK'] + ':' + row['step']
        if key not in chosen:
            continue
        ref = f'verification.tsv:{line} {key}'
        if key in seen:
            notes.append(ref + ' 重复步骤')
        seen.add(key)
        actual, expected = int(row['exit']), JVM[row['step']]
        print(ref, '退出', actual)
        if actual != expected:
            notes.append(ref + f' 预期退出{expected} 实测{actual}')
        elif expected:
            notes.append(ref + ' 待核指定拒绝原因，参见 S4 verification.md 及原日志')
        if bound:
            found.add(key)


def program_changes(previous, notes):
    if not regular(previous) or not regular(PROGRAM) or previous.stat().st_size > 2_000_000:
        raise ValueError('清单不可用')
    old, new = manifest(previous), manifest(PROGRAM)
    print('清单', digest(previous)[:12], '→', digest(PROGRAM)[:12])
    for name in sorted(old.keys() | new.keys()):
        if (not re.fullmatch(r'ops/verification/[a-zA-Z0-9_.-]+', name)
                or any(not re.fullmatch('[a-f0-9]{64}', m[name]) for m in (old, new) if name in m)):
            raise ValueError('非验证程序清单')
        if old.get(name) == new.get(name):
            continue
        file = Path(name).name
        if file.startswith('test_'):
            hint = '工具自测'
        elif file in {'reconcile.py', 'baseline.py', 'wp05_checks.py'}:
            hint = '只读对账'
        elif file == 'wh_browser.mjs':
            hint = 'WH-04'
        elif file.startswith('a22_'):
            hint = 'A22'
        elif file in {'verify.py', 'wh_inputs.py', 'wh_lab.py'}:
            hint = 'WH、A22、WP05 共用入口，按调用分支核实'
        else:
            hint = '按实际调用方核实'
        change = '新增' if name not in old else '删除' if name not in new else '修改'
        notes.append(f'程序差异 {name} {change} · {hint}')


def candidate_files(base, browser, notes):
    pins = dict(PINS)
    pins.update(('platform/' + name, sha) for name, sha in platform_jars().items())
    if browser:
        pins.update(PAGE)
    for name, expected in pins.items():
        file = base / name
        if not regular(file):
            notes.append(name + ' 候选缺件或非原件')
        elif (actual := digest(file)) != expected:
            notes.append(f'{name} 候选摘要差异 {expected[:12]} → {actual[:12]}')
    print('候选固定文件', len(pins), '项，含 C01 实包，嵌入及完整装配仍需预检')


class SingleSource(argparse.Action):
    """只接受一个来源的选项不得静默覆盖较早的输入。"""
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(option_string + ' 只能指定一次')
        setattr(namespace, self.dest, values)


def main(argv=None, *, selection_only=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summaries', type=Path, nargs='*', help='业务 summary.json 或已归档的脱敏摘要')
    parser.add_argument('--need', action='append', default=[], help='应验编号，可重复')
    parser.add_argument('--selected', action='append', default=[], help='选择编号，可重复')
    parser.add_argument('--not-run', action='append', default=[], help='调用方明确未执行的已选项')
    parser.add_argument('--excluded', action='append', default=[], help='已批准不适用的编号，依据由 AI 另核')
    parser.add_argument('--reuse', type=Path, action='append', default=[], help='声明复用的业务摘要，另核适用性')
    parser.add_argument('--wp05-checks', action=SingleSource, type=Path, help='WP05 第五阶段补证 checks.tsv 原表')
    parser.add_argument('--baseline', type=Path, action='append', default=[], help='按 L3 相对路径逐份核对 SHA-256 清单')
    parser.add_argument('--scope', action='append', default=[], help='按清单并集查新增，传 L3 相对目录，可重复')
    parser.add_argument('--previous-program', action=SingleSource, type=Path, help='列旧验证程序清单与当前清单差异')
    parser.add_argument('--exit-record', type=Path, action='append', default=[], help='调用方留存的 batch/exit/sha256')
    parser.add_argument('--candidate', action=SingleSource, type=Path, help='仅核 S1 入口固定文件的摘要，运行前仍走完整预检')
    parser.add_argument('--jvm', action=SingleSource, type=Path, help='S06 历史试点目录，仅 17/21 的 server、missing-user')
    parser.add_argument('--before', action='store_true', help='执行前核已有记录')
    args = parser.parse_args(argv)
    need, chosen = set(args.need), set(args.selected)
    skipped, excluded = set(args.not_run), set(args.excluded)
    notes, found = [], set()
    if not (args.summaries or args.jvm or args.candidate or chosen or need or args.wp05_checks
            or args.baseline or args.previous_program):
        parser.error('请明确输入或范围')
    if args.scope and not args.baseline:
        parser.error('--scope 须配合 --baseline')
    if args.reuse and not need:
        parser.error('--reuse 须配合独立应验项 --need')
    if (chosen | need | skipped | excluded) - KEYS:
        parser.error('存在未接入项，须由原入口核对')
    if args.candidate and any(':' in key for key in chosen):
        parser.error('S1 的 JDK 21 运行包与历史双 JDK 表须分别核对')
    if len(chosen) != len(args.selected) or len(need) != len(args.need):
        notes.append('重复编号，按集合计一次')
    if need or chosen or args.summaries:
        print('执行前' if args.before else '执行后', '应验', sorted(need), '选择', sorted(chosen))
        if not need:
            if selection_only:
                print('仅核对已选项，未核对范围完整性')
            else:
                notes.append('未核对范围完整性')
    if excluded:
        print('声明不适用，须核排除依据', sorted(excluded))
    if excluded & (need | chosen) or skipped - chosen:
        notes.append('排除或未执行声明与范围冲突')
    if need:
        for key in sorted(chosen - need):
            notes.append(key + ' 超出应验范围，核对选择依据')
    try:
        if args.wp05_checks:
            checks(read(args.wp05_checks), notes)
        if args.baseline:
            compare(args.baseline, args.scope, notes)
        if args.previous_program:
            program_changes(args.previous_program.absolute(), notes)
        reused, pending = business(args.summaries, args.reuse, args.exit_record, notes, found)
        if args.candidate:
            candidate_files(args.candidate.absolute(), (chosen | need | found) & (set(A22) | {'WH-04'}), notes)
        if args.jvm:
            if not any(':' in key for key in chosen):
                parser.error('请明确选择历史步骤，如 17:server')
            jvm(args.jvm, chosen, notes, found)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, csv.Error, Refusal) as exc:
        for note in notes:
            print('待核', note)
        print('核对未完成，请检查输入和结构', type(exc).__name__, file=sys.stderr)
        return 2
    for key in sorted((reused | pending) - need):
        notes.append(key + ' 复用项不在应验范围')
    for key in sorted((reused | pending) & (chosen | excluded)):
        notes.append(key + ' 复用与选择或排除冲突')
    for key in sorted(need - chosen - reused):
        notes.append(key + (' 应验未选，复用待核，先查差异' if key in pending else ' 应验未选'))
    for key in sorted(skipped):
        notes.append(key + (' 声明未执行但存在记录' if key in found else ' 已选无可关联记录（明确未执行）'))
    for key in sorted(chosen - found - skipped):
        notes.append(key + (' 无已关联记录，列入计划核查' if args.before else ' 已选无可关联记录'))
    for key in sorted(found - chosen):
        notes.append(key + ' 未选范围中的记录')
    if chosen or need or args.summaries:
        print('本轮关联', sorted(found), '复用声明核对无差异', sorted(reused), '明确未执行', sorted(skipped))
    for note in notes:
        print('待核', note)
    print('仅核指定记录及字段，未判断业务通过、证据复用或门禁完整性')
    return int(bool(notes))


if __name__ == '__main__':
    sys.exit(main())
