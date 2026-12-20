"""F019 浏览器四版操作对照、旧页配新服和新页配首版服务。制品不得用当前源码重造。"""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from unittest.mock import patch

from f019_org_cost import BASE
from f019_s4_browser import a, m, verify_web
from f019_s4_lab import suite
import role02
from t04_mysql import APP, check
from wp05_grant_cost import connections

ORIGINAL = APP / '.local/f019-a05/platform-reference-app/.local/ux-r3-20261219'
OLD = ORIGINAL / 'verified/backend21'
PAGE_HASH = {
    'review-04': '9fafe35d6db2f02733de3d062b4dc48d9a03e9609cd267b6ee9303d40238ba3c',
    'a05': '4fb0e956a1bc852fcc8d615479562567fa7677e4644d64bc645d788f985b43d3',
    'role02': 'da9bcd0c53c80bb391ed2dc7e0507713866c8aecbbdd2005777779079a73e001',
}
SIZE = 82
ROUNDS = 20


def package_files(folder):
    base = folder / 'node_modules/.pnpm'
    return {p.relative_to(base).as_posix(): os.readlink(p) if p.is_symlink() else a.digest(p)
            for p in base.rglob('*') if p.is_symlink() or p.is_file()}


def bundles():
    current = Path(os.environ['F019_PROOF_WEB'])
    check(current.is_absolute() and current.is_relative_to(APP / '.local') and current.resolve() == current,
          '前端必须是本地隔离制品')
    verify_web(current)
    pages = {'review-04': ORIGINAL / 'review-04b', 'a05': role02.BASELINE,
             'role02': role02.ROOT / 'w03', 's4': current}
    expected = dict(PAGE_HASH, s4=os.environ['F019_PROOF_SHA256'])
    installed = package_files(a.WEB)
    verified = set()
    for name, page in pages.items():
        check(page.resolve() == page and a.digest(page / 'web.sha256') == expected[name]
              and m.inventory(page / 'dist') == m.manifest(page / 'web.sha256'), '页面与封存制品不符')
        if name == 's4':
            continue
        archive = 'role02-final' if name == 'role02' else 'f019-a05'
        frozen = APP / '.local' / archive / APP.name / 'web'
        m.verify(frozen, page / 'dependencies.sha256')
        if name == 'review-04':
            # a05 封存目录只保留原版 dist 和当时的源码清单，三份源文件已换版，不能按 a05 源码重建原页面。
            check(a.digest(page / 'inputs.sha256') == 'edaffc375d2596de771bee1ed488829aa941d60c0c38f6a9b231982f2c47cb92',
                  '原版源码清单不符')
        else:
            m.verify(frozen, page / 'inputs.sha256')
        # 各批 pnpm 裁剪时刻不同。各自核原清单后，核对依赖声明、实际文件及链接目标。
        for key in m.manifest(page / 'dependencies.sha256'):
            def same(directory):
                return re.sub(rb'(?m)^prunedAt: [^\r\n]+$', b'', (directory / key).read_bytes()) if key.endswith(
                    '.modules.yaml') else (directory / key).read_bytes()
            check(same(frozen) == same(a.WEB), '依赖清单有实质变化')
        if archive not in verified:
            check(package_files(frozen) == installed, '封存与当前页面的依赖内容不同')
            verified.add(archive)
    check(a.digest(OLD / 'server.jar') == '6c3acd6feee168331622fd7e268c168294e47f21b8cd199dbccc128935d756aa',
          '原服务版本不符')
    check(role02.PROOF.resolve() == role02.PROOF and role02.PROOF.stat().st_mode & 0o077 == 0,
          '截图目录须独占')
    return pages


