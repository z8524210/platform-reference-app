"""ROLE-02 研发复验。每次只使用核定的本地服务、分发包、全新回环练习库和合成身份。"""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import sys
import tempfile
import traceback
from types import SimpleNamespace

import f019_browser as a
from t04_mysql import APP, check
from t04_r02 import CAT
from wp05_auth import without_system_permission
from wp05_reliability_http import complete

m = a.m
ROOT = APP / '.local/role02-20261220'
BASELINE = APP / '.local/f019-a05/platform-reference-app/.local/evidence/wp05-f019-a/a05'
PROOF = APP / '.local/evidence/wp05'
REGRESSIONS = ('boundary', 'edges', 'flow', 'settle', *a.REGRESSIONS)
OPTIONS = dict(JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
               SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10')


def prepare():
    """先验旧清单与新批次独立清单。只使用旧服务实包，不要求当前代码与早期源码相同。"""
    os.umask(0o077)
    os.environ.update(CI='true', TZ='Asia/Shanghai')
    check(not any(k.startswith(('SPRING_', 'PLATFORM_', 'REFERENCE_', 'VITE_')) or
                  k in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'NODE_OPTIONS') for k in os.environ),
          '请移除运行覆盖')
    a.entry.configure()
    old = SimpleNamespace(backend=m.BACKEND, web=m.WEB)
    m.verify(APP.parent, APP / 'docs/evidence/role02/manual.sha256')
    for page in (old.web, BASELINE):
        check(m.inventory(page / 'dist') == m.manifest(page / 'web.sha256'), '对照制品不符')
    m.BACKEND = ROOT / 'r03/backend21'
    m.WEB = ROOT / 'w03'
    check(a.sources() == m.manifest(m.WEB / 'inputs.sha256'), '本批页面源码有变化')
    check(m.manifest(m.WEB / 'dependencies.sha256') == m.manifest(old.web / 'dependencies.sha256'), '依赖不符')
    m.preflight()
    print('PASS 服务', a.digest(m.BACKEND / 'server.jar'), '页面', a.digest(m.WEB / 'web.sha256'), flush=True)
    return old


def fresh(lab, secret, first_id=12344):
    m.launch(lab)
    lab.s['first_id'] = first_id
    lab.save()
    lab.provision(m.DELIVERY)
    lab.s['first'] = secret
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(20)
    m.deploy(lab, SimpleNamespace(jar=m.BACKEND / 'server.jar', tool=m.BACKEND / 'tool.jar', delivery=m.DELIVERY))


def nickname(client, user, value):
    """实际更新合成员工资料，不接触历史办理。"""
    account = client.call('PUT', f"{m.USERS}/{user['userId']}/profile", dict(nickname=value))
    check(account['id'] == user['userId'] and account['profile']['nickname'] == value, '未完成改名')


def seed(lab, client, count):
    """同一员工、同一普通岗位和八种动作。最后两条分别是授予和解除，不向员工授予系统管理资格。"""
    lab.assert_lab()
    check(count >= 22 and count % 2 == 0, '样本必须成对办理')
    name = 'demo.lin'
    user = dict(userId=client.create(name, secrets.token_hex(20)), username=name, nickname='林晓')
    nickname(client, user, user['nickname'])
    role = client.call('POST', m.ROLES, dict(name='商品查询岗', code='product-reader'))['id']
    base = m.ROLES + '/' + role
    catalog = client.catalog()
    path = base + '/permissions/' + catalog['product:read']['id']
    for n in range(count - 6):
        complete(client, path, 'NONE', n % 2 == 0)
    for enabled in (False, True):
        complete(client, base + '/status', 'NONE', enabled)
        complete(client, CAT + '/' + catalog['product:update']['id'] + '/status', 'CHECK' if enabled else 'NONE', enabled)
    for enabled in (True, False):
        complete(client, f"{m.USERS}/{user['userId']}/roles/{role}", 'NONE', enabled)
    check(m.counts(lab)[3:] == (count, count), '登记和终态未逐笔配平')
    return user


@contextmanager
def renamed(client, user, value):
    nickname(client, user, value)
    try:
        yield
    finally:
        nickname(client, user, user['nickname'])


