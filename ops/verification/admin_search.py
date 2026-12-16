"""仅由 t05.py search 在独占的新装实例调用。所有样本经管理 API 建立。"""
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from t04_mysql import APP, check, run, success
from t04_r02 import FRESH, PAGE, ROLES, USERS

TARGET = 'night_sort_043'


def prepare(admin, units):
    def create(code, name, parent=None):
        return admin.call('POST', units, {'code': code, 'name': name, 'parentId': parent,
                                          'sortOrder': 1, 'description': None})

    root = create('HQ', '总部')['id']
    branch = create('NORTH', '华北', root)['id']
    create('SHIP-A', '配送部', branch)
    target = create('SHIP-B', '配送部', branch)
    disabled = create('SHIP-X', '配送部', root)
    admin.call('PUT', units + '/' + disabled['id'] + '/status',
               {'enabled': False, 'version': disabled['version']})

    check([item['code'] for item in admin.call('GET', ROLES + PAGE)['items']] == ['system-admin'],
          '检索需要仅含系统管理员角色的新装库')
    for index in range(2, 46):
        if index <= 22:
            code, name = f'picker-{index:02d}', '拣货员'
        elif index == 43:
            code, name = TARGET, 'Night 夜班分拣员'
        elif index == 44:
            code, name = 'nightxsortx043', '下划线反例'
        elif index == 45:
            code, name = 'edge-symbol', "标记!%_\\'异常"
        else:
            code, name = f'role-{index}', f'组别{index}'
        role = admin.call('POST', ROLES, {'code': code, 'name': name, 'description': '仅说明可见'})
        if index == 3:
            admin.call('PUT', ROLES + '/' + role['id'] + '/status', {'enabled': False})
    return target['id']


def check_roles(lab, admin):
    def search(keyword, number=1, size=20):
        params = {'pageNumber': number, 'pageSize': size, 'keyword': keyword}
        return admin.call('GET', ROLES + '?' + urlencode(params))

    all_roles = admin.call('GET', ROLES + PAGE)
    rows = all_roles['items']
    check(all_roles['totalItems'] == len(rows) == 45 and rows[42]['code'] == TARGET
          and [int(row['id']) for row in rows] == sorted({int(row['id']) for row in rows}),
          '第 43 条夹具及稳定排序')
    for number, expected in enumerate([rows[1:21], rows[21:22], []], 1):
        result = search('  拣货  ', number)
        check(result['totalItems'] == 21 and result['items'] == expected, '拣货分页或总数错误')
    check(not rows[2]['enabled'], '停用样本未生效')
    print('PASS A06/A07 全局 45 条按 ID 升序，第 43 条编码准确，拣货同名含停用分页 20/1/0，总数均 21')

    for term, expected in [('', rows), (' \u3000 ', rows), ('NIGHT_SORT_043', rows[42:43]),
                           ('night', rows[42:44]), ('夜班', rows[42:43]), ('仅说明可见', []),
                           ('_', [rows[42], rows[44]]), ('!%_', rows[44:]), ('😀' * 120, [])]:
        result = search(term, size=50)
        check(result['items'] == expected and result['totalItems'] == len(expected), '字面匹配／总数不符')
    for symbol in "!%\\'":
        result = search(symbol)
        check(result['items'] == rows[44:] and result['totalItems'] == 1, '特殊字符误扩展')
    print('PASS A07 空值、空白、中文、编码折叠、名称编码去重、排除说明、五类字面符号均符合预期')

    for suffix in ('keyword=night&keyword=night', 'keyword=night&pageSize=9999',
                   'keyword=night&pageNumber=0', 'keyword=night&scopeId=1', 'keyword=night&enabled=true',
                   urlencode({'keyword': '😀' * 121})):
        admin.call('GET', ROLES + '?' + suffix, expect=400)
    for path in (USERS, ROLES + '/' + rows[42]['id'], ROLES + '/' + rows[42]['id'] + '/permissions'):
        admin.call('GET', path + '?keyword=night', expect=400)
    admin.call('POST', ROLES + '?keyword=night', {'code': 'unexpected', 'name': '越界参数'}, 400)
    check(admin.call('GET', ROLES + PAGE) == all_roles, '无效请求不得产生任何角色变更')
    print('PASS A08 120/121 个补充平面码点、重复参数、非法页码、超限、越界参数、非列表读写')

    # 只撤销本轮独占实例的运行账户权限，检查真实依赖故障不会降级为查无结果。
    lab.assert_lab()
    lab.query(f'REVOKE SELECT ON {FRESH}.permission_role FROM runtime')
    try:
        # Browser.call 的错误分支只返回公开提示。这里还要核对实际状态、错误码和响应头关联。
        request = Request(f'http://127.0.0.1:{admin.web.port}{ROLES}?keyword={TARGET}',
                          headers={'Authorization': 'Bearer ' + admin.token})
        try:
            with admin.opener.open(request, timeout=30):
                raise RuntimeError('暂撤存储权限时不应仍能检索')
        except HTTPError as failure:
            with failure:
                response = json.load(failure)
                trace = failure.headers.get('X-Request-Id', '')
                code = response.get('code')
                check(failure.status == 503 and response.get('data') is None
                      and code in ('PERMISSION_STORAGE_FAILURE', 'PERMISSION_AUTHORITY_FAILURE'),
                      '检索故障状态、错误码或数据不符')
                check(re.fullmatch('[a-f0-9]{32}', trace) and trace == response.get('traceId'),
                      '503 响应头和响应体追踪编号不符')
    finally:
        lab.query(f'GRANT SELECT ON {FRESH}.permission_role TO runtime')
    check(search(TARGET)['items'] == rows[42:43], '恢复存储权限后应能正常检索')
    print('PASS A12 实例暂撤 permission_role 读取权限，检索 503 无数据，恢复后原结果可读', code, trace)


