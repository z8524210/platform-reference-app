"""F019-A 生产页面与原 review-04 对照。只用本机固定实包、新建独占库和回环地址。"""
import argparse
from collections import deque
from contextlib import ExitStack, nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import traceback
from types import SimpleNamespace

import ux_r3_manual as entry
from t04_mysql import APP, check
from wp05_auth import without_system_permission
from wp05_reliability_http import stop

m = entry.manual
ROOT = APP / '.local/evidence/wp05-f019-a'
WEB = APP / 'web'
REGRESSIONS = ('race', 'handoff', 'layout')
SCENES = ('build', 'boundary', 'edges', 'compare', 'flow', 'settle', 'manual', *REGRESSIONS)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sources():
    """全量列出 web 中当前受管和新增文件。拒绝链接、未登记的环境覆盖和漏项。"""
    names = subprocess.check_output(['git', 'ls-files', '-co', '--exclude-standard', '-z'],
                                    cwd=WEB).decode().split('\0')
    check(not any(WEB.glob('.env*')), '不能使用本地环境覆盖')
    paths = [WEB / n for n in names if n]
    check(all(p.resolve() == p and p.is_file() for p in paths), '前端输入路径不安全')
    return {p.relative_to(WEB).as_posix(): digest(p) for p in sorted(paths)}


def write_manifest(file, values):
    with file.open('x', encoding='utf-8') as stream:
        for name, value in values.items():
            print(value, name, sep='  ', file=stream)


def batch(name):
    folder = ROOT / name
    check(re.fullmatch(r'a[0-9]{2,4}', name) and folder.resolve() == folder, '批次名称或目录无效')
    return folder


def package(folder, reuse):
    """在新目录构建一次，后续场景逐项核对。旧候选及原复验入口保持原样。"""
    current = sources()
    m.verify(APP.parent, m.EVIDENCE / 'manual.sha256')
    m.verify(WEB, m.WEB / 'dependencies.sha256')
    check(set(current) == set(m.manifest(m.WEB / 'inputs.sha256')) | {'tests/f019-browser.mjs'},
          '前端文件范围有变化，须重新核对')
    check(subprocess.check_output(['pnpm', '-v'], cwd=WEB).strip() == b'10.20.0', 'pnpm 版本不符')
    if reuse:
        prior = batch(reuse)
        inputs = m.manifest(prior / 'inputs.sha256')
        check(set(inputs) == set(current) and
              all(v == inputs[k] for k, v in current.items() if not k.startswith('tests/')),
              '不能复用生产输入不同的页面')
        check(m.manifest(prior / 'dependencies.sha256') == m.manifest(m.WEB / 'dependencies.sha256')
              and m.inventory(prior / 'dist') == m.manifest(prior / 'web.sha256'), '原批次依赖或制品不符')
    folder.mkdir(parents=True, exist_ok=False)
    if reuse:
        shutil.copytree(prior / 'dist', folder / 'dist')
        check(m.inventory(folder / 'dist') == m.manifest(prior / 'web.sha256'), '复制后制品不符')
    else:
        subprocess.run(['pnpm', 'run', 'build', '--outDir', str(folder / 'dist')], cwd=WEB, check=True)
    check(current == sources(), '构建期间输入变化')
    write_manifest(folder / 'inputs.sha256', current)
    write_manifest(folder / 'dependencies.sha256', m.manifest(m.WEB / 'dependencies.sha256'))
    write_manifest(folder / 'web.sha256', m.inventory(folder / 'dist'))
    write_manifest(folder / 'fixture.sha256', {
        'ops/verification/f019_browser.py': digest(Path(__file__)),
        'ops/verification/ux_browser.py': digest(APP / 'ops/verification/ux_browser.py'),
        'docs/evidence/ux-r3/manual.sha256': digest(m.EVIDENCE / 'manual.sha256')
    })


def verify(folder):
    m.verify(APP, folder / 'fixture.sha256')
    check(m.inventory(m.WEB / 'dist') == m.manifest(m.WEB / 'web.sha256'), '旧页面制品不符')
    check(sources() == m.manifest(folder / 'inputs.sha256'), '当前前端输入已变化')
    check(m.manifest(m.WEB / 'dependencies.sha256') == m.manifest(folder / 'dependencies.sha256'),
          '前端依赖与对照版不相同')
    m.WEB = folder
    m.preflight()
    print('PASS 本批清单', folder.name, digest(folder / 'inputs.sha256'), digest(folder / 'web.sha256'), flush=True)


