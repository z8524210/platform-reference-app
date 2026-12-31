"""只读发现与变更有关的验证资产。路径和代码引用是线索，不授权运行、裁剪或删除。"""
import argparse
from collections import defaultdict
from pathlib import Path
import re
from shlex import quote
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# 只限定入口用途，不据此排除调用方、兼容义务或放行 --after。
HISTORY = {
    'ops/verification/t04_http.py': 'T04 原 14 项权限',
    'web/tests/t04-browser.mjs': 'T04 原 HTTPS 管理流程',
    'ops/verification/ux_r2_manual.py': 'review-03，--previous 使用封存副本',
    'ops/verification/ux_r3_browser.py': 'UX-R3 原版与整改版对照',
    'ops/verification/wp05_compat.py': 'SEARCH-R01 原页面兼容',
    'ops/verification/wp05_reliability_cost_protocol.py': '3.2 与 3.3 协议诊断，保留 Linux 复核依据',
}
BATCH_ONLY = {'web/tests/ux-grant-edit.mjs', 'ops/verification/f019_s4_web_cost.py',
              'ops/verification/f019_s4_web_cost.mjs'}

# 只登记从直接引用看不出的业务关系。具体断言和样本始终由原入口维护。
RULES = (
    (r'catalogrequest|managementrequestfilter|accesscontextcontroller|plat_auth\.py$|wp05_reliability_queue\.py$',
     '资料授权、撤权与治理排队', '', 'plat_auth.py --it-repo（含受权选人），wp05_reliability_http.py --queue，登录回读查 ux_browser.py identity'),
    (r'warehouse(scope|range|revision|grant|audit)|warehouses?\.vue|wh_(cases|browser)',
     '仓库范围与读写', 'WH-01 WH-02 WH-03 WH-04 WP05-SCOPE', ''),
    (r'grant(history|query|desk|pages|objects|search|retention)|f019_s4_|receipts',
     '办理查询与恢复', '', 'f019_s4_boundaries.py dates/protocol，f019_s4_authority.py authority，f019_s4_pages.py restore'),
    (r'grant(dialog|stop|protocol|operation|confirmation|execution|proof|encoding|fingerprint|service)|rolepermissions|assignments|a22_|wp05_reliability_(http|client)',
     '授权提交与撤回', 'A22-01 A22-02 A22-03 WP05-GOV', 'wp05_reliability_browser.py recovery，wp05_revocation.py'),
    (r'grantmembers|accountimpact|wp05_reliability_dense', '高关联与容量边界', 'WP05-DENSE', ''),
    (r'permission|roleadministration|managementauthorization|wp05_auth|wp05_reliability_scope',
     '岗位与最终权限', 'WP05-GOV WP05-SCOPE', 'wp05_reliability_http.py --governance（需要实库 IT 时另带 --it-repo）'),
    (r'user(directory|administration|management)|users\.vue|useDirectoryRows|wp05_.*directory',
     '用户目录与管理', '', 'wp05_reliability_directory.py --contracts，t05.py search'),
    (r'/iam/auth/|/auth\.ts|/session\.ts|/login/|auth_key_rotation',
     '登录与会话', '', 't03_http.py verify / verify-profiles，核对当前协议和会话恢复'),
    (r'product|organization|warehouse|catalog', '商品、组织与仓库', '', 't05.py business，按页面影响选 t05.py browser'),
    (r'credentialfailureit|mysqlconnectionit|userauthorizationit', '独立实库 IT', '',
     'wp05_reliability_http.py --governance --it-repo 含三项 IT，普通 t05.py business --it-repo 仅含连接和凭据两项'),
    (r'^bootstrap-tool/|bootstrap|deploymentapproval', '开户及恢复', '', 'bootstrap_tool.py --recovery'),
    (r'^sql/initialization/|t04_mysql|t04_r03_sql', '新装、初始化及失败保护', '', 't05.py matrix，按需核对独立升级路径'),
    (r'^sql/upgrade/|_upgrade\.py', '存量升级', '', 'sql/upgrade/README.md，按原始版本选择，不用新装代替'),
    (r'/pom\.xml$|application\.yml|^sql/export\.properties', '实际装配与平台制品', '',
     'docs/status.md 现行制品基线，核实 L2 实际解析、嵌入、SQL 及受影响业务'),
    (r'web/(package\.json|pnpm-lock|vite\.config|tsconfig)', '页面构建', '', 'web 下 pnpm typecheck、pnpm test、pnpm build'),
    (r'ops/verification/(verify|wh_lab|wh_inputs|role02|t04_mysql|t04_r03_sql|t05)\.py$',
     '共用夹具及调用方', 'WH-01 WH-02 WH-03 WH-04 A22-01 A22-02 A22-03 WP05-GOV WP05-SCOPE WP05-DENSE',
     '按实际调用分支筛选，独立核对原双库路径'),
)


