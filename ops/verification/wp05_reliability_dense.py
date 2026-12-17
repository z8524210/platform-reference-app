"""WP05 修正 3.3 的独立容量样本。仅由本轮新装 HTTP 入口在独占 FRESH 中调用。"""
from t04_mysql import check
from t04_r02 import CAT, CONTEXT, FRESH, ROLES, USERS, start
from wp05_auth import DIRECTORY, READ, UPDATE, context, person, without_system_permission
from wp05_reliability_client import preview, register, request, review_path
from wp05_reliability_http import complete, conflict, counts, stop


def add_history(lab, subjects, growth):
    """模拟存量及后续增长。只追加本库无权限、已停用的普通角色关系，保留两组原有的真实授权。"""
    lab.assert_lab()
    actor = int(lab.s['first_id'])
    if not growth:
        lab.query(f"""SET SESSION cte_max_recursion_depth=10000;
            INSERT INTO permission_role(scope_id,code,name,enabled,create_time,create_by,update_time,update_by)
            WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<10000)
            SELECT 0,CONCAT('dense-inactive-',n),CONCAT('历史角色',n),0,NOW(6),{actor},NOW(6),{actor}
            FROM seq""", FRESH)
    # 每人已有一个有效角色。第二组仅第一人增长，保持两个单键都远低于 10,000。
    for i, subject in enumerate(subjects):
        historical = 9999 if i == 0 else 4999
        extra = int(growth and i < 2)
        if not growth or extra:
            offset, amount = (historical, 1) if growth else (0, historical)
            changed = lab.query(f"""INSERT INTO permission_subject_role
                (scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
                SELECT 0,{subject},id,NOW(6),{actor},NOW(6),{actor} FROM permission_role
                WHERE scope_id=0 AND code LIKE 'dense-inactive-%' AND enabled=0 ORDER BY id LIMIT {offset},{amount};
                SELECT ROW_COUNT()""", FRESH)
            check(int(changed) == amount, '历史关系夹具数量不符')
        actual = lab.query(f"""SELECT COUNT(*),SUM(r.enabled) FROM permission_subject_role s
            JOIN permission_role r ON r.scope_id=s.scope_id AND r.id=s.role_id
            WHERE s.scope_id=0 AND s.subject_id={subject}""", FRESH)
        check(actual == f'{historical+1+extra}\t1', '主体关系总量或启用来源错误')


def unavailable(admin, path):
    check(request(admin, 'GET', path, expect=503) == 'PERMISSION_STORAGE_FAILURE',
          '缺少完整事实时应明确报告读取失败')


