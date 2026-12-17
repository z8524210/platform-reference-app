"""WP05 A24 隔离实库演练。只接受受限归档和新 JDK21 服务包，禁止传入已有数据库。"""
import argparse
import os
from pathlib import Path
import secrets
import tempfile
from urllib.request import Request, urlopen
from zipfile import ZipFile

import wp01_upgrade as wp01
from wp05_upgrade_writes import preserve, replay, rotate
from t04_mysql import APP, DB, LOGIN, check, run, success
from t04_r02 import Browser, CAT, CONTEXT, PAGE, USERS, preview_server, start
from t05 import WAREHOUSES, visible
from wp01_upgrade import snapshot
from wp05_upgrade_state import DIRECTORY, FULL, REVIEW, TABLES, UPGRADE, Matrix, digest, preflight


def inputs(old, platform, jar):
    """锚定旧版源码、交付物、升级原件与页面。用新服务实际入包字节核对第二阶段 JDK21 平台。"""
    check(digest((old / 'inventory.sha256').read_bytes()) ==
          'c654a0570549423ee19a8651c7361bdf4d01bda6f7d9a0461ced76bb7e82526b', '第一阶段索引错批')
    for item in (old / 'inventory.sha256').read_text().splitlines():
        expected, name = item.split(maxsplit=1)
        check(digest((old / name).read_bytes()) == expected, '旧件摘要不符 ' + name)
    historical = old / 'upgrade'
    first_hop = historical / 'wp01-r01/sql/upgrade'
    check(wp01.UPGRADE.read_bytes() == (first_hop / wp01.UPGRADE.name).read_bytes()
          and wp01.REVIEW.read_bytes() == (first_hop / wp01.REVIEW.name).read_bytes(), '第一跳脚本必须匹配')
    check(digest((platform / 'inventory.sha256').read_bytes()) ==
          '5c4f2582ac33084d75d8133d88030b04ed0884558287a1cb9c4ca093aa08a724', '第二阶段索引错批')
    for item in (platform / 'inventory.sha256').read_text().splitlines():
        expected, name = item.split(maxsplit=1)
        check(digest((platform / name).read_bytes()) == expected, '第二阶段原件不符 ' + name)
    check(wp01.DDL.read_bytes() == (historical / 'pre-wp05/sql/initialization' / wp01.DDL.name).read_bytes(),
          '不应改变 V001 结构')
    delivery = historical / 'final21/target/delivery/baseline'
    for name, value in Matrix.delivery_scripts(delivery):
        check((platform / 'jdk21/sql' / name).read_bytes() == value, 'V1 来源不符')
    expected = {x.name: digest(x.read_bytes()) for x in (platform / 'jdk21/repository/com/platform').rglob('*.jar')}
    with ZipFile(jar) as server:
        actual = {Path(p).name: digest(server.read(p)) for p in server.namelist()
                  if p.startswith('BOOT-INF/lib/') and Path(p).name in expected}
    check(len(actual) == 20 and all(expected[k] == value for k, value in actual.items()), 'JDK21 平台错批')
    early = historical / 'old/server/target/reference-server-0.1.0-SNAPSHOT.jar'
    dual = historical / 'verify21/server/target' / early.name
    previous = old / 'search21' / early.name
    for label, path in [('T05',early), ('WP01',dual), ('R01',previous), ('WP05',jar),
                        ('WP01_SQL',wp01.UPGRADE), ('WP05_SQL',UPGRADE), ('review_SQL',REVIEW)]:
        print(label, digest(path.read_bytes()))
    return delivery, early, dual, previous