def changes(base):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.DEVNULL)
    revision = git('rev-parse', '--verify', '--end-of-options', base + '^{commit}').decode().strip()
    # 重命名保留新旧路径，避免旧路径上的回归用例失去维护者。
    flags = ('--name-only', '--no-renames', '--no-ext-diff', '--no-textconv', '-z')
    tracked = git('diff', *flags, revision, '--')
    others = git('ls-files', '--others', '--exclude-standard', '-z')
    print('对照提交', revision, '→ 当前工作树（含未跟踪项，不含忽略项）')
    return set((tracked + others).decode().split('\0')) - {''}


def assets():
    for pattern in ('server/src/test/java/**/*.java', 'bootstrap-tool/src/test/java/**/*.java',
                    'bootstrap-tool/tests/*.py', 'ops/verification/*.java',
                    'web/tests/*.mjs', 'ops/verification/*.py', 'ops/verification/*.mjs', 'ops/*.py'):
        for path in ROOT.glob(pattern):
            if path.is_file() and path.resolve() == path and path != Path(__file__).resolve():
                yield path.relative_to(ROOT).as_posix(), path.read_text(encoding='utf-8')


def covers(name, body):
    return re.search(r'(?m)^[ \t]*(?:#|//)[ \t]*covers:[ \t]*' + re.escape(name) + r'[ \t]*$', body)


def browser_driver(path, target, body):
    """只识别仓内已知的动态拼接，场景名从启动器读取，不执行被扫描代码。"""
    if path.parent == Path('ops/verification'):
        return (target == str(path.with_suffix('.py')) and "with_suffix('.mjs')" in body
                or f"script='../../ops/verification/{path.stem}'" in body)
    if path.parent != Path('web/tests'):
        return False
    if path.stem == 'f019-browser' and target in ('ops/verification/f019_s4_browser.py',
                                                  'ops/verification/f019_s4_refresh.py'):
        return 'a.browse(' in body  # 未指定 script 的调用使用默认页面
    if f"'{path.stem}'" in body and 'browse(' in body:
        return True
    prefix = 'ux-r3-' if target.endswith('/ux_r3_browser.py') else 'ux-'
    if not path.stem.startswith(prefix) or prefix + "' +" not in body:
        return False
    choices = re.search(r'(?:choices=|REGRESSIONS = )\(([^)]*)\)', body)
    return bool(choices and repr(path.stem[len(prefix):]) in choices[1])


def references(name, target, body):
    if covers(name, body):
        return True
    path = Path(name)
    if name.startswith('web/src/') and target.startswith('web/tests/'):
        return '../' + name[4:] in body
    if path.suffix == '.java' and (target.startswith(path.parts[0] + '/src/test/')
                                   or (path.stem.endswith('Fixture') and target.startswith('ops/verification/')
                                       and target.endswith('.py'))):
        return bool(re.search(r'\b' + re.escape(path.stem) + r'\b', body))
    if target == 'ops/test_recommend.py' and path.suffix != '.py':
        return False  # 推荐器的路径样本单列，不给业务覆盖记账
    if path.suffix == '.mjs' and target.startswith(('web/tests/', 'ops/')):
        literal = re.search(r"""['"/]""" + re.escape(path.name) + r"""['"]""", body)
        return bool(literal) or (target.endswith('.py') and browser_driver(path, target, body))
    if name.startswith(('ops/', 'bootstrap-tool/tests/')) and path.suffix == '.py' and target.endswith('.py'):
        if name.endswith('/ux_r2_manual.py') and target == 'ops/verification/ux_r3_manual.py':
            return path.name in body
        return bool(re.search(r'(?m)^\s*(?:from|import)\s+' + re.escape(path.stem) + r'\b', body))
    return False


def discover(paths, inventory):
    cases, hints, matches, gaps = set(), defaultdict(set), defaultdict(set), set()
    for name in sorted(paths):
        if name.endswith(('.md', '.xlsx')) or name.startswith('docs/'):
            hints['资料与证据'].add('核对引用和门禁影响，参与打包或执行的输入另查')
            continue
        for target, body in inventory.items():
            if target == name or references(name, target, body):
                matches[name].add(target)
        if name in HISTORY or name in BATCH_ONLY:
            gaps.add(name)
            continue
        if is_test(name) and name in inventory and not name.endswith('IT.java'):
            continue
        mapped = False
        for pattern, reason, group, extra in RULES:
            if re.search(pattern, name, re.I):
                mapped = True
                cases.update(group.split())
                if extra:
                    hints[reason].add(extra)
                if group:
                    hints[reason].add(group)
        if not mapped and not any(is_test(x) or covers(name, inventory[x])
                                  for x in matches[name] - {name} - HISTORY.keys() - BATCH_ONLY):
            gaps.add(name)
    return cases, hints, matches, gaps


