"""本人授权办理专项。本机隔离练习，只接受完整封存的服务、页面、工具和原始建库交付物。"""
import argparse
import os
import sys
import tempfile
import traceback

import role02 as role
from t04_mysql import APP, check, run, success
from t04_r02 import FRESH
from wp05_reliability_client import OPS, preview, register, request
from wp05_reliability_http import complete, require_bound

m = role.m


def prepare():
    """进入练习前同时核实封存目录与三组来源，绝不回落到开发中的构建输出。"""
    check(not sys.flags.optimize and sys.dont_write_bytecode and APP == APP.resolve(), '请使用封存入口')
    check(not any(key.startswith(('SPRING_', 'PLATFORM_', 'REFERENCE_', 'VITE_', 'WP05_IT_'))
                  or key in ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'DOCKER_HOST',
                             'NODE_OPTIONS', 'L3_API_PROXY_TARGET') for key in os.environ), '请先移除运行覆盖')
    check(not any((APP / 'web').glob('.env*')), '禁止额外页面配置')
    os.environ.update(CI='true', TZ='Asia/Shanghai')
    role.a.entry.configure()
    m.BACKEND = APP / '.local/practice/service'
    m.WEB = APP / '.local/practice/page'
    m.EVIDENCE = APP / 'docs/evidence/f019-s4'
    m.ACCOUNTS = {'管理员': m.LOGIN}
    m.verify(APP.parent, APP.parent / 'snapshot.sha256')
    m.preflight()


def registrations(lab):
    """隔离样本中各项均对操作者可见。独立按主库待核优先、登记时间和流水确定顺序。"""
    lab.assert_lab()
    rows = lab.query("""SELECT LOWER(HEX(operation_id)),action,key1,key2 FROM reference_grant_operation
        WHERE scope_id=0 AND actor_id=12344 AND slot='R'
        ORDER BY active DESC,created_at DESC,row_seq DESC""", FRESH).splitlines()
    return [line.split('\t') for line in rows]


def permission_sample(lab, client):
    """将千笔等时合成记录置于两组真实办理之间。仅移动合成登记及其终态，原待核时间不动。"""
    lab.assert_lab()
    initial, closed = m.counts(lab)[3:]
    check(initial in (1000, 1023) and closed == 1000 and lab.s['first_id'] == 12344, '边界样本不符')
    role_id = client.call('POST', m.ROLES, dict(name='历史查询示例岗', code='archive-permission'))['id']
    permission = client.catalog()['product:read']['id']
    path = f'{m.ROLES}/{role_id}/permissions/{permission}'
    completed = []
    for index in range(30):
        if index == 20:
            lab.assert_lab()
            shifted = lab.query("""SET @at=NOW(6);
                UPDATE reference_grant_operation SET created_at=@at,closed_at=IF(slot='R',@at,NULL)
                WHERE scope_id=0 AND actor_id=12344 AND family='SUBJECT_ROLE' AND key1=330001 AND key2=400001
                  AND action='REVOKE_ROLE' AND ((slot='R' AND closed_at IS NOT NULL)
                    OR (slot='T' AND result='NOT_EXECUTED' AND reason='REJECT'));
                SELECT ROW_COUNT()""", FRESH)
            check(shifted == '2000', '等时样本未按登记和终态成对移动')
        complete(client, path, 'NONE')
        completed.append(complete(client, path, 'NONE', False)['operationId'])
    require_bound(lab, role_id, permission, False)
    facts = registrations(lab)
    selected = [row for row in facts if row[1] == 'UNBIND_PERMISSION']
    check(m.counts(lab)[3:] == (initial+60, 1060) and len(facts) == initial+60
          and [row[0] for row in selected] == completed[::-1]
          and [r for r in facts[1000:] if r[1] == 'UNBIND_PERMISSION'] == selected[10:],
          '解除权限应有 30 笔，其中 20 笔在未筛选前 50 页之外')
    return facts