def compare(lab, old, scene, inspect):
    """三版对照和交叉兼容使用同一组真实记录，服务和浏览器逐一退出再启动。"""
    manual = scene == 'manual'
    if manual:
        m.ACCOUNTS = {'管理员': m.LOGIN}
    secret = m.passwords(not manual)[m.LOGIN]
    fresh(lab, secret)
    pairs = [('role02', m.WEB, m.BACKEND)]
    if scene == 'compare':
        pairs = [('review-04', old.web, old.backend), ('a05', BASELINE, old.backend),
                 ('role02', m.WEB, old.backend), ('a05', BASELINE, m.BACKEND), *pairs]
    size = 22 if scene == 'display' else 82
    data = {'管理员': dict(username=m.LOGIN, password=secret)}
    for index, (version, bundle, service) in enumerate(pairs):
        previous = service == old.backend
        batch = 'role02-' + version + ('-old-' if previous else '-new-') + secrets.token_hex(6)
        with m.preview_server(lab, service / 'server.jar', bundle / 'dist', lab.work / batch, **OPTIONS) as (web, owner):
            owner.call('POST', '/api/auth/logout', expect=204)
            admin = m.GrantBrowser(web, m.LOGIN, secret)
            if not index:
                user = seed(lab, admin, size)
                data.update(subject=user, renamed='林晓宁', count=size, order=a.expected(lab, size))
            check(a.expected(lab, size) == data['order'], '跨版本顺序不一致')
            original = m.counts(lab)
            if manual:
                admin.call('POST', '/api/auth/logout', expect=204)
                with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
                    check(response.status == 200 and response.read() == (bundle / 'dist/index.html').read_bytes(),
                          '页面与本批制品不同')
                print('ROLE-02', web.origin + '/login', '管理员', m.LOGIN)
                print('82 条合成办理，员工和岗位均为示例。进入「角色管理」打开「我的授权办理」，核对员工、岗位、权限和办理结果。')
                input('先关闭练习浏览器，再在此回车退出。本次数据库不保留。')
            else:
                steps = None
                if version == 'role02' and not previous:
                    steps = (lambda: renamed(admin, user, data['renamed']),
                             lambda: without_system_permission(lab, 'user:read'),
                             lambda: without_system_permission(lab, 'user:directory:read'))
                a.browse(lab, web, PROOF / batch, dict(data, scene='role02', version=version,
                         previousService=previous, inspect=inspect), transition=steps, script='role02-browser')
                now = m.counts(lab)
                check(now[:2] == original[:2] and now[3:] == original[3:] and a.expected(lab, size) == data['order'],
                      '浏览或改名改变了办理、确认或权限审计')
                admin.call('POST', '/api/auth/logout', expect=204)
            print('主库登记、终态', *m.counts(lab)[3:], flush=True)
        check(m.connections(lab) == (0, 0, 0), '仍有服务连接或事务')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', choices=('manual', 'compare', 'display', 'history', 'cost', 'scale', *REGRESSIONS))
    parser.add_argument('--inspect', action='store_true')
    args = parser.parse_args()
    check(not args.inspect or (args.scene == 'display' and sys.stdin.isatty()), '仅本机展示复核可逐图暂停')
    old = prepare()
    if args.scene not in ('manual', 'history', 'cost', 'scale'):
        os.environ.setdefault('PLAYWRIGHT_MODULE', str(Path.home() /
            '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs'))
        os.environ.setdefault('BROWSER_EXECUTABLE', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        check(all(Path(os.environ[key]).is_file() for key in ('PLAYWRIGHT_MODULE', 'BROWSER_EXECUTABLE')),
              '请指定本机 Playwright 和 Chrome')
        check(PROOF.resolve() == PROOF, '截图目录无效')
        PROOF.mkdir(parents=True, exist_ok=True)
        check(not PROOF.stat().st_mode & 0o077 and PROOF.stat().st_uid == os.getuid(), '必须使用私有截图目录')
    with tempfile.TemporaryDirectory(prefix='role02-') as temp:
        lab = m.Lab(temp)
        try:
            if args.scene == 'history':
                import ux_r3_history
                ux_r3_history.exercise(lab, m)
            elif args.scene in ('cost', 'scale'):
                import role02_cost
                secret = secrets.token_hex(24)
                large = args.scene == 'scale'
                fresh(lab, secret, 10001 if large else 12344)
                run = role02_cost.scale if large else role02_cost.measure
                run(lab, old.backend, m.BACKEND, secret)
            elif args.scene in REGRESSIONS:
                a.run(lab, SimpleNamespace(**vars(args), rounds=20, previous=False), old.web)
            else:
                compare(lab, old, args.scene, args.inspect)
            check(m.connections(lab) == (0, 0, 0), '服务连接或事务未清空')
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
