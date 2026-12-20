"""按当前本人可见结果统计，最多开放前 50 页。S4 独占库与真实 HTTP 逐号对照。"""
from urllib.parse import urlencode

from f019_s4_facts import SEARCH, fixture, outcome
from f019_s4_lab import suite
from f019_s4_window_recovery import PENDING, RETAINED, VIEW, pending_limit, recovery
from role02_cost import PREFERENCE, host
from t04_mysql import check
from t04_r02 import FRESH, ROLES
from ux_r3_history import AFTER, HISTORY, RECENT
from wp05_auth import DIRECTORY, READ, without_system_permission
from wp05_reliability_client import check_receipt, preview, register, request
from wp05_reliability_http import conflict, counts, search


def closed_sample(lab):
    """只改独占库中的等时双维样本。最小序号落在最新一秒，终态时间全部晚于登记。"""
    fixture(lab, 'both', 1024)
    lab.assert_lab()
    changed = lab.query("""
        START TRANSACTION;
        UPDATE reference_grant_operation SET
            created_at=CASE WHEN slot='T' THEN '2024-03-05 12:00:00.000000'
                            WHEN key2<=400003 THEN '2024-03-01 00:00:00.000001'
                            WHEN key2 IN (400004,401024) THEN '2024-02-28 23:59:59.999999'
                            ELSE '2024-02-29 23:59:59.999999' END,
            closed_at=IF(slot='R','2024-03-05 12:00:00.000000',NULL),
            actor_id=IF(key2=401023,330999,12344), key1=IF(key2=401022,12344,key1),
            action=IF(key2 IN (400003,400004),'ASSIGN_ROLE','REVOKE_ROLE'),
            expected=IF(key2 IN (400003,400004),1,0)
        WHERE scope_id=0 AND actor_id=12344 AND family='SUBJECT_ROLE' AND key2 BETWEEN 400001 AND 401024;
        SELECT ROW_COUNT();
        INSERT INTO permission_subject_role
          (scope_id,subject_id,role_id,membership_id,tenant_version,create_time,create_by,update_time,update_by)
          SELECT 0,u.id,r.id,NULL,NULL,NOW(6),12344,NOW(6),12344 FROM user_account u CROSS JOIN permission_role r
          WHERE r.scope_id=0 AND r.code='system-admin' AND r.enabled=1
            AND (u.id=331021 OR u.id BETWEEN 330981 AND 330999);
        SELECT ROW_COUNT();
        COMMIT;""", FRESH)
    check(changed.split() == ['2048', '20'], '等时、本人及保护样本未就绪')
    protected = set(lab.query("""SELECT m.subject_id FROM permission_subject_role m JOIN permission_role r
        ON r.id=m.role_id AND r.scope_id=m.scope_id WHERE r.scope_id=0 AND r.code='system-admin'""", FRESH).split())
    check(protected == {'12344', '331021'} | {str(i) for i in range(330981, 331000)}, '保护目标基线异常')
    # 所有 R 均已结。按主库的登记时间、行序独立排序，先排他人、自身和受保护目标，再按可见序号定位。
    facts = lab.query("""SELECT LOWER(HEX(operation_id)),action,key1,key2,actor_id,created_at,row_seq
        FROM reference_grant_operation WHERE slot='R' AND scope_id=0""", FRESH).splitlines()
    ordered = sorted((line.split('\t') for line in facts), key=lambda r: (r[5], int(r[6])), reverse=True)
    owner = [row[:4] for row in ordered if row[4] == '12344']
    visible = [row for row in owner if row[2] not in protected]
    check(len(ordered) == 1024 and len(owner) == 1023 and len(visible) == 1002
          and [row[3] for row in visible[:4]] == ['400003', '400002', '400001', '401020']
          and [row[3] for row in visible[-2:]] == ['401024', '400004']
          and owner[1000] == visible[979], '时间、微秒并列、跨人或保护样本错位')
    return owner, visible, {row[3]: row[:4] for row in ordered}


def expected(row):
    op, action, subject, role = row
    return dict(operationId=op, action=action, target=dict(subjectId=subject, roleId=role, permissionId=None))


def original_recent(client, physical, visible):
    """旧入口先按本人及可选资源取物理页再核权。不改变旧空短页，也不允许第 51 页。"""
    def compare(path, rows):
        items = request(client, 'GET', path)
        check(len(items) == len(rows), '旧入口物理页数量不符')
        for receipt, row in zip(items, rows, strict=True):
            check_receipt(expected(row), receipt, 'CLOSED', 'NOT_EXECUTED', row[0])

    for page in (1, 2, 50, 51):
        rows = [row for row in physical[(page-1)*20:page*20] if row in visible] if page <= 50 else []
        compare(RECENT+'?pageNumber='+str(page), rows)
    compare(RECENT, visible[:18])
    target = search('recent', expected(visible[-1]))
    compare(target, [visible[-1]])
    compare(target+'&pageNumber=51', [])