def browser(lab, args, web, admin, client, units):
    result = run(['node', 'tests/search-browser.mjs'], cwd=APP / 'web', timeout=420,
                 env={**os.environ, 'T05_ORIGIN': web.origin, 'T05_WORK': str(lab.work),
                      'T05_EVIDENCE': str(args.evidence)})
    # Playwright 请求日志可能包含会话信息，只允许输出测试自定义的记录。
    for line in result.stdout.splitlines():
        if line.startswith(('PASS ', '检索失败阶段 ')):
            print(line)
    success(result, '管理检索浏览器办理')
    lab.assert_lab()
    client.call('GET', units, expect=403)
    client.call('GET', ROLES + '?keyword=' + TARGET, expect=403)
    check([node['name'] for node in admin.call('GET', units) if node['code'] == 'SHIP-B'] == ['转运部'],
          '组织更名回读不符')
    check(admin.call('GET', ROLES + '?' + urlencode({'keyword': '拣货'}))['totalItems'] == 20,
          '末页角色更名后结果应为 20 条')
    check(lab.query("""SELECT COUNT(*) FROM permission_role WHERE scope_id=0
                       AND code IN ('search-created', 'search-receipt')""", FRESH) == '2',
          '正常创建和刷新失败的两条角色均应仅落库一次')
    check(lab.query("""SELECT p.code FROM permission_role_permission rp
                       JOIN permission_role r ON r.id=rp.role_id
                       JOIN permission_definition p ON p.id=rp.permission_id
                       WHERE r.scope_id=0 AND r.code='search-created'""", FRESH) == 'warehouse:read'
          and lab.query("""SELECT COUNT(*) FROM permission_audit a JOIN permission_role r ON r.id=a.role_id
                           WHERE r.scope_id=0 AND r.code='search-created' AND a.action='BIND_PERMISSION'""", FRESH) == '1',
          '续办应仅有一项真实绑定和一条对应审计')
    check(lab.query("""SELECT p.code FROM permission_role r JOIN permission_role_permission rp ON r.id=rp.role_id
                       JOIN permission_definition p ON p.id=rp.permission_id
                       WHERE r.scope_id=0 AND r.code='search-creator' AND r.enabled=1 ORDER BY p.code""",
                    FRESH).splitlines() == ['warehouse:create', 'warehouse:read'],
          '取消敏感预览后角色和原配置应保持不变')
    print('PASS A03/A11/A12 独立 HTTP 核对更名和员工撤权，MySQL 核对两次创建结果、绑定审计与取消后原配置')
