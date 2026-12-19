"""WP05 单管理员人工复核。只用本工作区核定的实包与新建回环合成库，不接受外部库或服务地址。"""
import argparse
from getpass import GetPassWarning, getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import traceback
from types import SimpleNamespace
from urllib.request import ProxyHandler, build_opener
import warnings

from t04_mysql import APP, LOGIN, Lab, check, run, success
from t04_r02 import FRESH, ROLES, USERS, preview_server
from t05 import WAREHOUSES, deploy, unit, warehouse
from wp05_auth import DIRECTORY, READ, RESET, context
from wp05_browser import STOP
from wp05_directory import fixed_sample
from wp05_reliability_browser import inventory
from wp05_reliability_client import GrantBrowser, lookup, preview, register
from wp05_reliability_cost import connections, launch
from wp05_reliability_http import counts

ARCHIVE = APP.parent / '.local-archive/wp05'
BACKEND = ARCHIVE / 'reliability-stage4-20261217-001/backend21'
WEB = ARCHIVE / 'reliability-stage5-20261217-002/final-ui/web02'
DELIVERY = ARCHIVE / 'stage4-20261217-001/jdk21/baseline'
EVIDENCE = APP / 'docs/evidence/wp05/reliability-stage5-supplement'
ACCOUNTS = {'管理员': LOGIN, 'IT': 'staff003', '人事': 'staff004'}


def manifest(path):
    items = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        check(name not in items and not Path(name).is_absolute() and '..' not in Path(name).parts,
              '清单路径无效')
        items[name] = digest
    check(bool(items), '清单为空')
    return items


def verify(base, index):
    for name, expected in manifest(index).items():
        file = base / name
        check(file.resolve() == file and file.is_file(), '缺少原件或路径包含链接')
        with file.open('rb') as stream:
            check(hashlib.file_digest(stream, 'sha256').hexdigest() == expected, '输入与封存候选不符')


def preflight():
    """先核验候选、源码、脚本、交付原件和本地工具，再创建临时资源。"""
    verify(APP.parent, EVIDENCE / 'manual.sha256')
    verify(APP, BACKEND / 'inputs.sha256')
    verify(APP / 'web', WEB / 'inputs.sha256')
    verify(APP / 'web', WEB / 'dependencies.sha256')
    verify(DELIVERY, DELIVERY / 'checksums.sha256')
    check(inventory(WEB / 'dist') == manifest(WEB / 'web.sha256'), '页面制品不匹配')
    check(success(run(['node', '-v']), 'Node') == 'v22.16.0', '请使用 Node 22.16.0')
    check((APP / 'web/node_modules/vite/bin/vite.js').is_file(), '缺少现有 Vite')
    java = Path(os.environ['JAVA_HOME']) / 'bin/java' if 'JAVA_HOME' in os.environ else 'java'
    version = run([java, '-version'])
    check(version.returncode == 0 and '"21.0.6"' in version.stderr, '请使用候选 JDK 21.0.6')
    image = success(run(['docker', 'image', 'inspect', 'mysql:8.4.13', '--format', '{{.Id}}']), 'MySQL 镜像')
    check(image == 'sha256:07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b',
          'MySQL 镜像与本机基线不符')


def passwords(smoke):
    if smoke:
        return {name: secrets.token_hex(24) for name in ACCOUNTS.values()}
    check(sys.stdin.isatty() and sys.stderr.isatty(), '需要交互终端')
    # 无法关闭终端回显时直接停止，禁止 getpass 退回普通明文输入。
    warnings.simplefilter('error', GetPassWarning)
    result = {}
    for label, name in ACCOUNTS.items():
        while True:
            value = getpass(f'{label} 本次独立练习口令，请勿使用真实密码（15 字符以上） ')
            if (15 <= len(value) and len(value.encode()) <= 1024 and value.strip()
                    and not any(c in value for c in '\r\n\0') and value not in result.values()
                    and value == getpass('再输入一次确认 ')):
                result[name] = value
                break
            print('不满足要求、与其他岗位重复或两次不一致，请重新输入。')
    return result