def legacy_risk(lab, previous, ids, logins):
    """在 WP01 实办后用旧版演示只写风险。收回该来源，保留真实撤权、注销及已消费 Cookie 作为降版核验依据。"""
    uid = ids['absent']
    with start(lab, previous, DB) as (web, admin):
        role = admin.role('pre-update', [admin.catalog()['user:update']['id']])
        assignment = f'{USERS}/{uid}/roles/{role}'
        check(admin.grant(assignment, 'CHECK'), '旧版只写样本')
        client = Browser(web, *logins['absent'])
        path = f'{USERS}/{uid}/profile'
        client.call('PUT', path, {'nickname':'旧版独立修改'})
        rows = lab.query(REVIEW.read_text(), DB).splitlines()
        check(any(row.split('\t')[:6] == [uid,'NORMAL','0','0','1','1'] for row in rows), '未列出仅修改人员')
        check(admin.call('DELETE', assignment), '未撤回旧调用')
        client.call('PUT', path, {'nickname':'拒绝写入'}, 403)
        check(not any(row.split('\t')[:6] == [uid,'NORMAL','0','0','1','1']
                      for row in lab.query(REVIEW.read_text(), DB).splitlines()), '仍有仅修改调用')
        reader = Browser(web,*logins['reader'])
        consumed = rotate(reader)
        revoked = reader.token
        reader.call('POST','/api/auth/logout',expect=204)
        web.rejected_before_expiry(revoked)
        blocked = Browser(web, *logins['former'], status=401)
        check(blocked.token is None, '已停用账户不应登录')
        print('A24 old U-only 200 -> revoke -> 403; old login disabled 401; consumed refresh, revoked session')
        return revoked, consumed


def recovery(lab, previous, dist, data):
    """只允许与备份匹配的业务、数据库权限、旧服务、静态页和认证配置共同恢复到新的空库。"""
    ids, logins = data[:2]
    revoked, consumed = legacy_risk(lab, previous, ids, logins)
    def idle():
        check(lab.query('SELECT COUNT(*) FROM information_schema.innodb_trx') == '0',
              '发现未结束事务，不能继续')
    idle()
    before = lab.position()
    backup = snapshot(lab, DB)
    rows = snapshot(lab, DB, TABLES)
    grants = lab.grants(DB)
    check(lab.position() == before and lab.query(f"""
       SELECT read_mode,write_mode,version FROM reference_warehouse_scope WHERE subject_id={ids['editor']}""", DB)
          == 'NONE\tNONE\t4', '恢复点不能取实办前的首跳数据')
    print('WP01 recovery point', *before, '26 tables', digest(rows), 'runtime grants', digest('\n'.join(grants).encode()))
    end = lab.migrate(DB)
    after = snapshot(lab, DB)
    idle()
    check(end == lab.position() and lab.grants(DB) == grants, '恢复前有未批准变化')
    # 原库与已提交数据保持原样。恢复目标独立，在同实例验证密钥、账号、运行授权和静态页均配套。
    restored = lab.restore('wp05restored', backup, runtime=True)
    check(snapshot(lab, restored, TABLES) == rows and lab.grants(DB) == grants, '恢复后 26 表或原授权不一致')
    check(lab.query('SELECT COUNT(*) FROM permission_definition', restored) == '27', '恢复点权限数不符')
    login_at = lab.position()
    with preview_server(lab, previous, dist, lab.work / 'recovery', db=restored) as (web, admin):
        check(lab.position() != login_at, '恢复后首次登录应有独立写入')
        for asset in sorted(p for p in dist.rglob('*') if p.is_file()):
            relative = asset.relative_to(dist).as_posix()
            request = Request(web.origin + '/' + relative, headers={'Cache-Control':'no-cache'})
            with urlopen(request, timeout=8) as response:
                check(response.read() == asset.read_bytes(), '旧版静态资源不匹配 ' + relative)
        check(len(admin.catalog()) == 27 and DIRECTORY not in admin.call('GET', CONTEXT)['permissions'],
              '旧版策略未恢复')
        check(len(admin.call('GET', WAREHOUSES + PAGE)['items']) == 3, '首户原业务异常')
        visible(Browser(web, *logins['editor']), [])
        Browser(web, *logins['former'], status=401)
        Browser(web, *logins['absent']).call('PUT', f"{USERS}/{ids['absent']}/profile", {'nickname':'不可恢复'},403)
        web.me(revoked, expected=401)
        replay(Browser(web,*logins['reader']),consumed)
    print('A24 restored WP01 point: static assets, runtime grants, old configuration and 27 permissions; '
          '3 warehouses; 401 disabled/session/refresh, 403 revoked; login writes after', *login_at)
    return backup, after