def practice(lab, secret, pending, window):
    """日常组使用真实办理。边界组增加同一微秒的合成记录，仅供本机隔离演练。"""
    role.fresh(lab, secret)
    if window:
        from f019_s4_facts import fixture
        fixture(lab, 'same', 1000)
    with m.preview_server(lab, m.BACKEND / 'server.jar', m.WEB / 'dist',
                          lab.work / 'practice', **role.OPTIONS) as (web, owner):
        owner.call('POST', '/api/auth/logout', expect=204)
        admin = m.GrantBrowser(web, m.LOGIN, secret)
        if window:
            from f019_s4_window_recovery import move_boundary, pending_items, primary
            older, unknown, _ = pending_items(lab, admin)
            move_boundary(lab, admin, older, unknown)
            facts = permission_sample(lab, admin)
            primary(lab, older)
            check(len(older) == 23 and [row[0] for row in facts[:23]] ==
                  [item['receipt']['operationId'] for item in older], '待核未排在最前')
            total, closed = 1083, 1060
        else:
            role.seed(lab, admin, 82)
            if pending:
                test_role = admin.role('pending-example', [])
                permission = admin.catalog()['product:read']['id']
                register(admin, preview(admin, f'{m.ROLES}/{test_role}/permissions/{permission}'))
            total, closed = 82 + int(pending), 82
        check(m.counts(lab)[3:] == (total, closed), '办理样本不符')
        pages = (total+19)//20
        page = min(50, pages)
        headers = {'X-Grant-View': 'retained'}
        last = request(admin, 'GET', OPS + '/search?mode=exact&page='+str(page), headers=headers)
        check(last['view'] == 'retained' and last['page'] == str(page) and last['total'] == str(total)
              and last['totalPages'] == str(pages) and len(last['items']) == min(20, total-20*(page-1))
              and last['hasNext'] == (page < pages) and not last['outOfRange'],
              '同批服务统计与主库不符')
        if window:
            second = request(admin, 'GET', OPS + '/search?mode=exact&page=2&action=UNBIND_PERMISSION', headers=headers)
            check(second['view'] == 'retained' and second['action'] == 'UNBIND_PERMISSION'
                  and second['total'] == '30' and second['totalPages'] == '2' and second['page'] == '2'
                  and not second['hasNext'] and not second['outOfRange']
                  and [x['receipt']['operationId'] for x in second['items']] ==
                  [r[0] for r in facts if r[1] == 'UNBIND_PERMISSION'][20:], '较早的解除权限未完整入页')
        admin.call('POST', '/api/auth/logout', expect=204)
        with m.build_opener(m.ProxyHandler({})).open(web.origin + '/', timeout=10) as response:
            check(response.status == 200 and response.read() == (m.WEB / 'dist/index.html').read_bytes(),
                  '同批页面核对失败')
        print('F019-S4', web.origin + '/login', '管理员', m.LOGIN, flush=True)
        print(total, '条合成办理。进入「角色管理」打开「我的授权办理」。')
        if window:
            print('共 1,083 条、55 页，可查前 50 页。筛选「解除权限」有 30 条，其中 20 条原先在前 50 页以外，试查第 2 页。')
            print('23 条较早待核优先显示。点「全部待核」可翻页核对，已受理和过期未执行的申请都请先查证，勿重提。')
        else:
            print('试筛选「解除权限」，点击页码或输入有效页号按回车。')
        if pending:
            print('另含 1 条已登记未执行示例。可复查并停止。无需重新提交。')
        input('请先关闭练习页面，再在此回车退出。本次数据库不保留。')
        print('主库登记、终态', *m.counts(lab)[3:], flush=True)
    check(m.connections(lab) == (0, 0, 0), '服务连接或事务未清空')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sample = parser.add_mutually_exclusive_group()
    sample.add_argument('--window', action='store_true', help='保留期统计、前 50 页限制、早期记录筛选及待核恢复')
    sample.add_argument('--pending', action='store_true', help='额外登记一笔待执行的添加权限')
    args = parser.parse_args()
    os.umask(0o077)
    prepare()
    secret = m.passwords(False)[m.LOGIN]
    with tempfile.TemporaryDirectory(prefix='f019-practice-') as temp:
        lab = m.Lab(temp)
        try:
            practice(lab, secret, args.pending, args.window)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                container = lab.s['container']
                success(run(['docker', 'stop', container]), '停止本次独占实例')
                check(run(['docker', 'inspect', container]).returncode != 0, '回收未完成')
                print('PASS 已回收本批独占数据库', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('FAIL', type(exc).__name__, [(frame.name, frame.lineno)
              for frame in traceback.extract_tb(exc.__traceback__)], file=sys.stderr)
        sys.exit(1)