def compare(lab, web, proof, args):
    """只读取浏览器汇总行，检查四个操作的实际 GET 次数。原始页面数据仅在浏览器内部校对。"""
    popen = subprocess.Popen
    with tempfile.TemporaryFile(dir=lab.work) as stream:
        def record(command, **opts):
            if command == ['node', 'tests/f019-browser.mjs']:
                opts['stdout'] = stream
            return popen(command, **opts)
        with patch.object(subprocess, 'Popen', record):
            a.browse(lab, web, proof, dict(args, scene='compare', previous=args['version'] == 'review-04', rounds=ROUNDS))
        stream.seek(0)
        line, = [v for v in stream.read().decode().splitlines() if v.startswith('对照 ')]
    stats = json.loads(line.split(' ', 2)[2])
    current = args['version'] != 'review-04'
    counts = dict(history=3+(ROUNDS+1)*(11 if current else 16), result=0, context=1)
    if args['version'] == 's4':
        # 仅后台核对走原入口。开窗、数字定位和每次回访都独立取当页及精确量。
        counts = dict(history=1, search=2+(ROUNDS+1)*11, result=0, context=1)
    expected = [('reopen', 1)]+[('next', 1), ('home', 1 if current else 4), ('second', 1 if current else 3)]*(ROUNDS+1)
    check(set(stats) == {'counts', 'measurements'} and stats['counts'] == counts
          and [(label, inc) for label, inc, _ in stats['measurements']] == expected
          and all(isinstance(ms, (float, int)) and ms > 0 for _, _, ms in stats['measurements']), '对照读次或计时不符')
    return stats


def versions(lab, service, result):
    pages = bundles()
    paired = result['case'] == 'navigation'
    steps = [('review-04', OLD), ('a05', OLD), ('role02', BASE), ('s4', service)] if paired else [
        ('review-04', service), ('a05', service), ('role02', service), ('s4', OLD)]
    result.update(webs={}, readings={}, rounds=ROUNDS if paired else None)
    browser = subprocess.check_output([os.environ['BROWSER_EXECUTABLE'], '--version'], text=True).strip()
    check(re.fullmatch(r'Google Chrome [0-9.]+', browser), '浏览器版本不符')
    result['browser'] = browser
    secret = lab.s['first']
    data = {'管理员': dict(username=m.LOGIN, password=secret), 'inspect': False, 'count': SIZE}
    for index, (name, backend) in enumerate(steps):
        directory = pages[name]
        batch = 'f019-s4-' + result['case'] + '-' + name + '-' + secrets.token_hex(5)
        proof = role02.PROOF / batch
        stamp = result['webs'][name] = dict(web=a.digest(directory/'web.sha256'),
            service=a.digest(backend/'server.jar'), inputs=a.digest(directory/'inputs.sha256'), batch=batch)
        print(name, batch, stamp['web'], stamp['service'], flush=True)
        with m.preview_server(lab, backend/'server.jar', directory/'dist', lab.work / batch, **role02.OPTIONS) as (web, owner):
            owner.call('POST', '/api/auth/logout', expect=204)
            with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
                check(response.status == 200 and response.read() == (directory/'dist/index.html').read_bytes(),
                      '页面与本批制品不同')
            admin = m.GrantBrowser(web, m.LOGIN, secret)
            if not index:
                user = role02.seed(lab, admin, SIZE)
                data.update(subject=user, renamed='林晓宁', order=a.expected(lab, SIZE))
            check(a.expected(lab, SIZE) == data['order'], '启动后顺序不同')
            original = m.counts(lab)
            args = dict(data, version=name)
            if paired:
                result['readings'][name] = compare(lab, web, proof, args)
            elif name == 's4':
                a.browse(lab, web, proof, dict(args, scene='search-previous'), script='f019-s4-browser')
            else:
                change = None
                if name == 'role02':
                    change = (lambda: role02.renamed(admin, user, data['renamed']),
                              lambda: role02.without_system_permission(lab, 'user:read'),
                              lambda: role02.without_system_permission(lab, 'user:directory:read'))
                a.browse(lab, web, proof, dict(args, scene='role02', previousService=False),
                         transition=change, script='role02-browser')
            now = m.counts(lab)
            check(now[:2] == original[:2] and now[3:] == original[3:] == (SIZE, SIZE)
                  and a.expected(lab, SIZE) == data['order'], '登记、终态、审计或顺序不符')
            admin.call('POST', '/api/auth/logout', expect=204)
        stamp.update(ledger=now, screenshots={p.name: a.digest(p) for p in sorted(proof.glob('*.png'))})
        check(stamp['screenshots'] and connections(lab) == (0, 0, 0)
              and a.digest(backend/'server.jar') == stamp['service'], '退出状态异常')
    check(pages == bundles(), '前端发生变化')


if __name__ == '__main__':
    for key in ('BROWSER_EXECUTABLE', 'PLAYWRIGHT_MODULE'):
        check(Path(os.environ.get(key, '')).is_file(), '请提供本机已核准的浏览器及自动化模块路径')
    suite({'navigation': versions, 'compatibility': versions})
