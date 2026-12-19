"""UX-R3 本人授权记录真实 HTTP 对照。只核验当前候选，独占临时库，不接受外部地址或凭据。"""
import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import os
from pathlib import Path
import secrets
import sys
import tempfile
import traceback
from types import SimpleNamespace

from t03_http import server
from t04_r02 import CAT, CONTEXT, FRESH, ROLES, USERS
from t05 import governance_fixture
from ux_r3_cost import ROOT, inputs, require
from wp05_auth import DIRECTORY, READ, person, without_system_permission
from wp05_reliability_client import (
    OPS, check_receipt, execution, lookup, lookup_request, preview, register, registration, request
)
from wp05_reliability_http import by_key, complete, conflict, counts, finish, search, stop


HISTORY = OPS + '/history'
RECENT = OPS + '/recent'
AFTER = 'X-Grant-After'


def item(receipt, role=None, permission=None):
    """用办理前独立读取的目标建立白名单。旧行及不涉及的维度必须为 null。"""
    return dict(receipt=receipt, roleName=role and role['name'], roleCode=role and role['code'],
                permissionName=permission and permission['name'], permissionCode=permission and permission['code'])


def cursor(row):
    receipt = row['receipt']
    return ('C' if receipt['state'] == 'CLOSED' else 'A') + receipt['operationId']


def history(client, expected, after=None):
    headers = {} if after is None else {AFTER: cursor(after)}
    page = request(client, 'GET', HISTORY, headers=headers)
    require(page == dict(items=expected[:20], hasNext=len(expected) > 20)
            and type(page['hasNext']) is bool, '历史字段、本人范围、排序、补页或续页状态不符')