def browse(lab, web, out, data, *, transition=None, script='f019-browser'):
    """身份数据只走匿名管道。需要改变业务状态时，同步信号仅传固定单字节。"""
    lab.assert_lab()
    steps = deque(transition if isinstance(transition, tuple) else [transition] if transition else [])
    out.mkdir(exist_ok=False)
    check(out.resolve() == out, '取证路径不得经过链接')
    env = dict(os.environ, WP05_ORIGIN=web.origin, WP05_EVIDENCE=str(out), UX_PREVIOUS='0')
    command = ['node', 'tests/' + script + '.mjs']
    print('浏览器批次', out.name, flush=True)
    host, guest = socket.socketpair()
    with host, guest:
        host.settimeout(240)
        env['F019_SIGNAL'] = str(guest.fileno())
        with subprocess.Popen(command, stdin=subprocess.PIPE, cwd=WEB, env=env,
                              pass_fds=(guest.fileno(),)) as child:
            guest.close()
            try:
                child.stdin.write(json.dumps(data).encode())
                child.stdin.close()
                with ExitStack() as stack:
                    while event := host.recv(1):
                        if event == b'#' and data.get('inspect'):
                            input('本机检查截图后回车继续，Ctrl+C 停止并回收。')
                        else:
                            check(event == b'?' and steps, '意外联动指令')
                            stack.enter_context(steps.popleft()())
                        host.sendall(b'!')
                    check(child.wait(timeout=30) == 0 and not steps, '浏览器核验未完成')
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=10)


def sample(lab, web, keys, count):
    """先通过真实业务办理构造一笔未决，其余操作均已闭环。"""
    base, target = m.prepare(lab, m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN]), keys)
    account = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
    role = account.role('history-return', [])
    path = f"{m.ROLES}/{role}/permissions/{target['permissionId']}"
    for i in range(count - 10):
        check(account.grant(path) if i % 2 == 0 else account.call('DELETE', path), '样本准备失败')
    account.call('POST', '/api/auth/logout', expect=204)
    check(m.counts(lab)[3:] == (count, count - 1), '样本数量不符')
    return base, target


def expected(lab, size):
    """全可见的单经办人夹具。按未办结优先、登记时间、同刻本表顺序从主库独立重排。"""
    source = lab.query("""SELECT LOWER(HEX(operation_id)),closed_at IS NULL,
                       DATE_FORMAT(created_at,'%Y%m%d%H%i%s%f'),row_seq
                       FROM reference_grant_operation WHERE slot='R' AND actor_id=12344""", m.FRESH)
    rows = [r.split('\t') for r in source.splitlines()]
    check(len(rows) == size, '合成办理数量或归属不符')
    rows.sort(key=lambda r: tuple(map(int, r[1:])), reverse=True)
    return hashlib.sha256(''.join(r[0] for r in rows).encode()).hexdigest()


def boundaries(lab, web, keys, directory, data, with_pending):
    sizes = (10, 20, 21) if with_pending else (0, 1, 19, 40, 41)
    if with_pending:
        _, target = sample(lab, web, keys, 10)
    client = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
    role = client.role('history-boundary', [])
    permission = client.catalog()[m.DIRECTORY]['id']
    path = f"{m.ROLES}/{role}/permissions/{permission}"
    for size in sizes:
        for i in range(m.counts(lab)[3], size):
            check(client.grant(path) if i % 2 == 0 else client.call('DELETE', path), '边界准备失败')
        original = m.counts(lab)
        check(original[3:] == (size, size - int(with_pending)), '边界终态错误')
        browse(lab, web, directory.with_name(f'{directory.name}-{size}'),
               dict(data, scene='boundary', count=size, pending=with_pending, order=expected(lab, size)))
        if with_pending and size != 20:
            browse(lab, web, directory.with_name(f'{directory.name}-regression-{size}'),
                   dict(data, expected=target, more=size == 21), script='ux-r3-history')
        check(m.counts(lab) == original, '边界复验改变数据')
    client.call('POST', '/api/auth/logout', expect=204)


def settlements(lab, web, keys, directory, data):
    from wp05_reliability_client import OPS, request
    _, target = sample(lab, web, keys, 10)
    client = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
    for scene, size, pending in [('settle', 12, 3), ('parallel', 23, 2), ('late', 25, 2)]:
        if scene == 'parallel':
            role = client.role('make-pages', [])
            path = f"{m.ROLES}/{role}/permissions/{target['permissionId']}"
            for n in range(9):
                check(client.grant(path) if n % 2 == 0 else client.call('DELETE', path), '翻页样本失败')
        for n in range(2):
            role = client.role(f'{scene}-{n}', [])
            m.register(client, m.preview(client, f"{m.ROLES}/{role}/permissions/{target['permissionId']}"))
        active = [item['receipt'] for item in request(client, 'GET', OPS + '/history')['items']
                  if item['receipt']['state'] == 'PENDING']
        check(len(active) == pending, '真实待执行数量错误')
        original = m.counts(lab)

        def settle():
            for row in active:
                stop(client, row)
            return nullcontext()

        browse(lab, web, directory.with_name(directory.name + '-' + scene),
               dict(data, scene=scene), transition=settle)
        check(m.counts(lab)[:2] == original[:2] and m.counts(lab)[3:] == (size, size), '明确停止结果不符')
    client.call('POST', '/api/auth/logout', expect=204)