def prepare(lab, client, keys, more=False):
    """走真实管理接口创建岗位。对照样本原始口令随机，仅在本进程使用。"""
    rows = fixed_sample(lab, client)
    catalog = client.catalog()
    roles = {}
    for code, rights in [('it-reset', [DIRECTORY, RESET]), ('hr-pause', [DIRECTORY, STOP]),
                         ('reader', [READ]), ('east-query', ['warehouse:read']), ('desk-check', [])]:
        roles[code] = client.role(code, [catalog[right]['id'] for right in rights])
    for index, role, expected in [(3, 'it-reset', {DIRECTORY, RESET}),
                                  (4, 'hr-pause', {DIRECTORY, STOP}), (5, 'reader', {READ})]:
        item = rows[index]
        name = item['username']
        path = f"{USERS}/{item['id']}"
        if name in keys:
            client.web.secret_values.add(keys[name])
            client.call('POST', path + '/reset-password', {'newPassword': keys[name]}, 204)
        check(client.grant(path + '/roles/' + roles[role]), '未分配指定角色')
        employee = GrantBrowser(client.web, name, keys.get(name, item['password']))
        context(employee, expected)
        employee.call('POST', '/api/auth/logout', expect=204)
    org = unit(client, 'SUPPLY')['id']
    for code, name in [('EAST', '东仓'), ('WEST', '西仓')]:
        client.call('POST', WAREHOUSES, {**warehouse(code, org), 'name': name})
    if more:
        # 用另一角色产生 11 次可复核的添加、解除。待核项最后登记，停止后仍是最近一笔。
        extra = client.role('check-repeat', [])
        path = f"{ROLES}/{extra}/permissions/{catalog[DIRECTORY]['id']}"
        for index in range(11):
            check(client.grant(path) if index % 2 == 0 else client.call('DELETE', path), '翻页样本办理失败')
    # 只登记，不执行。原管理员正常退出后，复核人员可用同一身份找回并明确停止。
    base = ROLES + '/' + roles['desk-check'] + '/permissions'
    original = counts(lab)
    check(original[3] == original[4], '准备岗位后仍有未决')
    if more:
        check(original[3] == 20, '翻页样本数量不符')
    proposal = preview(client, base + '/' + catalog[DIRECTORY]['id'])
    receipt = register(client, proposal)['receipt']
    check(receipt['state'] == 'PENDING' and lookup(client, receipt) == receipt, '待办找回不符')
    check(client.call('GET', base) == [] and counts(lab) == (*original[:3], original[3] + 1, original[4]),
          '登记不应授予权限或产生业务审计')
    client.call('POST', '/api/auth/logout', expect=204)
    target = {'roleId': roles['desk-check'], 'permissionId': catalog[DIRECTORY]['id']}
    if more:
        target['more'] = True
    return base, target


