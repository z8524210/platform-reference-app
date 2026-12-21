"""只读核对显式选项。0 仅表示未发现所查差异，1 有待核项，2 输入或读取失败。"""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from a22_cases import CASES as A22, window_check
from wh_cases import Mismatch
from wp05_reliability_http import BUSINESS
from wh_inputs import PAGE, PINS, PROGRAM, S06, digest, manifest, regular

WH = {'WH-01', 'WH-02', 'WH-03', 'WH-04'}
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


def identities():
    return dict(server=PINS['server.jar'], tool=PINS['tool.jar'], platform=digest(S06 / 'embedded.tsv'),
                sql=PINS['sql/manifest.txt'], source=digest(S06 / 'inputs.sha256'), program=digest(PROGRAM))


def observations(item, issues):
    case = item['case']
    if item.get('released') is not True:
        issues.append('未证回收')
    for key in ('first', 'connectionError', 'exitError', 'cleanupError', 'recovery'):
        if key in item:
            issues.append(key)
    if item.get('passed') is not True:
        issues.append('未通过或未完成')
    if item.get('connections') != [0, 0, 0]:
        issues.append('连接未清或缺证')
    if case in BUSINESS:
        ledger = item.get('ledger')
        if item.get('scenario') != BUSINESS[case] or item.get('inputs', {}).get('fixture') != BUSINESS[case]:
            issues.append('专项夹具错配')
        if (not isinstance(ledger, list) or len(ledger) != 5 or
                not all(type(value) is int and value >= 0 for value in ledger) or
                not ledger[3] or ledger[3] != ledger[4] or item.get('active') != 0):
            issues.append('专项主库计数缺失或未结清')
    elif case in A22:
        w = item.get('window', {})
        try:
            window_check(case, w)
        except Mismatch as error:
            issues.append(error.facts['step'] + '缺证或冲突')
        if not w.get('notice') or not w.get('pausedAt'):
            issues.append('提示或受控时点缺证')
        if not all(k in item for k in ('delta', 'active', 'unchanged')):
            issues.append('主库或独立回读缺证')
        elif item['delta'] != [0, 0, 0, A22[case], 0] or item['active'] != A22[case] or item['unchanged'] is not True:
            issues.append('主库或回读冲突')
        if A22[case] and item.get('sameOperation') is not True:
            issues.append('同号缺证')
    else:
        for key in ('scope', 'audit', 'registrationDelta', 'terminalDelta', 'visible', 'editable',
                    'window' if case == 'WH-04' else 'writes'):
            if item.get(key) is None:
                issues.append(key + '缺证')
    if case in A22 or case == 'WH-04':
        if not item.get('images'):
            issues.append('缺截图索引')