def run(lab, args, before):
    if args.scene in REGRESSIONS:
        import ux_browser
        ux_browser.exercise(lab, args.scene)
        return
    keys = m.passwords(args.scene != 'manual')
    m.launch(lab)
    lab.s['first_id'] = 12344
    lab.save()
    lab.provision(m.DELIVERY)
    lab.s['first'] = keys[m.LOGIN]
    for field in ('second', 'changed', 'reset'):
        lab.s[field] = secrets.token_hex(20)
    config = SimpleNamespace(jar=m.BACKEND / 'server.jar', tool=m.BACKEND / 'tool.jar', delivery=m.DELIVERY)
    m.deploy(lab, config)
    data = {role: dict(username=name, password=keys[name]) for role, name in m.ACCOUNTS.items()}
    data['rounds'] = args.rounds
    data['inspect'] = args.inspect
    versions = [before, m.WEB] if args.scene == 'compare' else [before if args.previous else m.WEB]
    for index, dist in enumerate(versions):
        previous = dist == before
        name = 'before' if previous else args.scene
        batch = 'f019-a-' + name + '-' + secrets.token_hex(6)
        proof = APP / '.local/evidence/wp05'
        check(proof.resolve() == proof, '截图目录不安全')
        proof.mkdir(parents=True, exist_ok=True)
        with m.preview_server(lab, config.jar, dist / 'dist', lab.work / batch,
                              JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                              SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as (web, owner):
            owner.call('POST', '/api/auth/logout', expect=204)
            if args.scene in ('boundary', 'edges'):
                boundaries(lab, web, keys, proof / batch, data, args.scene == 'boundary')
            elif args.scene == 'settle':
                settlements(lab, web, keys, proof / batch, data)
            else:
                if index == 0:
                    base, target = sample(lab, web, keys, 81)
                original = m.counts(lab)
                if args.scene == 'manual':
                    with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
                        check(response.status == 200 and response.read() == (dist / 'dist/index.html').read_bytes(),
                              '回环页面与本批制品不符')
                    print('review-04' if previous else 'F019-A', web.origin + '/login', '管理员', m.LOGIN)
                    print('独立练习，81 条本人办理、1 条未决。请核对 desk-check 和账户目录读取。')
                    input('保存脱敏记录并关闭练习窗口后回车结束。本批数据库不保留。')
                elif args.scene == 'flow':
                    browse(lab, web, proof / batch, dict(data, scene='flow'),
                           transition=lambda: without_system_permission(lab, 'role:permission:manage'))
                    check(m.counts(lab) == original, '导航或失权核验写入业务数据')
                    browse(lab, web, proof / (batch + '-stop'), dict(data, scene='stop'))
                    check(m.counts(lab)[:2] == original[:2] and m.counts(lab)[3:] == (81, 81),
                          '明确停止后业务或终态不符')
                    client = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
                    check(client.call('GET', base) == [], '原申请不应授予权限')
                    client.call('POST', '/api/auth/logout', expect=204)
                else:
                    browse(lab, web, proof / batch, dict(data, scene='compare', previous=previous,
                                                          order=expected(lab, 81)))
                    check(m.counts(lab) == original, '对照导航写入业务数据')
            print('主库登记、终态', *m.counts(lab)[3:], flush=True)
        check(m.connections(lab) == (0, 0, 0), '预览结束仍有连接或事务')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', choices=SCENES)
    parser.add_argument('build', help='本机新批次名，如 a01。build 创建，其余命令复用并逐项核对')
    parser.add_argument('--rounds', type=int, choices=range(1, 21), default=20)
    parser.add_argument('--inspect', action='store_true', help='本机交互逐图审查，不用于对照计时')
    parser.add_argument('--previous', action='store_true', help='仅 manual 预览原 review-04')
    parser.add_argument('--reuse', help='仅 build 可复用已核实、生产输入相同的批次')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.update(CI='true', TZ='Asia/Shanghai')
    check(not args.inspect or (args.scene in ('flow', 'boundary') and sys.stdin.isatty()), '仅交互流程可逐图审查')
    check(not args.previous or args.scene == 'manual', '仅独立练习可选择旧版')
    check(not args.reuse or args.scene == 'build', '仅构建阶段可指定复用')
    check(not any(k.startswith(('SPRING_', 'PLATFORM_', 'REFERENCE_', 'VITE_')) or
                  k in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'NODE_OPTIONS') for k in os.environ),
          '请移除外部运行覆盖')
    entry.configure()
    before = m.WEB
    folder = batch(args.build)
    if args.scene == 'build':
        package(folder, args.reuse)
    verify(folder)
    if args.scene == 'build':
        return
    if args.scene != 'manual':
        os.environ.setdefault('PLAYWRIGHT_MODULE', str(Path.home() /
            '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs'))
        os.environ.setdefault('BROWSER_EXECUTABLE', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        check(all(Path(os.environ[key]).is_file() for key in ('PLAYWRIGHT_MODULE', 'BROWSER_EXECUTABLE')),
              '请指定本机 Playwright 模块和 Chrome')
    with tempfile.TemporaryDirectory(prefix='f019-a-') as temp:
        lab = m.Lab(temp)
        try:
            run(lab, args, before)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                m.success(m.run(['docker', 'stop', lab.s['container']]), '回收本次数据库')
                print('PASS 已回收本批独占数据库')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('FAIL', type(exc).__name__, [(Path(f.filename).name, f.lineno)
              for f in traceback.extract_tb(exc.__traceback__)], file=sys.stderr)
        sys.exit(1)