def is_test(name):
    return name.endswith(('Test.java', 'IT.java', '.test.mjs')) or (
        name.startswith(('ops/', 'bootstrap-tool/tests/')) and Path(name).name.startswith('test_') and name.endswith('.py'))


def commands(targets):
    for module in ('server', 'bootstrap-tool'):
        names = sorted(Path(t).stem for t in targets if t.startswith(module + '/') and t.endswith('Test.java'))
        if names:
            print('  mvn -f ' + module + '/pom.xml -Dtest=' + quote(','.join(names)) + ' test')
    web = sorted(quote(t[4:]) for t in targets if t.endswith('.test.mjs'))
    if web:
        print('  (cd web && node --experimental-strip-types --test', ' '.join(web) + ')')
    bootstrap = sorted(Path(t).name for t in targets if t.startswith('bootstrap-tool/tests/') and is_test(t))
    if bootstrap:
        print('  开户测试须有同批 bootstrap-tool/target/bootstrap-tool.jar、JDK 和 PTY')
        pattern = ' -p ' + quote(bootstrap[0]) if len(bootstrap) == 1 else ''
        print('  python3 -B -m unittest discover -s bootstrap-tool/tests' + pattern)
    for t in sorted(targets):
        if t.endswith('IT.java'):
            print('  显式实库 IT', Path(t).stem, '须按原入口准备隔离库与会话')
        elif t.startswith('ops/') and t.endswith('.py') and is_test(t):
            print('  python3 -B', quote(t))


def safe(path):
    return bool(path) and path.isprintable() and not Path(path).is_absolute() and '..' not in Path(path).parts


def seal_scope(name):
    """按 wh_inputs 的集合检查边界提示。实际成员、摘要及候选仍由原入口核对。"""
    if (name.startswith('ops/verification/') and name != 'ops/verification/warehouse.json'
            and not name.startswith('ops/verification/__pycache__/')):
        return '验证程序 program.sha256'
    if name.startswith(('server/', 'bootstrap-tool/', 'sql/')) and name.split('/')[1] != 'target':
        return 'S06 inputs.sha256'
    if name.startswith('web/') and not name.startswith(('web/node_modules/', 'web/dist/')):
        return '浏览器 page/inputs.sha256'


def show_callers(name, callers, expand):
    if name in HISTORY:
        print('历史专用', name, HISTORY[name])
    if name in BATCH_ONLY:
        print('待核原批驱动及配套输入，勿单跑', name, '见 docs/warehouse-verification.md')
    current = sorted(callers - HISTORY.keys() - BATCH_ONLY)
    if current:
        label = '直接或动态引用'
        extension = Path(name).suffix
        if name == 'ops/verification/ux_r2_manual.py':
            label = '封存副本引用'
        elif extension in ('.py', '.mjs') and not is_test(name) and sum(t.endswith(extension) for t in current) > 1:
            label = '多处引用，核对公共夹具'
        shown = current if expand else current[:6]
        suffix = f' 等 {len(current)} 项，详见 --all-callers' if shown != current else ''
        print(label, name, '→', '、'.join(shown if expand else [Path(t).name for t in shown]) + suffix)
    for kind, special in (('历史专用', HISTORY.keys()), ('原批驱动', BATCH_ONLY)):
        related = sorted(callers & special)
        if related:
            detail = '、'.join(related) if expand else f'{len(related)} 项，用 --all-callers 展开'
            print(kind + '引用', name, '→', detail)


