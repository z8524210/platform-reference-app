"""WP05 3.3 仓库范围与多来源。仅由 --scope 传入本批独占的新装实验库。"""

from t04_mysql import check
from t04_r02 import FRESH, ROLES, USERS, start
from t05 import WAREHOUSES, grant, scope, unit
from wp05_auth import context, person, without_system_permission
from wp05_grant_cost import fixture
from wp05_reliability_client import check_receipt, execution, lookup, preview, register, request, review_path
from wp05_reliability_http import complete, counts, require_bound


def warehouses(lab, admin):
    """创建 101 个连续的大整数仓库，前 100 个合法，最后一个仅作超量对照。"""
    lab.assert_lab()
    org = unit(admin, 'Stores')['id']
    actor = int(lab.s['first_id'])
    lab.query(f"""
        INSERT INTO reference_warehouse
          (id,code,name,organization_id,enabled,version,create_time,create_by,update_time,update_by)
        WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<101)
        SELECT 9000000000000000000+n,CONCAT('Store',n),CONCAT('仓库',n),{int(org)},1,1,NOW(6),{actor},NOW(6),{actor}
        FROM seq""", FRESH)
    return [str(9000000000000000000+i) for i in range(1, 102)]


def impact(review, action, coverage):
    """100 名原成员中 10 人停用。后加两人中只有一人已有其他来源。"""
    data = review['preview']
    check((data['accounts'], data['effective']) == (102, 91), '关联人数或去重后的新增人数不符')
    message = data['warehouseImpact']
    check(f'91 个账户将获得{action}仓库权限，1 个账户仍有{action}仓库权限。获得或保留该权限的账户中，{coverage}。' in message
          and '9000000000000' not in message, '多来源动作和逐人仓库范围统计不符')


def access(client, ids, editable):
    """继续使用本人入口，逐仓对照真实详情，首仓以外均无维护权限。"""
    context(client, {'warehouse:read', 'warehouse:update'} if editable else {'warehouse:read'})
    for index in (0, 1):
        detail = client.call('GET', WAREHOUSES + '/' + ids[index])
        check(detail['id'] == ids[index] and detail['canEdit'] is (editable and index == 0)
              and not detail['canToggle'], '仓库实际维护资格不符')


def exercise(lab, jar):
    lab.assert_lab()
    with start(lab, jar, FRESH) as (web, admin):
        role = fixture(lab, FRESH, admin, 1000)
        ids = warehouses(lab, admin)
        a, alice, _ = person(web, admin, 'qa.scope.a')
        b, bob, _ = person(web, admin, 'qa.scope.b')
        grant(admin, a, 'SPECIFIED', ids[:100], write_mode='SPECIFIED', write_ids=ids[:1])
        grant(admin, b, 'ALL', risk=True, write_mode='NONE')
        for uid in (a, b):
            complete(admin, f'{USERS}/{uid}/roles/{role}', 'NONE')
        other = admin.role('scope-other', [])
        catalog = admin.catalog()
        read, update = (catalog[code]['id'] for code in ('warehouse:read', 'warehouse:update'))
        complete(admin, f'{ROLES}/{other}/permissions/{read}', 'NONE')
        complete(admin, f'{ROLES}/{other}/permissions/{update}', 'NOTICE')
        complete(admin, f'{USERS}/{a}/roles/{other}', 'CHECK')

        view = f'{ROLES}/{role}/permissions/{read}'
        edit = f'{ROLES}/{role}/permissions/{update}'
        impact(preview(admin, view), '查看', '1 个账户的范围为全部仓库（含未来新增），1 个账户仅限指定仓库，90 个账户未分配查看范围，暂时无法查看任何仓库')
        complete(admin, view, 'NONE')
        access(alice, ids, True)
        access(bob, ids, False)
        original = preview(admin, edit)
        impact(original, '修改', '1 个账户仅限指定仓库，91 个账户未分配维护范围，暂时无法修改任何仓库')
        with without_system_permission(lab, 'warehouse:scope:manage'):
            hidden = preview(admin, edit)
            check(hidden['preview']['warehouseImpact'] == '仓库资格影响尚需由有权核对成员、权限和仓库范围的管理员核对。'
                  and hidden['fingerprint'] != original['fingerprint'], '缺少仓库核对资格仍披露影响或沿用原摘要')
        check(preview(admin, edit)['preview'] == original['preview'], '恢复核对资格后相同事实的预览不稳定')
        print('PASS 两批共 102 人、10 人停用、1 人重复来源，全部/指定 100/未配置，逐仓维护及不可披露')

        # 停用成员从缺省改为显式双 NONE。动作、人数和范围统计不变，版本仍须进入确认。
        lab.assert_lab()
        actor = int(lab.s['first_id'])
        lab.query(f"""INSERT INTO reference_warehouse_scope
            (subject_id,read_mode,write_mode,version,create_time,create_by,update_time,update_by)
            SELECT MIN(id),'NONE','NONE',1,NOW(6),{actor},NOW(6),{actor} FROM user_account WHERE status='DISABLED'""",
                  FRESH)
        review = preview(admin, edit)
        impact(review, '修改', '1 个账户仅限指定仓库，91 个账户未分配维护范围，暂时无法修改任何仓库')
        check(review['kind'] == 'TEXT' and review['fingerprint'] != original['fingerprint'], '停用成员修订未参与确认')
        envelope = register(admin, review)
        grant(admin, b, 'ALL', write_mode='SPECIFIED', write_ids=ids[:1])
        before = counts(lab)
        check(request(admin, *execution(edit, review, envelope), expect=409) == 'REFERENCE_POLICY_CONFLICT',
              '维护范围变更后仍沿用旧确认')
        failed = lookup(admin, envelope['receipt'])
        check_receipt(review, failed, 'CLOSED', 'NOT_EXECUTED', envelope['receipt']['operationId'])
        check(failed['claimedAt'] and counts(lab) == (*before[:4], before[4]+1), '冲突后业务或终态不符')
        require_bound(lab, role, update, False)
        revised = preview(admin, edit)
        impact(revised, '修改', '2 个账户仅限指定仓库，90 个账户未分配维护范围，暂时无法修改任何仓库')
        check(revised['fingerprint'] != review['fingerprint'], '维护范围未参与确认')
        complete(admin, edit, 'TEXT')
        access(bob, ids, True)
        summary = admin.call('GET', edit + '/removal-impact')['warehouseImpact']
        check('91 个账户将失去修改仓库权限，1 个账户仍有修改仓库权限。获得或保留该权限的账户中，1 个账户仅限指定仓库。' == summary, '移除影响不符')
        complete(admin, edit, 'NONE', False)
        access(alice, ids, True)
        access(bob, ids, False)
        print('PASS 停用成员修订进入指纹，维护范围变更旧确认 409、查证未执行，重办和独立收回后的权限正确')

        # 仅在即将销毁的合成库放入超量明细，单读和批读必须一致拒绝，独立解绑不依赖可选影响。
        lab.assert_lab()
        lab.query(f"""INSERT INTO reference_warehouse_scope_item (subject_id,warehouse_id,can_write)
            VALUES ({int(a)},{int(ids[100])},0)""", FRESH)
        before = counts(lab)
        admin.call('GET', scope(a), expect=503)
        request(admin, 'GET', review_path(edit), expect=503)
        check(counts(lab) == before, '仓库范围异常后发生授权写入')
        complete(admin, view, 'NONE', False)
        require_bound(lab, role, read, False)
        context(bob, set())
        print('PASS 101 条明细单读和必要批读均 503，无授权写入，独立解绑成功')
