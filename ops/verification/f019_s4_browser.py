"""F019 组合前端真实流程。由专项启动器先核实批次和服务来源、准备独占库，最后回收库。"""
import sys
from pathlib import Path

import role02 as role
import ux_browser
from t04_mysql import check
from t04_r02 import FRESH
from wp05_reliability_client import execution, lookup, preview, register, request
from wp05_reliability_http import require_bound

a = role.a
m = a.m
RECORDS = ('search', 'search-previous', 'role02')
RECOVERY = ('claimed', 'flow', 'stop')
REGRESSIONS = ('race', 'handoff', 'layout')
SCENES = (*RECORDS, *RECOVERY, 'settle', 'boundary', 'edges', *REGRESSIONS)


def verify_web(bundle):
    """本批页面、依赖和浏览器脚本与构建输入一致。封存原版仍走原目录和脚本。"""
    check(bundle.resolve() == bundle and all((bundle / name).resolve() == bundle / name
          for name in ('inputs.sha256', 'dependencies.sha256', 'web.sha256', 'dist')), '页面路径不安全')
    check(a.sources() == m.manifest(bundle / 'inputs.sha256'), '本批页面或脚本与构建输入不一致')
    m.verify(a.WEB, bundle / 'dependencies.sha256')
    check(m.inventory(bundle / 'dist') == m.manifest(bundle / 'web.sha256'), '页面清单不一致')
    m.verify(bundle / 'dist', bundle / 'web.sha256')


def records(lab, web, admin, proof, data):
    """八动作查询、目录变化和未确认窗口的旧服务拒绝。先由主库独立排序，再由浏览器逐号复核。"""
    size = 82
    user = role.seed(lab, admin, size)
    order = a.expected(lab, size)
    before = m.counts(lab)
    scene = data['scene']
    detail = dict(data, subject=user, renamed='林晓宁', count=size, order=order)
    print('八动作样本登记、终态', *before[3:], flush=True)
    steps = ()
    if scene == 'role02':
        steps = (lambda: role.renamed(admin, user, detail['renamed']),
                 lambda: role.without_system_permission(lab, 'user:read'),
                 lambda: role.without_system_permission(lab, 'user:directory:read'))
    elif scene == 'search':
        steps = (lambda: role.without_system_permission(lab, 'user:read'),)
    script = 'role02-browser' if scene == 'role02' else 'f019-s4-browser'
    a.browse(lab, web, proof, detail, transition=steps, script=script)
    after = m.counts(lab)
    check(before[:2] == after[:2] and before[3:] == after[3:] and order == a.expected(lab, size),
          '查询、复查或改名不应改变办理记录与权限审计')


def claimed(lab, web, admin, proof, data):
    """仅在新建独占库复用 WP05R 的单列故障。原权限恢复且已受理未提交才进入浏览器封存。"""
    lab.assert_lab()
    check(m.counts(lab)[3:] == (0, 0), '已受理场景需要独占空样本')
    role_id = admin.role('claim-recovery', [])
    permission = admin.catalog()['product:read']['id']
    path = f'{m.ROLES}/{role_id}/permissions/{permission}'
    review = preview(admin, path)
    envelope = register(admin, review)
    before = m.counts(lab)
    grants = lab.query('SHOW GRANTS FOR runtime')
    privilege = f'INSERT (result) ON {FRESH}.reference_grant_operation'
    lab.query(f'REVOKE {privilege} FROM runtime')
    try:
        request(admin, *execution(path, review, envelope), expect=503)
    finally:
        lab.query(f'GRANT {privilege} TO runtime')
        check(lab.query('SHOW GRANTS FOR runtime') == grants, '独占库应用权限恢复不一致')
    original = envelope['receipt']
    row = lookup(admin, original)
    check(row['state'] == 'CLAIMED' and row['operationId'] == original['operationId'] and
          m.counts(lab) == before, '未形成同号已受理未提交样本')
    require_bound(lab, role_id, permission, False)
    a.browse(lab, web, proof, dict(data, scene='claimed'), script='f019-s4-browser')
    final = lookup(admin, original)
    check(final['operationId'] == row['operationId'] and final['result'] == 'SEALED' and
          final['state'] == 'CLOSED', '未按原号封存')
    require_bound(lab, role_id, permission, False)
    now = m.counts(lab)
    check(now[:2] == before[:2] and now[3:] == (1, 1), '封存不应改变授权、确认或重复登记')


