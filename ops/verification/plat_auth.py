"""PLAT-AUTH-01。在独占、自动回收的 MySQL 中验证真实撤权顺序、跨表读取和并发写入。"""
# covers: server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java
# covers: server/src/main/java/com/platform/reference/iam/auth/CatalogRequest.java
# covers: server/src/main/java/com/platform/reference/iam/authorization/ManagementAuthorization.java
# covers: server/src/main/java/com/platform/reference/warehouse/WarehouseService.java
# covers: server/src/main/java/com/platform/reference/organization/OrganizationService.java
# covers: server/src/main/java/com/platform/reference/product/ProductService.java
# covers: server/src/main/resources/mapper/ReferenceWarehouseMapper.xml
# covers: server/src/test/java/com/platform/reference/warehouse/CandidateSelectionIT.java
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
from xml.etree import ElementTree

from t04_mysql import Lab, LOGIN, check, run, success
from t04_r02 import Browser, CAT, FRESH, PAGE, ROLES, USERS
from t05 import deploy, details, grant, proposal, scope, unit, warehouse, PRODUCTS, UNITS, WAREHOUSES
from wp05_reliability_client import GrantBrowser, request
from wp05_reliability_cost import emit, host, launch


def await_row(lab, table, value, state='WAITING'):
    """必须观察到指定主键上的记录锁，不把线程排队或时间接近当作数据库争用。"""
    check(table in ('reference_product', 'reference_warehouse', 'user_account', 'organization_unit')
          and value.isdecimal() and state in ('GRANTED', 'WAITING'), '未知测试锁')
    sql = f"""SELECT COUNT(*) FROM performance_schema.data_locks WHERE OBJECT_SCHEMA='{FRESH}'
              AND OBJECT_NAME='{table}' AND INDEX_NAME='PRIMARY' AND LOCK_TYPE='RECORD'
              AND LOCK_DATA='{value}' AND LOCK_STATUS='{state}'"""
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        if int(lab.query(sql)) > 0:
            return
        time.sleep(.04)
    raise AssertionError('未观察到预期锁：' + table + ' ' + state)