def maintenance(paths, inventory, matches):
    """显式关联只在测试正文维护，删除和改名都要回看原断言。"""
    missing = set()
    for target, body in inventory.items():
        for source in re.findall(r'(?m)^[ \t]*(?:#|//)[ \t]*covers:[ \t]*(\S+)[ \t]*$', body):
            if (target in paths or source in paths) and (not safe(source) or not (ROOT / source).is_file()):
                missing.add(target)
                print('待迁移关联', target, '→', source)
    test_dirs = ('ops/verification/', 'web/tests/', 'bootstrap-tool/tests/')
    tests = {p for p in paths if p in inventory and (is_test(p) or p.startswith(test_dirs))}
    for path in sorted(paths):
        if not (ROOT / path).is_file():
            missing.add(path)
            continue
        if path in tests or path.endswith(('.md', '.xlsx')) or path.startswith('docs/'):
            continue
        updated = sorted(matches[path] & tests)
        if updated:
            print('同步变更，核实断言与实测', path, '→', *updated)
        elif path.startswith(('server/src/main/', 'bootstrap-tool/src/main/', 'web/src/', 'sql/')):
            print('复核原断言是否仍充分，规则变化或缺陷须补回归', path)
    print('测试或夹具增量', *sorted(tests))
    print('按批准规则修正预期，保留缺陷回归。移除前核对调用方、覆盖去向、替代实测和授权。')
    return missing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='*', help='工程相对文件路径，省略时从 Git 发现')
    parser.add_argument('--base', help='上次有效验证的提交，默认 HEAD，含累计变更及未跟踪文件')
    parser.add_argument('--after', action='store_true', help='验证后复核测试增量与未定位项')
    parser.add_argument('--candidate', type=Path, help='只读校验独立副本中的配套候选及源码，不启动服务')
    parser.add_argument('--all-callers', action='store_true', help='展开全部引用线索，删除或替换前使用')
    parser.add_argument('--need', nargs='+', help='本轮独立确定的业务用例号，与摘要对账')
    parser.add_argument('--summary', action='append', type=Path, default=[], help='逐个指定本轮 summary.json')
    args = parser.parse_args(argv)
    if ((args.paths and args.base) or ((args.need or args.summary) and not args.after)
            or (args.summary and not args.need)):
        parser.error('文件列表与 --base 二选一，对账用 --after --need 并显式给本轮摘要')
    if ROOT != Path.cwd():
        parser.error('请在工程根目录执行')
    paths = set(args.paths) or changes(args.base or 'HEAD')
    if not paths and not args.need and not args.candidate:
        print('未发现变更。已提交时请用 --base 指定上次有效验证的提交。')
        return 0
    if any(not safe(p) or not Path(p).parts for p in paths):
        parser.error('需要工程内可显示的相对路径')
    paths = {Path(p).as_posix() for p in paths}
    inventory = dict(assets())
    cases, hints, matches, gaps = discover(paths, inventory)
    print('复核' if args.after else '推荐', len(paths), '个路径。只提供线索，按契约和调用链核实，保留强制门禁。')
    targets = set().union(*matches.values())
    for name in sorted(paths):
        if not (ROOT / name).is_file():
            print('旧路径或文件缺失，检查替代、引用和断言去向', name)
        show_callers(name, matches[name] - {name}, args.all_callers)
        if args.all_callers and name.endswith(('.mjs', '.java')) and name in inventory.get('ops/test_recommend.py', ''):
            print('推荐器自测样本（不计业务调用）', name, '→ ops/test_recommend.py')
        scope = seal_scope(name)
        if scope:
            hints['封存范围提示（未据此核验）'].add(scope)
    commands(targets)
    for reason, choices in hints.items():
        print(reason, ' · '.join(sorted(choices)))
    pending = False
    if args.candidate or args.need:
        sys.path.insert(0, str(ROOT / 'ops/verification'))
        import reconcile
        import wh_inputs
    if args.candidate:
        scope = set(args.need) if args.need else cases
        try:
            identities = wh_inputs.candidate(args.candidate.absolute(), any(c == 'WH-04' or c.startswith('A22-') for c in scope))
            print('已核本机输入', ' '.join(k + '=' + v[:12] for k, v in identities.items()))
        except wh_inputs.Refusal as error:
            print('候选不适用，先核对独立副本和变更范围', error)
            pending = True
        except (RuntimeError, ValueError, KeyError, OSError) as error:
            print('候选核对未完成，请核查配套输入', type(error).__name__)
            pending = True
    if cases and not args.after and not pending:
        print('按需选用，限配套 S06/C01 及对应页面。输入已变时须先核验新候选，旧包不能证明新改动。')
        print('  python3 -B ops/verification/verify.py batch --candidate "$CANDIDATE"',
              '--a22 "$SAMPLE"' if any(c.startswith('A22-') for c in cases) else '', *sorted(cases))
        if 'WP05-GOV' in cases:
            print('查重：--governance 已含 WP05-GOV 业务。与 t05.py wp05 都带 --it-repo 时核对三项 IT，旧协议独立。')
    for name in sorted(gaps):
        if name in HISTORY:
            print('待核原版本断言与兼容义务', name)
        elif name not in BATCH_ONLY:
            print('已有引用，待核覆盖' if matches[name] - {name} else '待定位或补测', name)
    if args.after:
        stale = maintenance(paths, inventory, matches)
        pending = pending or bool(stale or gaps)
        if args.need:
            if set(args.need) - reconcile.CASES:
                parser.error('--need 仅接受已接入的业务用例，其他专项用原入口核实')
            opts = [arg for case in args.need for arg in ('--need', case, '--selected', case)]
            status = reconcile.main(opts + [str(p) for p in args.summary])
            return status or int(pending)
        print('未核对业务证据。')
    return int(pending)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, UnicodeError, subprocess.CalledProcessError) as exc:
        sys.exit('读取失败，请核对基线与文件。' + type(exc).__name__)