def pending(lab, web, keys, proof, data):
    """快速分页完整流程包含原申请明确停止，另支持仅复现场景。"""
    base, _ = a.sample(lab, web, keys, 81)
    before = m.counts(lab)
    if data['scene'] == 'flow':
        a.browse(lab, web, proof, data,
                 transition=lambda: role.without_system_permission(lab, 'role:permission:manage'))
        check(m.counts(lab) == before, '续页、查证及失权不应写入业务')
        proof = proof.with_name(proof.name + '-stop')
    a.browse(lab, web, proof, dict(data, scene='stop'))
    now = m.counts(lab)
    check(now[:2] == before[:2] and now[3:] == (81, 81), '明确停止终态或审计不符')
    admin = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
    check(admin.call('GET', base) == [], '明确停止后不应授予权限')
    admin.call('POST', '/api/auth/logout', expect=204)


def regression(lab, web, keys, proof, data):
    """沿用三岗交接、并行办理和窄屏断言，复核办理与仓库范围变更的主库事实。"""
    _, target = m.prepare(lab, m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN]), keys)
    scene = data['scene']
    if scene == 'race':
        admin = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
        for i in range(22):
            admin.role(f'choice-{i:02d}', [])
        admin.call('POST', '/api/auth/logout', expect=204)
    before, scopes = m.counts(lab), ux_browser.scope_audits(lab)
    a.browse(lab, web, proof, dict(data, expected=target), script='ux-' + scene)
    ux_browser.check_ledger(lab, scene, before)
    change = ux_browser.scope_audits(lab) - scopes
    check(change == (0 if scene == 'layout' else 2), '仓库范围变更审计增量不符')
    print('仓库范围变更审计增量', change, flush=True)


def run(lab, secret, service: Path, bundle: Path, proof: Path, scene, *, inspect=False):
    """每场景用新装独占库和全新截图目录。交互复核由现有浏览器管道逐张等待本机确认。"""
    lab.assert_lab()
    check(scene in SCENES, '未知浏览器场景')
    check(not inspect or (sys.stdin.isatty() and scene in (*RECORDS, *RECOVERY)),
          '逐图复核仅用于交互终端的筛选、统计、对象与恢复场景')
    check(proof.parent == role.PROOF and proof.resolve() == proof and not proof.exists(), '需要全新独立截图目录')
    check((proof.parent.stat().st_mode & 0o077) == 0, '截图根目录须限制为本人访问')
    check(lab.s['first_id'] == 12344 and m.counts(lab)[3:] == (0, 0), '需要本批独占合成环境')
    jar = service / 'server.jar'
    check(jar.resolve() == jar and jar.is_file(), '服务包路径不安全')
    digest = a.digest(jar)
    verify_web(bundle)
    print('浏览器场景', scene, '批次', proof.name, '服务', digest, '页面', a.digest(bundle / 'web.sha256'), flush=True)
    keys = m.passwords(True)
    keys[m.LOGIN] = secret
    data = {label: dict(username=name, password=keys[name]) for label, name in m.ACCOUNTS.items()
            if name == m.LOGIN or scene in REGRESSIONS}
    data.update(scene=scene, version='s4', inspect=inspect)
    with m.preview_server(lab, jar, bundle / 'dist', lab.work / proof.name, **role.OPTIONS) as (web, owner):
        owner.call('POST', '/api/auth/logout', expect=204)
        with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
            check(response.status == 200 and response.read() == (bundle / 'dist/index.html').read_bytes(),
                  '回环页面与本批制品不一致')
        if scene in RECORDS or scene == 'claimed':
            admin = m.GrantBrowser(web, m.LOGIN, secret)
            execute = claimed if scene == 'claimed' else records
            execute(lab, web, admin, proof, data)
            admin.call('POST', '/api/auth/logout', expect=204)
        elif scene in ('boundary', 'edges'):
            a.boundaries(lab, web, keys, proof, data, scene == 'boundary')
        elif scene == 'settle':
            a.settlements(lab, web, keys, proof, data)
        elif scene in REGRESSIONS:
            regression(lab, web, keys, proof, data)
        else:
            pending(lab, web, keys, proof, data)
        print('主库登记、终态', *m.counts(lab)[3:], flush=True)
    check(m.connections(lab) == (0, 0, 0), '服务未释放连接或事务')
    check(a.digest(jar) == digest, '运行期间服务包变更')
    verify_web(bundle)
