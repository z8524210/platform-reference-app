"""仅在 S4 隔离测试库核对查询中变权。确认流水查询尚在等待后，切换操作者已提交资格。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

from f019_s4_facts import SEARCH, fixture, outcome, query
from f019_s4_failure import wait
from f019_s4_lab import suite
from role02_cost import PREFERENCE, host
from t04_mysql import check
from t04_r02 import FRESH
from wp05_auth import DIRECTORY, READ, without_system_permission
from wp05_grant_cost import connections
from wp05_reliability_client import request
from wp05_reliability_http import counts


def authorities(lab, service, result):
    """外部直改仅用于覆盖分支，不属于获支持的在线写入模型，不参与等待预算。"""
    lab.assert_lab()
    expected = fixture(lab, 'sparse', 41)
    ledger = counts(lab)
    result['observations'] = []
    waiting = "processlist_user='runtime' AND processlist_state LIKE 'Waiting for table%'"
    exact = SEARCH+'mode=exact&page=1'
    with host(lab, service, lab.s['first']) as client, ThreadPoolExecutor(3) as pool:
        def recovered():
            for mode in ('exact', 'fast'):
                check(query(client, expected, mode)[1] == 'ok', '恢复后的业务事实不符')
            check(ledger == counts(lab) and connections(lab)[1:] == (0, 0), '残留事务或办理写入')

        recovered()
        # 只有第三页的一笔授予需要完整读取权，查第一页时计数仍须复查第三页的方向。
        for case, status, code in [
                ('remove-later', 409, 'REFERENCE_GRANT_CHANGED'),
                ('restore-later', 409, 'REFERENCE_GRANT_CHANGED'),
                ('remove-projection', 200, 'ok'),
                ('remove-page', 403, 'PERMISSION_ACCESS_DENIED')]:
            with ExitStack() as before, ExitStack() as during:
                if case in ('restore-later', 'remove-projection'):
                    before.enter_context(without_system_permission(lab, READ))
                holding = pool.submit(lab.query, 'LOCK TABLES reference_grant_operation WRITE; '
                                                 'DO SLEEP(0.80); UNLOCK TABLES', FRESH)
                wait(lab, "processlist_user='root' AND processlist_state='User sleep'")
                candidate = pool.submit(request, client, 'GET', exact, headers=PREFERENCE, expect=status)
                wait(lab, waiting)
                if case == 'restore-later':
                    before.close()
                else:
                    permission = {'remove-later': READ, 'remove-page': 'user:role:manage',
                                  'remove-projection': DIRECTORY}[case]
                    during.enter_context(without_system_permission(lab, permission))
                check(not holding.done() and not candidate.done(), '过早释放或请求已返回')
                check(lab.query("SELECT COUNT(*) FROM performance_schema.threads WHERE "+waiting) == '1',
                      '资格改变后流水已读取，不能用于反证')
                holding.result()
                page = candidate.result()
                if status == 200:
                    check(page.pop('currentUsers') == [], '投影时仍泄露员工')
                    check(outcome(page, expected[:-1], 1, 'exact', dict(mode='exact', page='1'), False) == 'ok',
                          '丢失目录资格后合法记录不完整')
                else:
                    check(page == code, '失权未拒绝或错误原因不符')
                result['observations'].append(dict(case=case, status=status, code=code))
                print(case, status, code, flush=True)
            recovered()

        # 只改变本脚本在独占临时库中创建的合成资料，核对停用与明确缺失。
        check(lab.query("SELECT COUNT(*) FROM user_account WHERE id=330001 AND username='sample1'", FRESH)
              == '1', '测试资料不符')
        for state, statement in [
                ('renamed-disabled', "UPDATE user_account SET nickname='更名员工',status='DISABLED',"
                                     "eligibility_version=eligibility_version+1 WHERE id=330001"),
                ('missing', 'DELETE FROM user_account WHERE id=330001')]:
            check(lab.query(statement+'; SELECT ROW_COUNT()', FRESH) == '1', '独占样本变更未完成')
            page = request(client, 'GET', exact, headers=PREFERENCE)
            users = [] if state == 'missing' else [dict(userId='330001', username='sample1', nickname='更名员工')]
            check(page.pop('currentUsers') == users, '停用或缺失投影不符')
            check(outcome(page, expected, 1, 'exact', dict(mode='exact', page='1'), False) == 'ok', '合法回执不完整')
            result['observations'].append(dict(case=state, users=len(users)))
        check(ledger == counts(lab), '目录变化不得改变业务登记和审计')


if __name__ == '__main__':
    suite({'authority': authorities})