def business(paths, exits, notes, found):
    """同号演练、复跑与重复引用分别处理。历史摘要不从文件名推断用途或退出。"""
    batches = {}
    fixed = identities() if paths else {}
    for index, path in enumerate(paths, 1):
        item, fingerprint = json_file(path)
        case, batch = item['case'], item['batch']
        if case not in CASES or not re.fullmatch('[a-f0-9]{24}', batch):
            raise ValueError('未知用例或批次')
        ref = f'输入{index} {case}/{batch}'
        if batch in batches:
            notes.append(ref + (' 重复引用' if batches[batch] == fingerprint else ' 同批内容冲突'))
            continue
        batches[batch] = fingerprint
        issues = []
        purpose = item.get('purpose')
        if purpose != 'business':
            issues.append('演练' if purpose == 'drill' or item.get('phase', '').startswith('演练') else '历史用途待核')
        else:
            if case in found:
                notes.append(ref + ' 多次尝试，核对首败与复验关联')
            found.add(case)
        observations(item, issues)
        origin = exits.pop(batch, None)
        if path.name == 'summary.json' and (path.parent / 'exit.json').exists():
            local, _ = json_file(path.parent / 'exit.json')
            if origin is not None and any(local.get(k) != origin.get(k) for k in ('batch', 'exit', 'sha256')):
                issues.append('外层退出记录冲突')
            origin = local
        if not origin:
            issues.append('缺外层退出记录')
        elif origin.get('batch') != batch or origin.get('sha256') != fingerprint:
            issues.append('退出记录错配')
        elif type(origin.get('exit')) is not int or origin['exit'] != 0:
            issues.append('退出异常或缺失')
        expected = fixed.copy()
        if case in A22 or case == 'WH-04':
            expected.update(web=PAGE['page/web.sha256'], webInputs=PAGE['page/inputs.sha256'])
        inputs = item.get('inputs', {})
        for key, value in expected.items():
            if inputs.get(key) != value:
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
    if exits:
        notes.append('有退出记录未关联到输入批次')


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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summaries', type=Path, nargs='*', help='业务 summary.json 或已归档的脱敏摘要')
    parser.add_argument('--need', action='append', default=[], help='应验编号，可重复')
    parser.add_argument('--selected', action='append', default=[], help='选择编号，可重复')
    parser.add_argument('--not-run', action='append', default=[], help='调用方明确未执行的已选项')
    parser.add_argument('--excluded', action='append', default=[], help='已批准不适用的编号，依据由 AI 另核')
    parser.add_argument('--previous-program', type=Path, help='可选，列旧验证程序清单与当前清单差异')
    parser.add_argument('--exit-record', type=Path, action='append', default=[], help='调用方留存的 batch/exit/sha256')
    parser.add_argument('--candidate', type=Path, help='仅核 S1 入口固定文件的摘要，运行前仍走完整预检')
    parser.add_argument('--jvm', type=Path, help='S06 历史试点目录，仅 17/21 的 server、missing-user')
    parser.add_argument('--before', action='store_true', help='执行前核已有记录')
    args = parser.parse_args(argv)
    need, chosen = set(args.need), set(args.selected)
    skipped, excluded = set(args.not_run), set(args.excluded)
    notes, found = [], set()
    if not (args.summaries or args.jvm or args.candidate or chosen or need):
        parser.error('请明确输入或范围')
    if (chosen | need | skipped | excluded) - KEYS:
        parser.error('存在未接入项，须由原入口核对')
    if args.candidate and any(':' in key for key in chosen):
        parser.error('S1 的 JDK 21 运行包与历史双 JDK 表须分别核对')
    if len(chosen) != len(args.selected) or len(need) != len(args.need):
        notes.append('重复编号，按集合计一次')
    print('执行前' if args.before else '执行后', '应验', sorted(need), '选择', sorted(chosen))
    if not need:
        notes.append('未核对范围完整性')
    if excluded:
        print('声明不适用，须核排除依据', sorted(excluded))
    if excluded & (need | chosen) or skipped - chosen:
        notes.append('排除或未执行声明与范围冲突')
    for key in sorted(need - chosen):
        notes.append(key + ' 应验未选')
    try:
        if args.previous_program:
            previous = args.previous_program.absolute()
            if not regular(previous):
                raise ValueError('清单不可用')
            old, new = manifest(previous), manifest(PROGRAM)
            print('清单', digest(previous)[:12], '→', digest(PROGRAM)[:12])
            for name in sorted(old.keys() | new.keys()):
                if not re.fullmatch(r'ops/verification/[a-zA-Z0-9_.-]+', name):
                    raise ValueError('非验证程序清单')
                if old.get(name) != new.get(name):
                    notes.append('程序差异 ' + name)
        if args.candidate:
            pins = dict(PINS)
            if chosen & (set(A22) | {'WH-04'}):
                pins.update(PAGE)
            for name, expected in pins.items():
                file = args.candidate.absolute() / name
                if not regular(file) or digest(file) != expected:
                    notes.append(name + ' 缺件或候选摘要差异')
            print('候选仅比对', *pins)
        exits = {}
        for file in args.exit_record:
            result, _ = json_file(file)
            if result['batch'] in exits:
                notes.append('外层退出记录重复或冲突')
            exits[result['batch']] = result
        business(args.summaries, exits, notes, found)
        if args.jvm:
            if not any(':' in key for key in chosen):
                parser.error('请明确选择历史步骤，如 17:server')
            jvm(args.jvm, chosen, notes, found)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, csv.Error) as exc:
        print('核对未完成，请检查输入和结构', type(exc).__name__, file=sys.stderr)
        return 2
    for key in sorted(skipped):
        notes.append(key + (' 声明未执行但存在记录' if key in found else ' 明确未执行'))
    for key in sorted(chosen - found - skipped):
        notes.append(key + (' 无已关联记录，列入计划核查' if args.before else ' 已选无可关联记录'))
    for key in sorted(found - chosen):
        notes.append(key + ' 未选范围中的记录')
    for note in notes:
        print('待核', note)
    print('仅核指定记录及字段，未判断业务通过、证据复用或门禁完整性')
    return int(bool(notes))


if __name__ == '__main__':
    sys.exit(main())