def listing(client, rows, page, mode, *, view=True, filters=None, directory=True, rank=None):
    """任意快查锚按实际可见前缀定位，精确页始终核完整总数。复用明细、目录和回执白名单。"""
    headers = RETAINED.copy() if view else {}
    if directory:
        headers.update(PREFERENCE)
    echo = {}
    path = HISTORY
    if mode == 'exact':
        echo = dict(mode=mode, page=str(page))
    else:
        offset = (page-1)*20 if rank is None else rank
        if offset:
            headers[AFTER] = 'C'+rows[offset-1][0]
        if mode == 'fast':
            echo = dict(mode=mode, position='after' if offset else 'first')
        # 对无页号的协议直接核实际后继，并独立判断是否还存在第 21 个合法目标。
        rows, page = rows[offset:], 1
    if echo:
        echo.update(filters or {})
        path = SEARCH+urlencode(echo)
    if view:
        echo['view'] = 'retained'
        if path == HISTORY:
            echo['position'] = 'after' if AFTER in headers else 'first'
    body = request(client, 'GET', path, headers=headers)
    if page > 50:
        expected_page = dict(**echo, total=str(len(rows)), totalPages=str((len(rows)+19)//20),
                             items=[], hasNext=False, outOfRange=True)
        if directory:
            expected_page['currentUsers'] = []
        check(mode == 'exact' and body == expected_page, '越界页不得返回任何对象或可操作后页')
        return
    check(outcome(body, rows, page, mode, echo, directory) == 'ok', '保留期查询契约不符')
    for item, row in zip(body['items'], rows[(page-1)*20:page*20], strict=True):
        check_receipt(expected(row), item['receipt'], 'CLOSED', 'NOT_EXECUTED', row[0])


def invalid_views(client, anchor):
    """拒绝非本入口、重复、未知或冲突的视图值，错误响应不得携带业务数据。"""
    cases = [(HISTORY, {VIEW: 'unknown'}), (HISTORY, {VIEW: 'retained,pending'}),
             (HISTORY, {VIEW: 'retained', VIEW.lower(): 'retained'}), (RECENT, RETAINED),
             (HISTORY, {VIEW: 'recent'}), (SEARCH+'mode=exact&page=1', {VIEW: 'recent'}),
             (SEARCH+'mode=fast&position=after', RETAINED),
             (SEARCH+'mode=fast&position=first', {**RETAINED, AFTER: anchor}),
             (HISTORY, {**PENDING, AFTER: anchor}), (SEARCH+'mode=exact&page=1', PENDING),
             (SEARCH+'mode=fast&position=first', PENDING)]
    for path, headers in cases:
        request(client, 'GET', path, headers=headers, expect=400)
    return len(cases)


def dropped(client, row):
    """即使原号存在，排名超过 980、失权、目标受保护或跨人都必须拒绝。"""
    anchor = 'C'+row[0]
    for path in (HISTORY, SEARCH+'mode=fast&position=after'):
        for headers in ({}, RETAINED):
            conflict(client, 'CHANGED', 'GET', path, None, {**headers, AFTER: anchor})


def fail_inconsistent(lab, client):
    """首项和第 1,002 项分别损坏。精确统计不能漏查不能跳转到的末笔终态。"""
    lab.assert_lab()
    def change(before, after, n):
        changed = lab.query(f"""UPDATE reference_grant_operation SET actor_id={after}
            WHERE scope_id=0 AND slot='T' AND family='SUBJECT_ROLE' AND key1={330000+n}
            AND key2={400000+n} AND actor_id={before}; SELECT ROW_COUNT()""", FRESH)
        check(changed == '1', '合成终态变更未命中唯一目标')

    for n, paths in [(3, (HISTORY, SEARCH+'mode=exact&page=1', SEARCH+'mode=fast&position=first')),
                     (4, (SEARCH+'mode=exact&page=1', SEARCH+'mode=exact&page=51'))]:
        change(12344, 330999, n)
        try:
            for path in paths:
                check(request(client, 'GET', path, headers=RETAINED, expect=503) == 'PERMISSION_STORAGE_FAILURE',
                      '不一致终态应拒绝整页')
        finally:
            change(330999, 12344, n)


def window(lab, service, result):
    physical, visible, by_role = closed_sample(lab)
    result.update(registered=1024, owner=len(physical), visible=len(visible), physicalAt980=1001, checks=[])
    with host(lab, service, lab.s['first']) as client:
        ledger = counts(lab)
        original_recent(client, physical, visible)
        result['invalidViews'] = invalid_views(client, 'C'+visible[0][0])
        for view in (False, True):
            for mode in ('history', 'fast', 'exact'):
                for page in (1, 2, 49, 50):
                    listing(client, visible, page, mode, view=view)
                if mode != 'exact':
                    listing(client, visible, 1, mode, view=view, rank=979)
            listing(client, visible, 51, 'exact', view=view)
            listing(client, visible, 52, 'exact', view=view, directory=False)
        for rank in (981, 999, 1000, 1001, 1002):
            dropped(client, visible[rank-1])
        result['checks'].append('legacy-retained-and-ranks-979-980-981-999-1000-1001-1002')
        since = {'from': '2024-02-29'}
        for filters, rows in [
                ({'from': '2024-03-01', 'to': '2024-03-01'}, visible[:3]),
                ({'to': '2024-02-28'}, visible[-2:]), ({'action': 'ASSIGN_ROLE'}, [visible[0], visible[-1]]),
                ({'action': 'ASSIGN_ROLE', 'to': '2024-02-29'}, visible[-1:]),
                ({'from': '2024-02-29', 'to': '2024-02-29', 'action': 'REVOKE_ROLE'}, visible[3:-2])]:
            for mode in ('exact', 'fast'):
                listing(client, rows, 1, mode, filters=filters)
        for role in ('401021', '401022', '401023'):
            dropped(client, by_role[role])
        # 同一条在原条件下位列 981，筛掉前方一笔就合法，再换回原条件仍拒绝。
        for view in (False, True):
            listing(client, visible[1:-1], 50, 'fast', filters={'action': 'REVOKE_ROLE'}, view=view)
            conflict(client, 'CHANGED', 'GET', SEARCH+'mode=fast&position=after&action=ASSIGN_ROLE',
                     None, {**(RETAINED if view else {}), AFTER: 'C'+visible[980][0]})
        listing(client, visible[:-2], 50, 'exact', filters=since)
        listing(client, visible[:-2], 50, 'fast', filters=since)
        result['checks'].append('date-action-and-anchors')
        with without_system_permission(lab, READ):
            # 两笔授予不再可见，解除角色无需完整用户详情权。
            listing(client, visible[1:-1], 1, 'exact')
            listing(client, visible[1:-1], 50, 'history')
            listing(client, visible[1:-2], 50, 'exact', filters=since)
            listing(client, visible[1:-2], 50, 'fast', filters=since)
            listing(client, [], 1, 'exact', filters={'action': 'ASSIGN_ROLE'})
            dropped(client, visible[0])
            with without_system_permission(lab, DIRECTORY):
                data = request(client, 'GET', HISTORY, headers={**RETAINED, **PREFERENCE})
                check(data.pop('currentUsers') == [], '无权目录披露')
                outcome(data, visible[1:-1], 1, 'history', dict(view='retained', position='first'), False)
        dropped(client, visible[980])
        with without_system_permission(lab, 'user:role:manage'):
            for mode in ('exact', 'history'):
                listing(client, [], 1, mode)
        listing(client, visible, 1, 'exact', directory=False)
        fail_inconsistent(lab, client)
        listing(client, visible, 1, 'exact')
        check(counts(lab) == ledger, '只读查证改变办理或审计终态')
        result['checks'].append('lost-restored-and-rt-conflict')
        # 新登记使同一日期条件的结果从 1000 到 1001，原第 980 项降到 981，不能继续。
        edge = visible[979]
        role = client.role('window-slide', [])
        ledger = counts(lab)
        pending = register(client, preview(client, f'{ROLES}/{role}/status', False))['receipt']
        dropped(client, edge)
        conflict(client, 'CHANGED', 'GET', SEARCH+'mode=fast&position=after&'+urlencode(since),
                 None, {**RETAINED, AFTER: 'C'+edge[0]})
        first = request(client, 'GET', SEARCH+'mode=exact&page=1&'+urlencode(since), headers=RETAINED)
        check(first['total'] == '1001' and first['totalPages'] == '51'
              and first['items'][0]['receipt'] == pending, '新增登记的可见总数或待核顺序不符')
        last = request(client, 'GET', SEARCH+'mode=exact&page=50&'+urlencode(since), headers=RETAINED)
        check(last['total'] == '1001' and last['hasNext'] is True and last['outOfRange'] is False
              and [entry['receipt']['operationId'] for entry in last['items']] == [r[0] for r in visible[979:999]],
              '新增登记后第 50 页越界、漏行或隐藏后续事实')
        check(request(client, 'GET', SEARCH+'mode=exact&page=51&'+urlencode(since), headers=RETAINED)
              == dict(view='retained', mode='exact', page='51', total='1001', totalPages='51', **since,
                      items=[], hasNext=False, outOfRange=True), '第 51 页不能读取第 1001 笔')
        check(counts(lab) == (*ledger[:3], 1025, 1024), '新登记不应产生终态或业务写入')
        result.update(filteredTotals=[999, 1000, 1001], slide=True, ledger=counts(lab))


if __name__ == '__main__':
    suite({'window': window, 'recovery': recovery, 'pending-limit': pending_limit})
