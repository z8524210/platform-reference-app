"""同条件三笔终态。由真实浏览器发出列表及权限刷新，用主库摘要核业务查询、事务和控制命令。"""
from contextlib import contextmanager
import secrets

import f019_cost_sql as sql
from f019_org_cost import BASE
from f019_s4_lab import suite
from f019_s4_versions import a, bundles, m
import role02
from role02_cost import summarize
from t04_mysql import check
from wp05_reliability_client import OPS, request


def refreshed(lab, service, result):
    current = result['case'] == 'after'
    version = 's4' if current else 'role02'
    pages = bundles()
    page = pages[version]
    backend = service if current else BASE
    batch = 'f019-s4-refresh-' + version + '-' + secrets.token_hex(5)
    result.update(batch=batch, service=a.digest(backend / 'server.jar'), web=a.digest(page / 'web.sha256'), shapes={})
    keys = m.passwords(True)
    keys[m.LOGIN] = lab.s['first']
    data = {'管理员': dict(username=m.LOGIN, password=keys[m.LOGIN]), 'scene': 'settle', 'version': version,
            'inspect': False, 'count': 12}
    with m.preview_server(lab, backend/'server.jar', page/'dist', lab.work/batch, **role02.OPTIONS) as (web, owner):
        owner.call('POST', '/api/auth/logout', expect=204)
        _, target = a.sample(lab, web, keys, 10)
        client = m.GrantBrowser(web, m.LOGIN, keys[m.LOGIN])
        for n in range(2):
            role = client.role(f'settle-{n}', [])
            m.register(client, m.preview(client, f"{m.ROLES}/{role}/permissions/{target['permissionId']}"))
        active = [item['receipt'] for item in request(client, 'GET', OPS + '/history')['items']
                  if item['receipt']['state'] == 'PENDING']
        original = m.counts(lab)
        check(len(active) == 3 and original[3:] == (12, 9), '待执行样本错误')

        @contextmanager
        def settle():
            for row in active:
                a.stop(client, row)
            before = sql.snapshot(lab)
            yield
            cost = result['cost'] = sql.delta(before, sql.snapshot(lab), result['shapes'])
            kinds = summarize(cost, result['shapes'])
            check(kinds['history'] == 1 and kinds['summaries'] == 1 and kinds['auth'] == (2 if current else 4),
                  '终态刷新与浏览器不一致')

        a.browse(lab, web, role02.PROOF/batch, data, transition=settle)
        result['ledger'] = m.counts(lab)
        check(result['ledger'][:2] == original[:2] and result['ledger'][3:] == (12, 12), '停止与主库核对不符')
        client.call('POST', '/api/auth/logout', expect=204)
    check(pages == bundles() and a.digest(backend/'server.jar') == result['service'], '计量期间制品变化')


if __name__ == '__main__':
    suite({'before': refreshed, 'after': refreshed})
