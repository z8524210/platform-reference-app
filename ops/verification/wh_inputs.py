"""固定 S06 / C01 和整改页面。预制包的信任来自 L3 封存材料，不从待验包生成。"""
import csv
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import zipfile

from t04_mysql import APP, IMAGE, Lab, run, success
from wp05_manual import manifest
from f019_browser import digest

S06 = APP / 'docs/evidence/f019-s4/jvm/s06'
PROGRAM = APP / 'docs/evidence/l3-verify-01/program.sha256'
MYSQL = 'sha256:07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b'
RUNTIME = dict(java='21.0.6', mysql=MYSQL, zone='+08:00')
BROWSER = dict(node='v22.16.0', chrome='Google Chrome 159.0.8154.108', playwright='1.62.1')
PINS = {
    'server.jar': 'c5994ea8932c81a35066137d57a198f82467b1be08dc37dbba877b5374198f35',
    'tool.jar': 'd524f0f18be41cc047d30483d3910c82f69e15352c50874a23e78c3a38a29af2',
    'sql/manifest.txt': 'c4d3a34f1fa4bbbdcf7fe94a2b4431826d4f9e238542b943ae2acbc9a053defb',
    'sql/checksums.sha256': '39774e3e37ae719a91d203b48466ee65c3b1c1a7ed11ba006c0f2ef6db91b7cf',
    'sql/README.md': 'f66dd22c088a1fa35632eb782edb534aad3371adf2eded4188c7fdcaac82aeb5',
}
PAGE = {
    'page/inputs.sha256': 'cafc8aa9db670fdb95293147668265d691916c0b61b4e1cc3a566e10a23c9ec7',
    'page/dependencies.sha256': '12042ba744e5e77a65fc5d09265f0420f767e8d1c67a28e650a5e04ce5a6922d',
    'page/web.sha256': 'da85ff44ed105ae9d4bdd61659bfeb3ed3d054870718683fd36907280b312e9c',
}


class Refusal(Exception):
    """只传固定诊断，未知路径、正文和外部工具原文不入报告。"""


def require(ok, reason):
    if not ok:
        raise Refusal(reason)


def regular(path):
    return path.resolve() == path and path.is_file()


def files(root, skip=()):
    require(root.resolve() == root and root.is_dir(), '目录缺失或越界，请还原独立目录')
    found = set()
    for directory, dirs, names in os.walk(root, onerror=lambda err: fail_walk()):
        here = Path(directory)
        for item in dirs + names:
            path = here / item
            require(not path.is_symlink(), '发现链接，请使用原件')
        if here == root:
            dirs[:] = [name for name in dirs if name not in skip]
        for name in names:
            if name != '.DS_Store':
                found.add((here / name).relative_to(root).as_posix())
    return found


def fail_walk():
    raise Refusal('目录不可读，无法核实集合')


def verify(root, expected, label):
    for name, sha in expected.items():
        path = root / name
        require(regular(path) and digest(path) == sha, label + '缺件或摘要不符，请恢复可信交付原件 ' + name)


def platform_jars():
    """预检和只读对账使用同一组封存来源，不能从待验目录反推预期。"""
    verify(S06, {'inputs.sha256': '1faac5073db36414868638f3872aaa9beaf76f9d3225c6af52d072e36c60983d',
                 'embedded.tsv': '4b78fdb85f57fbd5dcb2f8d8677fe62e1d94298980b31279349efbc1bf921690'}, 'S06 来源')
    with (S06 / 'embedded.tsv').open() as stream:
        jars = {r['name']: r['C01AndResolvedSha256'] for r in csv.DictReader(stream, delimiter='\t')
                if r['jdk'] == '21' and r['server'] == r['C01AndResolvedSha256']}
    require(len(jars) == 20, 'C01 装配记录不全')
    return jars


def program_digest():
    require(regular(PROGRAM), '缺验证程序来源，请恢复随仓清单')
    scripts = manifest(PROGRAM)
    require(files(APP / 'ops/verification', ('__pycache__',)) - {'warehouse.json'} ==
            {k.removeprefix('ops/verification/') for k in scripts}, '验证目录文件有增删，请核验新版本')
    verify(APP, scripts, '验证程序')
    return digest(PROGRAM)