@contextmanager
def hold(lab, table, key):
    """一次性管理连接只锁测试行，离开时回滚。故障时终止该连接，外层还会回收自建容器。"""
    lab.assert_lab()
    check(table in ('reference_product', 'reference_warehouse', 'user_account', 'organization_unit') and key.isdecimal(), '测试目标')
    cmd = ['docker', 'exec', '-i', '-e', 'MYSQL_PWD', lab.s['container'], 'mysql', '-N', '--batch', '--skip-reconnect',
           '--protocol=TCP', '-h127.0.0.1', '-uroot', FRESH]
    proc = subprocess.Popen(cmd, env={**os.environ, 'MYSQL_PWD': lab.s['root']}, text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        proc.stdin.write(f'START TRANSACTION; SELECT id FROM {table} WHERE id={key} FOR UPDATE;\n')
        proc.stdin.flush()
        await_row(lab, table, key, 'GRANTED')
        yield
    finally:
        try:
            done, _ = proc.communicate('ROLLBACK;\n', timeout=8)
            check(proc.returncode == 0 and done.strip() == key, '临时行锁未按预期结束')
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise


def token(client):
    return client.call('GET', '/api/auth/csrf')['token']


def product_case(lab, admin, web, pool, codes, mode):
    """先完成核权的新请求进入行等待，随后撤权，再以同一真实会话检查拒绝与原事务终态。"""
    login = 'race.' + mode
    password = secrets.token_hex(20)
    uid = admin.create(login, password)
    user = USERS + '/' + uid
    role = admin.role('edit-' + mode, [codes['product:update']])
    relation = user + '/roles/' + role
    admin.grant(relation)
    actor = Browser(web, login, password)
    item = admin.call('POST', PRODUCTS, {'code': 'R-' + mode, 'name': '原名', 'unit': '件'})
    key = item['id']
    path = PRODUCTS + '/' + key
    edit = {'version': item['version'], 'name': '先核权', 'description': None}
    csrf = token(actor)
    deny = 401 if mode == 'disable' else 403
    with hold(lab, 'reference_product', key):
        first = pool.submit(request, actor, 'PUT', path, edit, csrf=csrf)
        await_row(lab, 'reference_product', key)
        if mode == 'revoke':
            check(admin.call('DELETE', relation), '撤权应生效')
        elif mode == 'disable':
            admin.call('PUT', user + '/status', {'status': 'DISABLED'}, 204)
        elif mode == 'role':
            admin.call('PUT', ROLES + '/' + role + '/status', {'enabled': False})
        else:
            raise AssertionError('未知时序')
        check(not first.done(), '先核权的一笔应仍在写前等待')
        request(actor, 'PUT', path, edit, expect=deny, csrf=csrf)
    reply = first.result(timeout=10)
    final = admin.call('GET', path)
    check(reply['version'] == item['version'] + 1 == final['version'] and final['name'] == edit['name'], '授权前后错误终态')
    request(actor, 'PUT', path, {**edit, 'version': final['version']}, expect=deny, csrf=csrf)
    check(admin.call('GET', path) == final, '拒绝后不应落库')
    if mode == 'revoke':
        admin.grant(relation)
        again = request(actor, 'PUT', path, {**edit, 'version': final['version'], 'name': '重新授权'}, csrf=csrf)
        check(again['version'] == final['version'] + 1 and admin.call('GET', path)['name'] == '重新授权',
              '重新授权后本次请求未使用新权限')
    emit(case=mode, first=200, subsequent=deny, committedWhileFirstBlocked=True)


def relations(lab, admin, actors, pool):
    """仓库启用先锁组织，组织停用待取得同一行的写锁后，必须看到已经提交的启用仓库。"""
    node = unit(admin, 'RaceOrg')
    key = node['id']
    wh = admin.call('POST', WAREHOUSES, warehouse('RaceStore', key))
    path = WAREHOUSES + '/' + wh['id']
    office = UNITS + '/' + key
    old = admin.call('PUT', path + '/status', {'enabled': False, 'version': wh['version']})
    left, right = actors[:2]
    cs1, cs2 = token(left), token(right)
    enable = {'enabled': True, 'version': old['version']}
    disable = {'enabled': False, 'version': node['version']}
    with hold(lab, 'reference_warehouse', wh['id']):
        enabled = pool.submit(request, left, 'PUT', path + '/status', enable, csrf=cs1)
        await_row(lab, 'reference_warehouse', wh['id'])
        blocked = pool.submit(request, right, 'PUT', office + '/status', disable, expect=409, csrf=cs2)
        await_row(lab, 'organization_unit', key)
        check(not enabled.done() and not blocked.done(), '必须建立双方交错')
    check(enabled.result()['version'] == old['version'] + 1, '启用仓库未提交')
    rejected = blocked.result()
    check(rejected == 'REFERENCE_POLICY_CONFLICT', '并发业务冲突不可误报为无权访问')
    emit(case='organization-after-node-lock', rejected=rejected)
    check(admin.call('GET', path)['enabled'], '启用仓库终态')
    current = next(row for row in admin.call('GET', UNITS) if row['id'] == key)
    check(current['enabled'] and current['version'] == node['version'], '组织没有完整回滚')
    # 反向次序：组织先停用，旧页仓库不得再启用，名称仍然可见。
    previous = admin.call('PUT', path + '/status', {'version': old['version'] + 1, 'enabled': False})
    admin.call('PUT', office + '/status', disable)
    admin.call('PUT', path + '/status', {'version': previous['version'], 'enabled': True}, 409)
    row = admin.call('GET', path)
    check(not row['enabled'] and row['organizationName'] == 'RaceOrg部门', '停用组织不可作为有效新归属，历史仍可读')
    return row


def scope_race(lab, admin, web, pool, codes):
    """用东仓锁证明授权已结束。只改西仓或撤销东仓都能先提交，后续请求必须使用新范围。"""
    org = unit(admin, 'ScopeOrg')
    store = admin.call('POST', WAREHOUSES, warehouse('Scoped', org['id']))
    other = admin.call('POST', WAREHOUSES, warehouse('SecondScope', org['id']))
    p = WAREHOUSES + '/' + store['id']
    pwd = secrets.token_hex(20)
    uid = admin.create('race.scope', pwd)
    role = admin.role('scope-operation', [codes['warehouse:read'], codes['warehouse:update']])
    admin.grant(USERS + '/' + uid + '/roles/' + role)
    grant(admin, uid, 'SPECIFIED', [store['id'], other['id']], risk=True)
    actor = Browser(web, 'race.scope', pwd)
    # 同一人的另一座仓库被锁住时，本仓不能因授权时遍历明细而等待那一行。
    with hold(lab, 'reference_warehouse', other['id']):
        row = pool.submit(actor.call, 'GET', p).result(timeout=8)
        check(row['id'] == store['id'] and row['canEdit'], '关联了无关仓库')
    emit(case='unrelated-warehouse', returnedWhileLocked=True)
    for label, mode, ids in [('只改西仓', 'SPECIFIED', [store['id']]), ('撤销东仓', 'NONE', [])]:
        change = proposal(admin, uid, mode, ids, risk=False)
        cs1, cs2 = token(actor), token(admin)
        with hold(lab, 'reference_warehouse', store['id']):
            write = pool.submit(request, actor, 'PUT', p, details(row, label), csrf=cs1)
            await_row(lab, 'reference_warehouse', store['id'])
            revoke = pool.submit(request, admin, 'PUT', scope(uid), change, csrf=cs2)
            check(revoke.result(timeout=8) is True and not write.done(), '范围调整不得等待原请求释放仓库锁')
            actor.call('GET', WAREHOUSES + '/' + other['id'], expect=403)
            if mode == 'NONE':
                actor.call('GET', p, expect=403)
            else:
                check(actor.call('GET', p)['canEdit'], '只改西仓不可改变东仓维护资格')
        check(write.result()['version'] == row['version'] + 1, '获准业务版本不符')
        row = admin.call('GET', p)
        check(row['name'] == label, '获准业务没有完成')
        emit(case='scope-while-writing', changed=mode, scopeCommittedBeforeWrite=True, authorized=200)
    actor.call('GET', p, expect=403)
    saved = admin.call('GET', p)
    actor.call('PUT', p, details(saved, '越仓写'), 403)
    check(saved['name'] == '撤销东仓' and admin.call('GET', p) == saved, '撤权后错误落库')
    check(actor.call('GET', WAREHOUSES + PAGE)['totalItems'] == 0, '无范围总数泄露')
    emit(case='scope-before-write', authorized=200, revoked=True, subsequent=403)


def unrelated_writes(lab, actors, pool):
    """商品甲等行锁时，商品乙和仓库应能提交。超时只用于防止夹具永久等待。"""
    left, right, observer = actors
    a, b = [left.call('POST', PRODUCTS, {'code': 'ITEM' + str(i), 'name': '轴承', 'unit': '件'})
            for i in (1, 2)]
    wa = left.call('POST', WAREHOUSES, warehouse('Depot', unit(left, 'Office')['id']))
    product = PRODUCTS + '/' + a['id']
    other = PRODUCTS + '/' + b['id']
    store = WAREHOUSES + '/' + wa['id']
    row = right.call('GET', store)
    changed = {'name': '甲', 'description': None, 'version': a['version']}
    csrf = token(left)
    with hold(lab, 'reference_product', a['id']):
        waiting = pool.submit(request, left, 'PUT', product, changed, csrf=csrf)
        await_row(lab, 'reference_product', a['id'])
        right.call('PUT', other, {**changed, 'name': '乙', 'version': b['version']})
        right.call('PUT', store, details(row, '新仓'))
        check(not waiting.done() and observer.call('GET', other)['name'] == '乙'
              and observer.call('GET', store)['name'] == '新仓', '无关行必须能独立提交')
    check(waiting.result()['version'] == a['version'] + 1, '原请求未独立提交')
    emit(independentWrites=True)


def parallel_profiles(lab, admin, actors, pool):
    """一个资料请求在目标账户行等待时，另一个目标能提交。旧原值不能覆盖已提交结果。"""
    left, right = actors[:2]
    one, two = [admin.create('profiles.' + key, secrets.token_hex(20)) for key in ('one', 'two')]
    first, second = USERS + '/' + one, USERS + '/' + two
    first_body = {'original': admin.call('GET', first)['profile'], 'nickname': '新资料甲'}
    second_body = {'original': admin.call('GET', second)['profile'], 'nickname': '新资料乙'}
    csrf = token(left)
    with hold(lab, 'user_account', one):
        pending = pool.submit(request, left, 'PUT', first + '/profile', first_body, csrf=csrf)
        await_row(lab, 'user_account', one)
        reply = pool.submit(right.call, 'PUT', second + '/profile', second_body).result(timeout=8)
        check(reply['id'] == two and admin.call('GET', second)['profile']['nickname'] == '新资料乙'
              and not pending.done(), '不同目标不应串行办理')
    check(pending.result(timeout=8)['profile']['nickname'] == '新资料甲', '原资料更新未生效')
    left.call('PUT', first + '/profile', {**first_body, 'nickname': '过时操作'}, 409)
    check(admin.call('GET', first)['profile']['nickname'] == '新资料甲', '陈旧编辑覆盖了已提交值')
    emit(case='parallel-profiles', otherCommittedBeforeRelease=True, stale=409)


def organization_chain(lab, admin):
    """目标共享锁与祖先读取分开验证。只有本次临时库允许构造旧库坏数据，用后还原。"""
    lab.assert_lab()
    root = unit(admin, 'ChainTop')['id']
    middle = unit(admin, 'ChainMiddle', root)['id']
    leaf = unit(admin, 'ChainEnd', middle)['id']
    check(all(key.isdecimal() for key in (root, middle, leaf)), '组织标识')
    cs = token(admin)
    for change, status, code in [('enabled=0', 409, 'REFERENCE_POLICY_CONFLICT'),
                                 ('deleted=1', 404, 'ORGANIZATION_NOT_FOUND'),
                                 ('parent_id=' + leaf, 409, 'ORGANIZATION_TREE_CONFLICT')]:
        try:
            lab.query('UPDATE organization_unit SET ' + change + ' WHERE id=' + root, FRESH)
            check(request(admin, 'POST', WAREHOUSES, warehouse('ChainCheck', leaf), expect=status, csrf=cs) == code,
                  '错误处理组织祖先链')
            check(lab.query("SELECT COUNT(*) FROM reference_warehouse WHERE code='ChainCheck'", FRESH) == '0',
                  '无效祖先仍写仓库')
        finally:
            lab.query('UPDATE organization_unit SET enabled=1,deleted=0,parent_id=NULL WHERE id=' + root, FRESH)
    stored = admin.call('POST', WAREHOUSES, warehouse('ChainCheck', leaf))
    check(admin.call('GET', WAREHOUSES + '/' + stored['id'])['organizationId'] == leaf, '祖先链恢复后归属不符')
    emit(case='organization-ancestors', disabled=409, deleted=404, cycle=409, restored=True)


def hidden_organization(lab, admin, row):
    """篡改仅限独占夹具。已删或其他域的组织都不能补名，分页不能静默丢行。"""
    lab.assert_lab()
    key = row['organizationId']
    check(key.isdecimal(), '组织主键')
    path = WAREHOUSES + '/' + row['id']
    for change, status, code in [('deleted=1', 404, 'ORGANIZATION_NOT_FOUND'),
                                 ('scope_id=19', 404, 'ORGANIZATION_NOT_FOUND'),
                                 ("name=' '", 503, 'ORGANIZATION_STORAGE_FAILURE')]:
        try:
            lab.query('UPDATE organization_unit SET ' + change + ' WHERE id=' + key, FRESH)
            for target in (path, WAREHOUSES + PAGE):
                check(request(admin, 'GET', target, expect=status) == code, '异常关联未明确拒绝')
        finally:
            lab.query("UPDATE organization_unit SET deleted=0, scope_id=0, name='RaceOrg部门' WHERE id=" + key, FRESH)
        check(admin.call('GET', path) == row, '组织恢复后仓库不一致')
    emit(unavailableNames=True)


def search_compare(lab, args, admin, web, codes):
    """用真实分权身份造标准样例。另一个 JVM 只读核验，不与夹具变更并发。"""
    org = unit(admin, 'North')['id']
    wid = admin.call('POST', WAREHOUSES, warehouse('First', org))['id']
    hidden = admin.call('POST', WAREHOUSES, warehouse('Second', org))['id']

    def role(name, *permissions):
        return admin.role(name, [codes[code] for code in permissions])

    source = role('wh-owner', 'warehouse:read', 'warehouse:update')
    read = role('see', 'product:read')
    read2 = role('see-more', 'product:read')
    edit = role('use', 'product:update')
    off = role('old-use', 'product:update')
    env = {**os.environ, **lab.env(FRESH, 'runtime'), 'PA_WAREHOUSE': wid, 'PA_HIDDEN': hidden}

    def create(suffix, nickname, roles, prefix=None):
        login = 'seek.' + suffix
        password = secrets.token_hex(20)
        web.secret_values.add(password)
        uid = admin.call('POST', USERS, {'username': login, 'password': password, 'profile': {'nickname': nickname}})['id']
        for rid in roles:
            admin.grant(f'{USERS}/{uid}/roles/{rid}')
        if prefix:
            env['PA_' + prefix] = Browser(web, login, password).token
            env['PA_' + prefix + '_ID'] = uid
        return uid

    operator = create('clerk', '仓库经办人', [source], 'ACTOR')
    grant(admin, operator, 'SPECIFIED', [wid], risk=True)
    create('nomatch', '王某甲', [read, read2], 'PARTIAL')
    create('a', '王强', [read, read2, edit], 'FIRST')
    create('blocked', '王某乙', [read, off], 'INACTIVE_ROLE')
    admin.call('PUT', f'{ROLES}/{off}/status', {'enabled': False})
    disabled = create('disabled', '王某丙', [read, edit])
    admin.call('PUT', f'{USERS}/{disabled}/status', {'status': 'DISABLED'}, 204)
    deleted = create('deleted', '王某丁', [read, edit])
    create('z', '小王', [read, edit], 'LAST')
    lab.assert_lab()
    check(deleted.isdecimal() and lab.query('UPDATE user_account SET deleted=1 WHERE id=' + deleted +
          ';SELECT ROW_COUNT()', FRESH) == '1', '仅构造已删除样例')
    server_dir = args.jar.parents[1]
    for key in ('FIRST', 'LAST'):
        subject = env['PA_' + key + '_ID']
        check(subject.isdecimal() and lab.query('SELECT COUNT(*) FROM reference_warehouse_scope WHERE subject_id='
                                               + subject, FRESH) == '0', '候选人不受仓范围限制')
    for revoked in (False, True):
        if revoked:
            admin.call('PUT', CAT + '/' + codes['product:update'] + '/status', {'enabled': False}, 204)
        env['PA_REVOKED'] = str(revoked).lower()
        report_dir = server_dir / 'target/surefire-reports'
        proc = run(['mvn', '-B', '-o', '-Dmaven.repo.local=' + str(args.it_repo), '-Dtest=CandidateSelectionIT', 'test'],
                   env=env, cwd=server_dir, timeout=150)
        secrets_used = [v for k, v in env.items() if k.startswith('PA_') and len(v) > 100]
        check(all(v not in proc.stdout + proc.stderr for v in secrets_used), '会话出现在输出中')
        check(proc.returncode == 0, '实库候选对照失败')
        (file,) = report_dir.glob('TEST-*.CandidateSelectionIT.xml')
        xml = file.read_text()
        check(all(v not in xml for v in secrets_used), '会话出现在报告中')
        report = ElementTree.fromstring(xml)
        check([report.get(k) for k in ['tests', 'errors', 'skipped', 'failures']] == ['1', '0', '0', '0'], '检索 IT 数量')
        emit(selection='PASS', revoked=revoked, matches=0 if revoked else 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('delivery', 'jar', 'tool'):
        parser.add_argument(arg, type=lambda value: Path(value).resolve(strict=True))
    parser.add_argument('--it-repo', type=lambda value: Path(value).resolve(strict=True),
                        help = '追加模拟人员选择及同批权威对照，必须使用该服务实际消费的隔离仓库')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='plat-auth-mysql-') as work:
        lab = Lab(work)
        lab.schemas = (FRESH,)
        try:
            launch(lab)
            lab.s['first_id'] = 12344
            lab.save()
            lab.assert_lab()
            lab.provision(args.delivery)
            deploy(lab, args)
            with host(lab, args.jar, FRESH) as (actors, _), ThreadPoolExecutor(max_workers=2) as pool:
                web = actors[0].web
                admin = GrantBrowser(web, LOGIN, lab.s['first'])
                codes = {k: item['id'] for k, item in admin.catalog().items()}
                unrelated_writes(lab, actors, pool)
                parallel_profiles(lab, admin, actors, pool)
                organization_chain(lab, admin)
                for mode in ('revoke', 'disable', 'role'):
                    product_case(lab, admin, web, pool, codes, mode)
                scope_race(lab, admin, web, pool, codes)
                row = relations(lab, admin, actors, pool)
                hidden_organization(lab, admin, row)
                if args.it_repo:
                    search_compare(lab, args, admin, web, codes)
            emit(passed=True)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占容器')
                emit(cleanup=True)


if __name__ == '__main__':
    main()