def exercise(lab, jar):
    lab.assert_lab()
    actor = int(lab.s['first_id'])
    check(lab.query('SELECT id FROM user_account', FRESH) == str(actor)
          and lab.query('SELECT COUNT(*) FROM permission_role', FRESH) == '1'
          and counts(lab)[3:] == (0, 0), '容量对照必须使用本轮单管理员新库')
    with start(lab, jar, FRESH) as (web, admin):
        catalog = admin.catalog()
        read, warehouse, update = (catalog[code]['id'] for code in (READ, 'warehouse:read', UPDATE))
        single, pair = (admin.role('dense-' + name, []) for name in ('single', 'pair'))
        roles = (single, pair)
        people = [person(web, admin, f'qa.capacity{i}')[:2] for i in range(3)]
        subjects = [int(uid) for uid, _ in people]
        bindings = [f'{ROLES}/{role}/permissions/{warehouse}' for role in roles]
        scopes = [f'{ROLES}/{role}/permissions/{read}' for role in roles]
        for role, binding in zip(roles, bindings, strict=True):
            complete(admin, binding, 'NONE')
            complete(admin, f'{ROLES}/{role}/permissions/{update}', 'NOTICE')
        for (uid, employee), role in zip(people, (single, pair, pair), strict=True):
            complete(admin, f'{USERS}/{uid}/roles/{role}', 'CHECK')
            context(employee, {'warehouse:read', UPDATE})

        # 成员关系存在但用户资格已缺失，必需的影响计算不能把它漏掉后继续。
        orphan = admin.role('dense-orphan', [])
        check(orphan.isdecimal(), '合成角色标识错误')
        lab.query(f"""INSERT INTO permission_subject_role
            (scope_id,subject_id,role_id,create_time,create_by,update_time,update_by)
            SELECT 0,MAX(id)+1,{orphan},NOW(6),{actor},NOW(6),{actor} FROM user_account""", FRESH)
        before = counts(lab)
        unavailable(admin, review_path(f'{ROLES}/{orphan}/permissions/{read}'))
        add_history(lab, subjects, False)
        for size, path in enumerate(scopes, 1):
            review = preview(admin, path)
            check(review['kind'] == 'TEXT' and review['preview']['accounts'] == size
                  and review['preview']['effective'] == size, '恰好上限时遗漏资格或来源')
        check(counts(lab) == before, '独立预览影响了授权或登记')
        # 先有一笔尚未发送业务的同资源扩权，紧急收回前必须先由本人明确停止。
        pending = register(admin, preview(admin, bindings[0]))['receipt']
        add_history(lab, subjects, True)
        for path, binding in zip(scopes, bindings, strict=True):
            unavailable(admin, review_path(path))
            unavailable(admin, binding + '/removal-impact')
        print('PASS 缺失成员资格阻断，单键及整批各 10000 条完整，10001 条正向影响与可选仓库影响均 503')

        with without_system_permission(lab, READ):
            permissions = set(admin.call('GET', CONTEXT)['permissions'])
            check(READ not in permissions and DIRECTORY in permissions, '缺 R 的值守资格不符')
            conflict(admin, 'ACTIVE', 'GET', review_path(bindings[0], False))
            stop(admin, pending)
            check(counts(lab) == (*before[:3], before[3]+1, before[4]+1), '未决期间办理或停止产生授权变化')
            # 不存在的目标角色不能按空角色放行。无可选披露时同样须核对必要的目标和保护事实。
            absent = int(lab.query('SELECT MAX(id)+1 FROM permission_role', FRESH))
            request(admin, 'GET', review_path(f'{ROLES}/{absent}/status', False), expect=403)
            complete(admin, f'{CAT}/{update}/status', 'NONE', False)
            for _, employee in people:
                context(employee, {'warehouse:read'})
            for i, (role, binding) in enumerate(zip(roles, bindings, strict=True)):
                unknown = admin.call('GET', binding + '/removal-impact')
                check(unknown['accountImpact']['verified'] is False and unknown['warehouseImpact'],
                      '影响未获核实却报告为已知')
                complete(admin, binding, 'NONE', False)
                context(people[i][1], set())
                complete(admin, f'{ROLES}/{role}/status', 'NONE', False)
                complete(admin, f'{USERS}/{subjects[i]}/roles/{role}', 'NONE', False)
                check(lab.query(f"""SELECT r.enabled, (SELECT COUNT(*) FROM permission_role_permission
                        WHERE role_id=r.id AND permission_id={int(warehouse)}),
                        (SELECT COUNT(*) FROM permission_subject_role WHERE role_id=r.id)
                    FROM permission_role r WHERE r.id={int(role)}""", FRESH) == f'0\t0\t{i}',
                      '停用、解绑或失效关系撤销后的实际数据不符')
            context(people[2][1], set())
        check(counts(lab) == (before[0]+7, *before[1:3], before[3]+8, before[4]+8),
              '应有七条收权审计和另一次停止，不产生确认流水')
        check(lab.query('SELECT COUNT(*) FROM reference_grant_operation WHERE active=1', FRESH) == '0',
              '收权完成仍有未决记录')
        print('PASS 缺 R 先停止未执行的本人扩权，缺目标 403，双组解绑、角色停用、撤销与全局停用，审计 +7，未决 0')
