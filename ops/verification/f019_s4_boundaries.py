"""F019 合成主库事实与查询协议的逐项核实。仅允许本机隔离验证。"""
from f019_s4_facts import SEARCH, calendar, fixture, outcome, query
from f019_s4_lab import suite
from role02_cost import FIELD, PREFERENCE, host
from t04_mysql import check
from t04_r02 import FRESH, ROLES
from wp05_auth import READ, DIRECTORY, person, without_system_permission
from wp05_grant_cost import connections
from wp05_reliability_client import OPS, lookup, preview, register, request
from wp05_reliability_http import counts


def dates(lab, service, result):
    with host(lab, service, lab.s['first']) as client:
        calendar(lab, client, result)


EXACT = 'mode=exact&page=1'
FAST = 'mode=fast&position=first'
AFTER = 'mode=fast&position=after'
CURSOR = 'X-Grant-After'


def reject_unknown(client, expected, result):
    """独立核对旧入口、新入口和代理改变参数或头时的响应，失败不能携带计数或列表。"""
    anchor = 'C'+expected[0][0]
    invalid = [
        '', 'mode=fast', 'mode=exact', 'mode=fast&page=1', 'mode=exact&position=first',
        AFTER, FAST+'&page=1', FAST+'&action=', EXACT+'&position=first', EXACT+'&page=1',
        EXACT+'&mode=exact', EXACT+'&unknown=1', EXACT+'&from=2023-02-29', EXACT+'&to=9999-13-01',
        EXACT+'&from=2024-02-01&to=2024-01-31', EXACT+'&from=0999-12-31', EXACT+'&to=',
        EXACT+'&action=user', EXACT+'&action=ENABLE_ROLE&action=DISABLE_ROLE',
        EXACT+'&action=ENABLE_PERMISSION_IN_ROLE', EXACT+'&from=2024-1-1',
    ]
    invalid += ['mode=exact&page='+value for value in ('', '0', '01', '2.0', '-1', '461168601842738792',
                                                      '1000000000000000000')]
    for fields in invalid:
        request(client, 'GET', SEARCH+fields, expect=400)
    changes = [(FAST, {CURSOR: anchor}), (EXACT, {CURSOR: anchor}),
               (AFTER, {CURSOR: anchor, CURSOR.lower(): anchor}),
               (EXACT, {FIELD: 'current', FIELD.lower(): 'current'}), (EXACT, {FIELD: 'current,current'}),
               (EXACT, {FIELD: 'unknown'}), (EXACT, {'X-Grant-Directory': 'current'})]
    for query_string, headers in changes:
        request(client, 'GET', SEARCH+query_string, headers=headers, expect=400)
    request(client, 'GET', OPS+'/history?'+EXACT, expect=400)
    request(client, 'GET', SEARCH+EXACT, body={'page': '2'}, expect=400)
    for query_string, mode, echo in [(FAST, 'fast', dict(mode='fast', position='first')),
                                      (EXACT, 'exact', dict(mode='exact', page='1'))]:
        data = request(client, 'GET', SEARCH+query_string)
        check(outcome(data, expected, 1, mode, echo, False) == 'ok', '无目录偏好回执')
    result.update(rejected=len(invalid)+len(changes)+2, headerless=2)


def protocol(lab, service, result):
    lab.assert_lab()
    expected = fixture(lab, 'sparse', 41)
    with host(lab, service, lab.s['first']) as client:
        _, stranger, _ = person(client.web, client, 'qa.notadmin')
        ledger = counts(lab)
        reject_unknown(client, expected, result)

        def exact(who, expected_rows, page=1):
            check(query(who, expected_rows, 'exact', page)[1] == 'ok', '可见性变化核对')

        exact(client, expected, 1)
        exact(client, expected, 3)
        exact(stranger, [], 1)
        request(stranger, 'GET', SEARCH+AFTER, headers={CURSOR: 'C'+expected[0][0]}, expect=409)
        # 仅第三页有一项授予，第一页仍完全相同。总量、总页数、原末页均随资格变化。
        with without_system_permission(lab, READ):
            exact(client, expected[:-1])
            exact(client, expected[:-1], 3)
            check(query(client, [], 'exact', 1, {'action': 'ASSIGN_ROLE'})[1] == 'ok', '失权动作不能统计')
            with without_system_permission(lab, DIRECTORY):
                page = request(client, 'GET', SEARCH+EXACT, headers=PREFERENCE)
                check(page['currentUsers'] == [], '无目录权时不得显示资料')
                del page['currentUsers']
                outcome(page, expected[:-1], 1, 'exact', dict(mode='exact', page='1'), False)
        with without_system_permission(lab, 'user:role:manage'):
            exact(client, [])
        exact(client, expected, 3)
        check(counts(lab) == ledger, '查证产生业务写')
        result['visibility'] = [41, 40, 0, 41]
        pending = []
        for index in range(21):
            role = client.role('pending-'+str(index), [])
            target = f'{ROLES}/{role}/status'
            review = preview(client, target, False)
            pending.append(register(client, review)['receipt'])
        pending.reverse()
        ledger = counts(lab)
        check(ledger[3:] == (62, 41), '登记样本不符')
        body = request(client, 'GET', SEARCH+EXACT, headers=PREFERENCE)
        check([i['receipt'] for i in body['items']] == pending[:20] and body['total'] == '62'
              and body['totalPages'] == '4' and body['currentUsers'] == [], '未决项跨页次序不符')
        header = {CURSOR: 'A'+pending[19]['operationId'], **PREFERENCE}
        next_page = request(client, 'GET', SEARCH+AFTER, headers=header)
        second = request(client, 'GET', SEARCH+'mode=exact&page=2', headers=PREFERENCE)
        check(next_page['items'] == second['items'] and second['items'][0]['receipt'] == pending[20],
              '未决与已结交界错位')
        check(query(client, [], 'exact', 1, {'action': 'ENABLE_PERMISSION'})[1] == 'ok', '查空响应')
        check(all(lookup(client, receipt) == receipt for receipt in pending), '查空不能影响未决状态')
        facts = lab.query("""SELECT LOWER(HEX(operation_id)) FROM reference_grant_operation
            WHERE actor_id=12344 AND active=1 AND slot='R' AND scope_id=0
            ORDER BY created_at DESC,row_seq DESC""", FRESH).splitlines()
        check(facts == [i['operationId'] for i in pending], '主库未决记录与回执不符')
        check(counts(lab) == ledger and connections(lab)[1:] == (0, 0), '查阅或找回产生业务写')
        result.update(pending=len(pending), ledger=ledger)


if __name__ == '__main__':
    suite({'dates': dates, 'protocol': protocol})