def review(web, keys, output, smoke, target):
    with build_opener(ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
        check(response.status == 200 and response.read() == (WEB / 'dist/index.html').read_bytes(),
              '回环页面与候选不符')
    if not smoke:
        print('准备完成。请使用独立浏览器窗口打开', web.origin + '/login')
        print('  '.join(f'{label} {name}' for label, name in ACCOUNTS.items()))
        if target.get('more'):
            print('45 户、两仓、六个练习角色。请先在「我的授权办理」核对 20＋1 条记录，返回首页后停止唯一待执行项。')
        else:
            print('45 户、两仓、五个练习角色。先由管理员在「我的授权办理」核对并停止唯一待执行项。')
        print(f"对照目标为添加权限，角色 ID {target['roleId']}（desk-check），"
              f"权限 ID {target['permissionId']}（账户目录读取）。不一致时请先暂停。")
        input('结束练习前先保存脱敏记录并关闭页面。回车结束本次独占环境，不保留测试库。')
        return
    audience = {role: dict(username=name, password=keys[name]) for role, name in ACCOUNTS.items()}
    audience['expected'] = target
    result = subprocess.run(['node', str(Path(__file__).with_suffix('.mjs'))], cwd=APP / 'web',
                            env={**os.environ, 'WP05_ORIGIN': web.origin, 'WP05_EVIDENCE': str(output)},
                            text=True, input=json.dumps(audience), timeout=120)
    check(result.returncode == 0, '浏览器自检未完成')


def exercise(lab, keys, smoke, more=False):
    launch(lab)
    lab.s['first_id'] = 12344
    lab.save()
    lab.provision(DELIVERY)
    # 实际输入只留内存和开户工具匿名管道，此后不再保存 Lab 状态。
    lab.s['first'] = keys[LOGIN]
    for field in ('second', 'changed', 'reset'):
        lab.s[field] = secrets.token_hex(20)
    args = SimpleNamespace(jar=BACKEND / 'server.jar', tool=BACKEND / 'tool.jar', delivery=DELIVERY)
    deploy(lab, args)
    output = APP / '.local/evidence/wp05' / ('uxR3-04-manual-' + secrets.token_hex(6)) if smoke else lab.work / 'manual'
    check(output.resolve() == output and not output.exists(), '预览目录已存在或为链接')
    # Vite 的交互快捷键会抢读终端。由练习启动器独占回车，浏览器仍使用同一份 preview 配置和代理。
    os.environ['CI'] = 'true'
    with preview_server(lab, args.jar, WEB / 'dist', output, JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g',
                        SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE='10') as (web, owner):
        base, target = prepare(lab, GrantBrowser(web, LOGIN, keys[LOGIN]), keys, more)
        owner.call('POST', '/api/auth/logout', expect=204)
        before = counts(lab)
        review(web, keys, output, smoke, target)
        after = counts(lab)
        active = int(lab.query('SELECT COUNT(active) FROM reference_grant_operation', FRESH))
        print('主库登记、终态、未决', after[3], after[4], active)
        if smoke:
            check(not active and after[:2] == before[:2] and after[3] == after[4] == before[3],
                  '停止终态或授权审计不符')
            check(lab.query("SELECT COUNT(*) FROM reference_grant_operation WHERE slot='T' "
                            "AND result='NOT_EXECUTED'", FRESH) == '1', '未执行终态数量错误')
            restored = GrantBrowser(web, LOGIN, keys[LOGIN])
            check(restored.call('GET', base) == [], '练习角色不应已有权限')
            restored.call('POST', '/api/auth/logout', expect=204)
    check(connections(lab) == (0, 0, 0), '服务退出仍有连接或事务')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='随机口令，自动跑真实浏览器和主库回读，完成后退出')
    parser.add_argument('--more', action='store_true', help='准备 21 条本人授权记录，供核实跨页和末页')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    stage = '候选清单与本机环境'
    try:
        preflight()
        stage = '练习口令'
        keys = passwords(args.check)
        stage = '独占库、新装、岗位和页面'
        with tempfile.TemporaryDirectory(prefix='wp05-manual-') as temp:
            lab = Lab(temp)
            try:
                exercise(lab, keys, args.check, args.more)
            finally:
                if lab.s.get('container'):
                    lab.assert_lab()
                    success(run(['docker', 'stop', lab.s['container']]), '回收本次独占数据库')
        print('本次独占环境已结束。')
    except (KeyboardInterrupt, EOFError):
        print('练习已中断。')
        return 130
    except Exception as error:
        # 只报阶段与位置，禁止把异常中的外部命令、连接信息或用户内容写入日志。
        print('未完成', stage, type(error).__name__,
              [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.__traceback__)], file=sys.stderr)
        if stage == '候选清单与本机环境':
            print('请对照 manual.md 核实候选、依赖和本机版本。不要换用同名其他制品。', file=sys.stderr)
        elif stage == '练习口令':
            print('请使用支持关闭回显的交互终端。', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