def candidate(base, browser):
    require(base.is_dir() and base == base.resolve() and base.stat().st_uid == os.getuid(),
            '候选目录不存在、归属不符或越界，请提供本机独立原件')
    jars = platform_jars()
    sources = manifest(S06 / 'inputs.sha256')
    require({f'{d}/{p}' for d in ('server', 'bootstrap-tool', 'sql') for p in files(APP/d, ('target',))}
            == set(sources), '后端或 SQL 文件增删，请核对 S06 输入')
    verify(APP, sources, '生产输入')
    pins = dict(PINS)
    verify(base, pins, '候选')
    for name, sha in jars.items():
        require(regular(base / 'platform' / name), '缺提供方原件，请取 C01 消费仓库 ' + name)
        pins['platform/' + name] = sha
    verify(base / 'platform', jars, '同坐标平台制品')
    with zipfile.ZipFile(base / 'server.jar') as archive:
        for name, sha in jars.items():
            require(hashlib.sha256(archive.read('BOOT-INF/lib/' + name)).hexdigest() == sha, '服务嵌入库不符')
    sql = base / 'sql'
    pins.update({'sql/' + k: v for k, v in manifest(sql / 'checksums.sha256').items()})
    verify(sql, manifest(sql / 'checksums.sha256'), '交付 SQL')
    for name, data in Lab.delivery_scripts(sql):
        module = name.split('/')[0][3:]
        with zipfile.ZipFile(base / 'platform' / f'capability-{module}-starter-0.2.0-SNAPSHOT.jar') as starter:
            require(starter.read('db/platform/' + module + '/' + Path(name).name) == data, '交付 SQL 与 Starter 不同')
    if browser or (base / 'page').exists():
        verify(base, PAGE, '整改页面')
        pins.update(PAGE)
        dist = manifest(base / 'page/web.sha256')
        pins.update({'page/dist/' + k: v for k, v in dist.items()})
        verify(base / 'page/dist', dist, '页面产物')
    require(files(base) == set(pins), '候选文件增删，请按清单重新交接')
    if browser:
        web = APP / 'web'
        page = manifest(base / 'page/inputs.sha256')
        require(files(web, ('node_modules', 'dist')) == set(page), '前端输入增删，请核对构建与测试文件')
        verify(web, page, '前端输入')
        verify(web, manifest(base / 'page/dependencies.sha256'), '预览依赖')
        require(regular(web / 'node_modules/.modules.yaml') and (web / 'node_modules/vite/bin/vite.js').is_file(),
                '缺本批预览工具')
    program = program_digest()
    result = dict(server=pins['server.jar'], tool=pins['tool.jar'], platform=digest(S06 / 'embedded.tsv'),
                  sql=pins['sql/manifest.txt'], source=digest(S06 / 'inputs.sha256'), program=program)
    if browser:
        result.update(web=PAGE['page/web.sha256'], webInputs=PAGE['page/inputs.sha256'])
    if (APP / '.git').exists():
        git = lambda *args: success(run(['git', *args], cwd=APP), 'Git')
        result.update(head=git('rev-parse', 'HEAD'), status=hashlib.sha256(
            (git('status', '--porcelain', '-uall') + git('diff', 'HEAD', '--binary')).encode()).hexdigest())
    return result


def docker(*args):
    return success(run(['docker', *args]), 'Docker')


def local_engine():
    require(not any(os.getenv(k) for k in ('DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS_VERIFY', 'DOCKER_CONFIG'))
            and docker('context', 'inspect', '--format', '{{.Endpoints.docker.Host}}').startswith('unix:///'),
            '仅允许本机 Unix Docker 上下文，移除连接覆盖')


def tools(browser):
    require(sys.version_info >= (3, 11) and __debug__ and sys.dont_write_bytecode, '需要 Python 3.11+ -B 且开启断言')
    require(not any(k.startswith(('SPRING_', 'PLATFORM_', 'REFERENCE_', 'L3_', 'VITE_', 'SERVER_', 'WP05_'))
                    or k in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'NODE_OPTIONS', 'NODE_PATH')
                    for k in os.environ), '存在运行覆盖，请使用干净进程')
    local_engine()
    require(docker('image', 'inspect', IMAGE, '--format', '{{.Id}}') == MYSQL, '请准备核准的 MySQL 8.4.13 镜像')
    java = Path(os.getenv('JAVA_HOME', '')) / 'bin/java'
    require(java.is_absolute() and java.is_file() and f'"{RUNTIME["java"]}"' in run([java, '-version']).stderr,
            '请设置 JAVA_HOME 指向 21.0.6')
    versions = dict(RUNTIME, python=sys.version.split()[0],
                    openssl=success(run(['openssl', 'version']), 'OpenSSL'))
    with socket.socket() as port:
        port.bind(('127.0.0.1', 0))
    if browser:
        module = Path(os.getenv('PLAYWRIGHT_MODULE', ''))
        chrome = Path(os.getenv('BROWSER_EXECUTABLE', ''))
        require(module.is_absolute() and module.is_file() and chrome.is_absolute() and chrome.is_file(),
                '请显式设置 PLAYWRIGHT_MODULE 与 BROWSER_EXECUTABLE')
        versions.update(node=success(run(['node', '-v']), 'Node'), chrome=success(run([chrome, '--version']), 'Chrome'),
                        playwright=json.loads((module.parent / 'package.json').read_text())['version'])
        require(BROWSER.items() <= versions.items(), '核对 Node / Chrome / Playwright 版本')
    return versions


def browser_ready():
    check = run(['node', '--input-type=module', '-e',
                 'const {chromium}=await import(process.env.PLAYWRIGHT_MODULE);'
                 'const browser=await chromium.launch({executablePath:process.env.BROWSER_EXECUTABLE});'
                 'await browser.close()'])
    require(check.returncode == 0, 'Chrome 启动或退出失败，请核实本机浏览器执行权限')