def policies(lab, jar, db, flags):
    """分别经现行入口变更 D/R 策略并核对另一项，原 1/0 组额外验证旧组合。"""
    with start(lab, jar, db) as (web, admin):
        initial = admin.catalog()
        check(len(initial) == 28 and set(admin.call('GET', CONTEXT)['permissions']) == set(initial),
              '系统权限或菜单不匹配')
        for code in (DIRECTORY,FULL):
            for key, field in enumerate(('delegable','additionalSensitive')):
                old = flags[key] == '1'
                for expected in (old, not old):
                    admin.call('PUT', f"{CAT}/{initial[code]['id']}/policy",
                               {field: not expected,'expected':expected},204)
                    rows = dict(row.split('\t') for row in lab.query("""
                        SELECT permission_code,CONCAT(delegable,additional_sensitive)
                        FROM reference_permission_policy WHERE permission_code IN ('user:read','user:directory:read')
                        """, db).splitlines())
                    changed = flags[:key] + str(int(not expected)) + flags[key+1:]
                    check(rows == {c: changed if c == code else flags for c in (DIRECTORY,FULL)},
                          '目录与完整读取策略出现联动')
        print('A24 independent R/D flags',db,flags,'8 changes OK')
        if db == DB:
            import wp05_auth
            wp05_auth.upgraded(lab,web,admin,db)


def mixed(lab, jar, db, expected):
    with start(lab, jar, db) as (_, admin):
        reply = admin.call('GET', CONTEXT)
        check(len(reply['permissions']) == expected and any(child['route']=='UserManagement'
              for menu in reply['menus'] for child in menu['children']), '错版样本未实际覆盖授权菜单')
        admin.call('GET', CAT + PAGE, expect=503)
        admin.call('GET', USERS + PAGE, expect=503)
        print('A10 mixed', db, 'login and access-context 200; expected blocked permissions/users 503')


def matrix(lab, jar, old, before, after):
    # 原库 R=1/0，已直接升级。复验重复执行和四组独立去向。
    result = lab.sql(lab.request(DB) + UPGRADE.read_text(), DB)
    check(result.returncode != 0 and 'WP05_catalog' in result.stderr and snapshot(lab, DB) == after,
          '重复执行未拦截')
    mixed(lab, jar, lab.restore('wp05old', before, runtime=True), 27)
    mixed(lab, old, lab.restore('wp05new', after, runtime=True), 28)
    policies(lab, jar, DB, '10')
    for flags in ('00','01','11'):
        db = lab.restore('wp05flags' + flags, before, runtime=True)
        lab.query(f"""UPDATE reference_permission_policy SET delegable={flags[0]},additional_sensitive={flags[1]}
                     WHERE permission_code='user:read';
                     UPDATE permission_definition SET name='客户保留名称' WHERE code='user:read'""", db)
        lab.migrate(db, flags, lose_receipt=flags=='01')
        policies(lab, jar, db, flags)
    db = lab.restore('wp05unknown', before, runtime=True)
    # 故意无法取得回执，核对人员也无权读取提交位置。保全该库，不恢复、不重试、不开放业务。
    lab.sql(lab.request(db) + UPGRADE.read_text(), db)
    check(lab.sql('SHOW BINARY LOG STATUS', db, 'runtime').returncode != 0, '运行角色不应获日志权限')
    check(lab.query('SELECT COUNT(*) FROM permission_definition', db) == '28', '未知状态对照失败')
    print('A24 unknown outcome: no receipt, commit proof unavailable to runtime, preserve and stop')
    preflight(lab, before)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage1', type=Path, help='stage1-20261217-001 归档')
    parser.add_argument('stage2', type=Path, help='stage2-20261217-002 归档')
    parser.add_argument('server', type=Path, help='对应阶段二制品的 JDK21 新服务')
    args = parser.parse_args()
    artifacts = inputs(args.stage1, args.stage2, args.server)
    delivery, early, dual, previous = artifacts
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-upgrade-') as root:
        lab = Matrix(root)
        try:
            lab.start_lab('+08:00')
            lab.register()
            wp01.install_t05(lab, delivery, early)
            data = wp01.employees(lab, early)
            wp01.upgrade(lab, data[0])
            wp01.verify_application(lab, dual, *data)
            before, after = recovery(lab, previous, args.stage1 / 'dist', data)
            matrix(lab,args.server,previous,before,after)
            preserve(lab,args.server,after)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker','stop',lab.s['container']]), '回收隔离实例')
                print('A24 isolated instance stopped')


if __name__ == '__main__':
    main()