def compare(lab, client, rows, hidden=()):
    """rows 按登记先后给出，同一时刻以登记先后为准。旧契约先取物理页，新版先过滤。"""
    before = counts(lab)
    ordered = sorted(reversed(rows), key=lambda r: (
        r['receipt']['state'] != 'CLOSED', datetime.fromisoformat(r['receipt']['createdAt'])), reverse=True)
    expected = [r for r in ordered if r not in hidden]
    require(len({cursor(r)[1:] for r in rows}) == len(rows), '预期中出现重复办理')
    for start in range(0, len(expected) + 1, 20):
        history(client, expected[start:], expected[start - 1] if start else None)
    if expected and len(expected) % 20:
        history(client, [], expected[-1])
    for start in range(0, len(ordered) + 1, 20):
        path = RECENT if not start else RECENT + '?pageNumber=' + str(start // 20 + 1)
        recent = request(client, 'GET', path)
        require(recent == [r['receipt'] for r in ordered[start:start + 20] if r not in hidden],
                '旧版最近记录的字段、顺序或现权过滤不符')
    require(counts(lab) == before, '只读查证改写办理或审计')


def changed(client, after):
    conflict(client, 'CHANGED', 'GET', HISTORY, None, {AFTER: after})


def parameters(lab, client, row):
    """非法续页不退回第一页，也不将该头解释为登记、查号或旧版翻页参数。"""
    before = counts(lab)
    valid = cursor(row)
    for suffix in ('?pageNumber=1', '?actorId=12344', '?action=ASSIGN_ROLE', '?after=1', '?limit=20'):
        request(client, 'GET', HISTORY + suffix, expect=400)
    for bad in ('', valid[1:], valid[:-1], valid + '0', 'a' + valid[1:], 'C' + 'A' * 32,
                'A' + '0' * 32, 'X' + valid[1:], valid + ',' + valid):
        request(client, 'GET', HISTORY, headers={AFTER: bad}, expect=400)
    for headers in ({AFTER: valid, AFTER.lower(): valid}, {'X-Grant-Operation': valid[1:]},
                    {'X-Grant-Extra': 'unexpected'}):
        request(client, 'GET', HISTORY, headers=headers, expect=400)
    for path in (RECENT, OPS + '/result'):
        request(client, 'GET', path, headers={AFTER: valid}, expect=400)
    changed(client, 'C' + secrets.token_hex(16))
    require(counts(lab) == before, '无效输入改变了办理或审计')
    print('PASS 历史参数与头边界、查空、旧接口隔离，拒绝未写入', flush=True)


@contextmanager
def renamed_permission(lab, original):
    """沿用客户保留展示名夹具。目录没有在线改名入口，仅改本库的普通商品查询展示名。"""
    lab.assert_lab()
    require(original['code'] == 'product:read', '改名对象不符')
    target = f"id={int(original['id'])} AND code='product:read'"
    saved = original['name'].encode().hex()
    temporary = '合成商品查询新名称'.encode().hex()

    def change(before, after):
        lab.assert_lab()
        require(lab.query(f"""UPDATE permission_definition SET name=CONVERT(UNHEX('{after}') USING utf8mb4)
            WHERE {target} AND HEX(name)='{before.upper()}'; SELECT ROW_COUNT()""", FRESH) == '1',
                '保留名夹具未精确变更')

    change(saved, temporary)
    try:
        yield
    finally:
        change(temporary, saved)


def labels(lab, admin, role, permission):
    """首次登记后改名并重复登记。同一原键不重发执行资格，新办理保留当时不同的名称。"""
    base = ROLES + '/' + role['id']
    path = base + '/permissions/' + permission['id']
    review = preview(admin, path)
    require(review['kind'] == 'NONE', '查询绑定应为普通确认')
    envelope = register(admin, review)
    body = registration(review, envelope['registrationKey'])
    pending = item(envelope['receipt'], role, permission)
    compare(lab, admin, [pending])
    renamed = admin.call('PUT', base, {'name': '合成查询岗位新名称', 'description': None})
    require(renamed['name'] != role['name'] and renamed['code'] == role['code'], '角色未按预期改名')
    with renamed_permission(lab, permission):
        current = admin.catalog()[permission['code']]
        require(current['name'] != permission['name'] and current['id'] == permission['id'], '权限新名未生效')
        before = counts(lab)
        require(request(admin, 'POST', OPS, body) == dict(envelope, created=False, proof=None), '重复登记不一致')
        compare(lab, admin, [pending])
        require(counts(lab) == before, '重复登记产生额外办理或审计')
        first = finish(admin, review, envelope, 'CHANGED', request(admin, *execution(path, review, envelope)))
        second = complete(admin, path, 'NONE', False)
        rows = [item(first, role, permission), item(second, renamed, current)]
        before = counts(lab)
        require(request(admin, 'POST', OPS, body) == dict(envelope, created=False, proof=None, receipt=first)
                and by_key(admin, envelope['registrationKey']) == first and lookup(admin, first) == first,
                '后续解除覆盖原办理或重发执行资格')
        require(counts(lab) == before, '已结重复登记改变业务或审计')
    require(admin.catalog()[permission['code']] == permission, '目录原值未恢复')
    compare(lab, admin, rows)
    require(admin.call('GET', base + '/permissions') == [], '历史添加不代表当前仍绑定')
    print('PASS 真实登记、改名、重复登记、执行与解除，两次快照各存原四列，旧回执不增字段', flush=True)
    return rows, renamed


def old_records(lab, admin, subject, role, protected, *, volume=21):
    """只给本库空角色合成未执行旧行。保护目标默认占满 SQL 首批，成本专项另测长段。"""
    lab.assert_lab()
    actor, uid, rid = int(lab.s['first_id']), int(subject), int(role)
    require(volume in (21, 1000, 10000), '未批准的样本数量')
    size = volume if protected else 1
    require(actor != uid and lab.query(f"""SELECT COUNT(*) FROM reference_grant_operation
        WHERE family='SUBJECT_ROLE' AND key1={uid} AND key2={rid}""", FRESH) == '0', '旧行资源非空')
    records = lab.query(f"""
        SET SESSION cte_max_recursion_depth=10000;
        CREATE TEMPORARY TABLE samples (n INT PRIMARY KEY, op BINARY(16) NOT NULL);
        INSERT INTO samples WITH RECURSIVE nums(n) AS
            (SELECT 1 UNION ALL SELECT n+1 FROM nums WHERE n<{size})
            SELECT n,RANDOM_BYTES(16) FROM nums;
        SET @at_time=NOW(6);
        START TRANSACTION;
        INSERT INTO reference_grant_operation
            (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,protocol,action,expected,
             confirmation_type,parameter_hash,predecessor,created_at,closed_at)
            SELECT op,'R',0,'SUBJECT_ROLE',{uid},{rid},{actor},RANDOM_BYTES(16),'grant-v1','REVOKE_ROLE',0,
                   'NONE',RANDOM_BYTES(32),COALESCE(LAG(op) OVER (ORDER BY n),UNHEX(REPEAT('00',16))),@at_time,@at_time
            FROM samples ORDER BY n;
        INSERT INTO reference_grant_operation
            (operation_id,slot,scope_id,family,key1,key2,actor_id,protocol,action,expected,result,reason,created_at)
            SELECT op,'T',0,'SUBJECT_ROLE',{uid},{rid},{actor},'grant-v1','REVOKE_ROLE',0,
                   'NOT_EXECUTED','REJECT',@at_time FROM samples ORDER BY n;
        COMMIT;
        SELECT LOWER(HEX(op)),@at_time FROM samples ORDER BY n""", FRESH)
    keys = [line.split('\t') for line in records.splitlines()]
    require(len(keys) == size, '未生成预期的旧行')
    admin.web.secret_values.update(key for key, _ in keys)
    identity = keys[-1][0]
    key = dict(operationId=identity)
    if protected:
        request(admin, *lookup_request(key), expect=403)
        changed(admin, 'C' + identity)
        # 受保护行只用作物理位置的占位，不能拿到真实回执。
        return [item(dict(operationId=value, state='CLOSED', createdAt=created)) for value, created in keys]
    receipt = lookup(admin, key)
    target = dict(subjectId=subject, roleId=role, permissionId=None)
    check_receipt(dict(action='REVOKE_ROLE', target=target), receipt, 'CLOSED', 'NOT_EXECUTED', identity)
    return [item(receipt)]


def visibility(lab, admin, rows, protected):
    """按当前动作核对各个方向。授权与撤销同资源，缺少完整读取时二者可见性不同。"""
    compare(lab, admin, rows, protected)
    checks = [(READ, {'ASSIGN_ROLE'}), ('user:role:manage', {'ASSIGN_ROLE', 'REVOKE_ROLE'}),
              ('role:permission:manage', {'BIND_PERMISSION', 'UNBIND_PERMISSION'}),
              ('role:enable', {'ENABLE_ROLE'}), ('role:disable', {'DISABLE_ROLE'}),
              ('permission:status:manage', {'ENABLE_PERMISSION', 'DISABLE_PERMISSION'})]
    for code, actions in checks:
        hidden = [r for r in rows if r['receipt'].get('action') in actions]
        require({r['receipt']['action'] for r in hidden} == actions, '未覆盖预期的动作方向')
        with without_system_permission(lab, code):
            require(code not in admin.call('GET', CONTEXT)['permissions'], '受控失权未生效')
            compare(lab, admin, rows, protected + hidden)
            for action in actions:
                row = next(r for r in hidden if r['receipt']['action'] == action)
                changed(admin, cursor(row))
                request(admin, *lookup_request(row['receipt']), expect=403)
            if code == READ:
                revoked = next(r['receipt'] for r in rows if r['receipt'].get('action') == 'REVOKE_ROLE')
                require(lookup(admin, revoked) == revoked, '完整读取失效错误影响了撤销回执')
        require(code in admin.call('GET', CONTEXT)['permissions'], '原动作未恢复')
        compare(lab, admin, rows, protected)
    print('PASS 连续 21 笔保护目标后补满 20 并续至第 21 项，缺完整读取仅排除授予，恰剩 20 无下一页', flush=True)
    print('PASS 真实失权与恢复覆盖八方向，无名称旧行不补现名', flush=True)


def active(lab, admin, other, rows, protected, role, permission):
    """仅将本次唯一未受理登记的开始时刻前移。五分钟到期不会关单，仍须本人明确停止。"""
    path = f"{ROLES}/{role['id']}/permissions/{permission['id']}"
    order = preview(admin, path)
    envelope = register(admin, order)
    lab.assert_lab()
    require(lab.query(f"""UPDATE reference_grant_operation SET created_at=created_at-INTERVAL 6 MINUTE
        WHERE slot='R' AND active=1 AND claimed_at IS NULL AND actor_id={int(lab.s['first_id'])}
        AND family='ROLE_PERMISSION' AND key1={int(role['id'])} AND key2={int(permission['id'])};
        SELECT ROW_COUNT()""", FRESH) == '1', '超期登记夹具不唯一')
    conflict(admin, 'EXPIRED', *execution(path, order, envelope))
    expired = lookup(admin, envelope['receipt'])
    check_receipt(order, expired, 'PENDING', None, envelope['receipt']['operationId'])
    first = item(expired, role, permission)
    second = item(register(admin, preview(admin, ROLES + '/' + role['id'] + '/status', False))['receipt'], role)
    compare(lab, admin, [*rows, first, second], protected)
    visible = [r for r in reversed(rows) if r not in protected]
    history(admin, [first, *visible], second)
    history(admin, visible, first)
    changed(other, cursor(second))
    changed(admin, 'C' + cursor(first)[1:])
    closed = item(stop(admin, second['receipt']), role)
    changed(admin, cursor(second))
    history(admin, visible, closed)
    compare(lab, admin, [*rows, first, closed], protected)
    ended = item(stop(admin, expired), role, permission)
    changed(admin, cursor(first))
    compare(lab, admin, [*rows, ended, closed], protected)
    require(admin.call('GET', path.rsplit('/', 1)[0]) == []
            and admin.call('GET', ROLES + '/' + role['id'])['enabled'], '过期或停止错误改变了实际授权')
    print('PASS 两笔未决优先，过期仍可查，停止后旧 A 锚点失效，C 续页不重复活动项', flush=True)


def exercise(lab, manual):
    manual.launch(lab)
    lab.assert_lab()
    lab.s['first_id'] = 12344
    lab.save()
    lab.provision(manual.DELIVERY)
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(20)
    args = SimpleNamespace(jar=manual.BACKEND / 'server.jar', tool=manual.BACKEND / 'tool.jar')
    manual.deploy(lab, args)
    with server(lab, str(args.jar), FRESH, PLATFORM_AUTH_ACCESS_TTL='20m',
                JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2 -Xms512m -Xmx1g') as web:
        admin = manual.GrantBrowser(web, manual.LOGIN, lab.s['first'])
        uid, person_client, _ = person(web, admin, 'qa.history')
        protected_id, identity = governance_fixture(lab, admin)
        other = manual.GrantBrowser(web, identity['username'], identity['password'])
        compare(lab, admin, [])
        catalog = admin.catalog()
        base = ROLES + '/' + admin.role('history-role', [])
        rows, role = labels(lab, admin, admin.call('GET', base), catalog['product:read'])
        parameters(lab, admin, rows[0])
        changed(other, cursor(rows[0]))
        conflict(other, 'UNAVAILABLE', *lookup_request(rows[0]['receipt']))
        compare(lab, other, [])
        compare(lab, person_client, [])
        other_row = item(stop(other, register(other, preview(other, base + '/status', False))['receipt']), role)
        compare(lab, other, [other_row])
        changed(admin, cursor(other_row))
        compare(lab, admin, rows)
        print('PASS 独立经办人、普通员工、按号与本人分页范围一致', flush=True)

        mutable = catalog['product:update']
        for enabled in (False, True):
            rows.append(item(complete(admin, base + '/status', 'NONE', enabled), role))
            # 系统管理员仍有原始绑定，恢复敏感写入要求 CHECK。
            status = CAT + '/' + mutable['id'] + '/status'
            rows.append(item(complete(admin, status, 'CHECK' if enabled else 'NONE', enabled), permission=mutable))
            compare(lab, admin, rows)
        assignment = f"{USERS}/{uid}/roles/{role['id']}"
        for enabled in (True, False):
            rows.append(item(complete(admin, assignment, 'NONE', enabled), role))
        require(request(admin, 'GET', search('recent', rows[-1]['receipt'])) ==
                [rows[-1]['receipt'], rows[-2]['receipt']], '原有同资源精确查询丢失方向')
        legacy = admin.role('legacy-history', [])
        rows.extend(old_records(lab, admin, uid, legacy, False))
        path = base + '/permissions/' + catalog[DIRECTORY]['id']
        for n in range(12):
            rows.append(item(complete(admin, path, 'NONE', n % 2 == 0), role, catalog[DIRECTORY]))
        require(len(rows) == 21, '可见边界样本数量不符')
        protected = old_records(lab, admin, protected_id, legacy, True)
        rows.extend(protected)
        visibility(lab, admin, rows, protected)
        active(lab, admin, other, rows, protected, role, catalog[DIRECTORY])
        compare(lab, other, [other_row])
        compare(lab, person_client, [])
        expected = len(rows) + 3
        require(counts(lab)[3:] == (expected, expected) and lab.query(
            'SELECT COUNT(*) FROM reference_grant_operation WHERE active=1', FRESH) == '0',
                '登记和终态未配平或仍有未决')
        print('PASS 登记与终态各', expected, '笔，含 22 笔合成未执行旧行，无未决', flush=True)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    try:
        manual = inputs(False)
        root = ROOT / 'history'
        require(root.resolve() == root, '拒绝链接目录')
        root.mkdir(mode=0o700, exist_ok=True)
        require(root.stat().st_mode & 0o077 == 0 and root.stat().st_uid == os.getuid(), '非私有目录')
        print('UX-R3 history', datetime.now().isoformat(), 'script',
              hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'jar',
              hashlib.sha256((manual.BACKEND / 'server.jar').read_bytes()).hexdigest(), flush=True)
        with tempfile.TemporaryDirectory(prefix='mysql-', dir=root) as temp:
            lab = manual.Lab(temp)
            try:
                exercise(lab, manual)
            finally:
                if lab.s.get('container'):
                    lab.assert_lab()
                    manual.success(manual.run(['docker', 'stop', lab.s['container']]), '回收本次隔离库')
    except (Exception, KeyboardInterrupt) as error:
        print('未完成', type(error).__name__,
              [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.__traceback__)], file=sys.stderr)
        return 1
    print('本人授权记录核验结束，已回收独占资源。', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
