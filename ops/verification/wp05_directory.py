"""WP05 第四阶段。仅在本轮带标签的独立 MySQL、正式应用及回环 HTTP 上验证目录。"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import secrets
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from t03_http import server
from t04_mysql import LOGIN, Lab, check, run, success
from t04_r02 import Browser, FRESH, USERS
from t05 import deploy, scope, selection
from wp05_auth import DIRECTORY, READ, RESET, UPDATE, context, without_system_permission


PATH = '/api/admin/user-directory'
ROW = {'id', 'username', 'nickname', 'status', 'actions', 'protectedAccount'}


def fixed_sample(lab, admin, db=FRESH):
    """首户在 provision 前指定起点 12344。仅测试容器内调整自增，不写账户表中的资料或状态。"""
    lab.assert_lab()
    check(db == FRESH and lab.query('SELECT id FROM user_account', db) == '12344', '需要独占首户新库')
    rows = {}
    names = {24: '12345', 25: 'doublehit', 26: 'boundary', 27: '13800000000', 43: 'night_043'}
    nicknames = {2: '林舟', 25: 'DoubleHit', 26: '断点', 27: '号码为用户名', 28: '公开昵称13800000001',
                 29: "字面!%_\\'引号", 30: '箱📦' * 32, 43: '林舟'}
    for index in range(2, 46):
        if index == 43:
            lab.query('ALTER TABLE user_account AUTO_INCREMENT=9007199254740993', db)
        username = names.get(index, f'staff{index:03d}')
        nickname = nicknames.get(index, ('拣货' if 3 <= index <= 23 else '员工') + f'{index:03d}')
        password = secrets.token_hex(24)
        admin.web.secret_values.add(password)
        profile = {'nickname': nickname, 'avatar': 'existing.png'}
        if index == 31:
            # 只出现在隐藏资料中的独立标记，脱敏日志检查使用相同值。
            for field in ('avatar', 'phone', 'email'):
                profile[field] = 'hidden' + secrets.token_hex(8)
                admin.web.secret_values.add(profile[field])
        account = admin.call('POST', USERS, {'username': username, 'password': password, 'profile': profile})
        uid = account['id']
        status = 'DISABLED' if index in (2, 23) else 'NORMAL'
        if status == 'DISABLED':
            admin.call('PUT', f'{USERS}/{uid}/status', {'status': status}, 204)
        rows[index] = {'id': uid, 'username': username, 'nickname': nickname, 'password': password, 'status': status}
    check(rows[2]['id'] == '12345' and rows[43]['id'] == '9007199254740993', '固定编号或长 ID 不符')
    actual = lab.query('SELECT id FROM user_account ORDER BY id', db).splitlines()
    check(actual == ['12344'] + [item['id'] for item in rows.values()], '账户总数或顺序不符')
    return rows


def get(client, params=(), *, path=PATH, expected=200, code='0', anonymous=False):
    """不透传含关键词的 URL、头或响应到断言。只向本次独占客户端的回环端口发 GET。"""
    headers = {} if anonymous else {'Authorization': 'Bearer ' + client.token}
    url = f'http://127.0.0.1:{client.web.port}{path}' + ('?' + urlencode(params) if params else '')
    try:
        response = client.opener.open(Request(url, headers=headers), timeout=20)
    except HTTPError as error:
        response = error
    except OSError:
        raise RuntimeError('目录连接失败') from None
    with response:
        status = response.status
        check(status == expected, f'期望 HTTP {expected}，实际 {status}')
        check('no-store' in response.headers.get('Cache-Control', ''), '响应必须禁止缓存')
        body = json.loads(response.read())
    check(body.get('traceId'), '缺少关联号')
    if code is not None:
        check(body.get('code') == code, '公开错误码不符 ' + str(code))
    if status != 200:
        check(body.get('data') is None and not set(body) - {'data', 'message', 'traceId', 'code'}, '错误响应泄漏资料')
        check(all(value not in json.dumps(body, ensure_ascii=False) for value in client.web.secret_values),
              '错误信息含原参数或凭据')
    return body


def directory(client, *, size=20, **params):
    result = get(client, params)['data']
    check(set(result) == {'request', 'totalItems', 'items'} and result['request'] == {
        'pageSize': params.get('pageSize', size), 'pageNumber': params.get('pageNumber', 1)
    }, '目录分页未保留有效请求')
    ids = []
    for row in result['items']:
        check(set(row) == ROW and isinstance(row['id'], str) and str(int(row['id'])) == row['id']
              and int(row['id']) > 0 and row['status'] in ('NORMAL', 'DISABLED'), '目录必须仅含六项摘要且 ID 为规范字符串')
        ids.append(int(row['id']))
    check(ids == sorted(set(ids)), '目录 ID 必须升序且同页不重复')
    return result


def deployment_probe(client, *, limited=False):
    """标准 L3 启用前用获准人员显式请求 20 条，联合核对 Web 及实际查询层。低上限仅作反例。"""
    params = {'pageNumber': 1, 'pageSize': 20}
    if limited:
        result = get(client, params, expected=400, code='CORE_INVALID_ARGUMENT')
        check(result['message'] == '每页条数不能超过10', '应明确识别受限配置')
        check(len(directory(client, size=10)['items']) == 10, '缺省未遵循生效的 10 条上限')
        check(len(directory(client, pageSize=10)['items']) == 10, '显式 10 条未生效')
        print('PASS A02/A04 有效上限10，缺省和显式10均成功，显式20拒绝。'
              '标准 L3 暂停启用，请将 Web 和持久层实际页长上限均调整至至少20。')
        return
    check(len(directory(client, **params)['items']) == 20, '标准样本显式请求20条必须成功')


def account_queries(lab):
    """只读取隔离库的规范化语句摘要和次数。按投影分类，不启用原始 SQL 或参数日志。"""
    rows = lab.query("""SELECT DIGEST_TEXT, COUNT_STAR FROM performance_schema.events_statements_summary_by_digest
         WHERE SCHEMA_NAME='t04matrix' AND DIGEST_TEXT LIKE 'SELECT %' AND DIGEST_TEXT LIKE '%user_account%'""")
    counts = Counter()
    for line in rows.splitlines():
        sql, count = line.split('\t')
        fields = sql.lower().replace('`', '').split(' from ', 1)[0].replace(' ', '')
        if fields.startswith('selectcount('):
            category = 'count'
        elif fields == 'selectid,username,nickname,status':
            category = 'directory'
        elif fields == 'selectid,status,eligibility_version':
            category = 'identity'
        else:
            category = 'other'
        counts[category] += int(count)
    return counts


def snapshot(lab, admin, rows):
    """A01～A04、A06，所有命中按主键逐项比对，另用实库固定人数和受限标记核对。"""
    deployment_probe(admin)
    before = account_queries(lab)
    first = directory(admin)
    difference = account_queries(lab) - before
    check(difference['identity'] > 0 and difference['directory'] == difference['count'] == 1
          and difference['other'] == 0, '身份、计数与四列目录投影查询次数不符 ' + str(dict(difference)))
    print('PASS A02/A06 固定首页独立查询次数', dict(difference))
    check(first['totalItems'] == 45 and len(first['items']) == 20 and first['items'][0]['id'] == '12344',
          '固定总数和首页不符')
    totals = lab.query("""SELECT COUNT(*),SUM(nickname LIKE '%拣货%'),
                          SUM(nickname LIKE '%拣货%' AND status='NORMAL') FROM user_account""", FRESH)
    check(totals == '45\t21\t20', '原库统计不符')

    def matches(expected, total=None, **params):
        page = directory(admin, **params)
        check(page['totalItems'] == (len(expected) if total is None else total)
              and [row['id'] for row in page['items']] == [rows[n]['id'] for n in expected],
              '目录匹配或计数不符，场景 ' + str(expected))
        for row, index in zip(page['items'], expected):
            check(all(row[key] == rows[index][key] for key in ('username', 'nickname', 'status')), '字段和目标不符')

    for keyword, expected in [('NIGHT_043', [43]), ('林', [2, 43]), ('林舟', [2, 43]), ('12345', [24]),
                              ('DOUBLEHIT', [25]), ('boundary断点', []), ('13800000000', [27]), ('13800000001', [28]),
                              ('箱📦', [30]), (' \t' + '箱📦' * 32 + '\u3000', [30]), ('_', [29, 43])]:
        matches(expected, keyword=keyword)
    for ch in "!%\\'":
        matches([29], keyword=ch)
    check(directory(admin, keyword='\t　 ') == first, '空白关键词不能改变首屏')
    for n in (2, 43):
        matches([n], keyword='林舟', status=rows[n]['status'])
        matches([n], userId=rows[n]['id'])
    matches([], keyword='拣货', userId=rows[43]['id'])
    matches([], userId='9223372036854775807')
    for page, expected in enumerate((range(3, 23), [23], []), 1):
        matches(expected, total=21, pageNumber=page, pageSize=20, keyword='拣货')
    matches(range(3, 23), status='NORMAL', keyword='拣货')
    matches([23], status='DISABLED', keyword='拣货')
    hidden = admin.call('GET', f"{USERS}/{rows[31]['id']}")['profile']
    for key in ('email', 'avatar', 'phone'):
        check(hidden[key] and hidden[key] in admin.web.secret_values, '隐藏字段夹具不符')
        matches([], keyword=hidden[key])
    print('PASS A01/A02/A03/A06 45户，姓名与状态、长ID和数字名，拣货分页20/1/0，总数21，'
          '特殊字符、64码点、跨字段、隐藏资料不匹配，六项投影')


def invalid(admin):
    marker = 'probe' + secrets.token_hex(8)
    admin.web.secret_values.add(marker)
    for field in ('pageNumber', 'pageSize', 'keyword', 'status', 'userId'):
        get(admin, [(field, marker), (field, marker)], expected=400, code='CORE_INVALID_ARGUMENT')
    for field in ('operatorId', 'tenantId', 'scope', 'sort', 'enabled', 'keyword[]', 'username'):
        get(admin, {field: marker}, expected=400, code='CORE_INVALID_ARGUMENT')
    for field, values in [('pageNumber', ('', '0', '-1', '2147483648', '4.5')),
                          ('pageSize', ('', '0', '101', '10e2')),
                          ('userId', ('', ' ', '+1', '-1', '01', '0', '1.5', '1e9', '２', '9223372036854775808')),
                          ('status', ('', 'normal', 'all', 'DISABLED ', '0'))]:
        for value in values:
            get(admin, {field: value}, expected=400, code='CORE_INVALID_ARGUMENT')
    for value in ('📦' * 65, marker + '\x00x', marker + '\x7fx'):
        get(admin, {'keyword': value}, expected=400, code='USER_INVALID_REQUEST')
    for path in (USERS, USERS + '/12344'):
        get(admin, {'keyword': marker}, path=path, expected=400, code='CORE_INVALID_ARGUMENT')
    get(admin, {'keyword': marker}, expected=401, code=None, anonymous=True)
    print('PASS A04/A05/A15 非法参数、超限、伪造与旧路径400，无身份401。错误不回显原文，有关联号且禁止缓存')


def row(client, uid):
    result = directory(client, userId=uid)
    check(result['totalItems'] == 1 and len(result['items']) == 1 and result['items'][0]['id'] == uid,
          '精确 ID 结果不符')
    return result['items'][0]


def dependencies(lab, admin, uid):
    """区分查询存储与权限依赖。在线认证所需三列仍可读，不依赖模拟失效的旧 JWT。"""
    lab.assert_lab()
    marker = 'private' + secrets.token_hex(8)
    admin.web.secret_values.add(marker)
    checks = []
    for table, code in [('permission_subject_role', 'PERMISSION_STORAGE_FAILURE'),
                        ('user_account', 'USER_STORAGE_FAILURE')]:
        name = f'{FRESH}.{table}'
        lab.query(f'REVOKE SELECT ON {name} FROM runtime')
        try:
            if table == 'user_account':
                lab.query(f'GRANT SELECT(id,status,eligibility_version) ON {name} TO runtime')
            result = get(admin, {'keyword': marker}, expected=503, code=code)
            checks.append(result['traceId'])
        finally:
            lab.query(f'GRANT SELECT ON {name} TO runtime')
            if table == 'user_account':
                lab.query(f'REVOKE SELECT(id,status,eligibility_version) ON {name} FROM runtime')
        row(admin, uid)
    get(admin, path=USERS + '/9223372036854775807', expected=404, code='USER_ACCOUNT_UNAVAILABLE')
    print('PASS A15 权限与目录读取分别实库撤权，均503且恢复后实际读取成功，既有缺失详情404')
    return checks


def roles(lab, web, admin, rows):
    """同一在线会话核对实际菜单、目标资格、完整资料出口及编辑双权。"""
    uid, target = rows[32]['id'], rows[43]['id']
    client = Browser(web, rows[32]['username'], rows[32]['password'])
    catalog = admin.catalog()
    codes = [DIRECTORY, READ, UPDATE, RESET]
    links = {code: f"{USERS}/{uid}/roles/" + admin.role(f'candidate-{index}', [catalog[code]['id']])
             for index, code in enumerate(codes)}
    current = set()

    def verify():
        context(client, current)
        check(client.call('GET', '/api/auth/me')['userId'] == uid, '本人入口异常')
        if current & {READ, DIRECTORY}:
            item = row(client, target)
            actions = ({UPDATE} if {READ, UPDATE} <= current else set()) | (current & {RESET})
            check(set(item['actions']) == actions and item['protectedAccount'] is None, '普通人员目录动作或保护标志错误')
            check(set(row(client, uid)['actions']) == actions - {RESET}, '本人动作资格不符')
            public = directory(client, keyword='13800000000')['items']
            check(len(public) == 1 and public[0]['username'] == '13800000000', '用户名必须原样展示')
        else:
            for params in ({}, {'userId': uid}, {'userId': target}, {'userId': '9223372036854775807'},
                           {'keyword': '拣货', 'pageNumber': 100}):
                get(client, params, expected=403, code='PERMISSION_ACCESS_DENIED')
        if READ not in current:
            for path in (USERS, USERS + '/' + uid, USERS + '/' + target, USERS + '/9223372036854775807'):
                get(client, path=path, expected=403, code='PERMISSION_ACCESS_DENIED')
        else:
            check(client.call('GET', USERS)['items'], '旧列表必须可读')
            check(client.call('GET', USERS + '/' + target)['profile']['avatar'] == 'existing.png', '详情资料丢失')
        expected = 200 if {READ, UPDATE} <= current else 403
        for index in (32, 43):
            person = rows[index]
            client.call('PUT', f"{USERS}/{person['id']}/profile", {'nickname': person['nickname']}, expected)

    verify()
    for code in (READ, DIRECTORY, READ, UPDATE, READ, UPDATE, READ, RESET):
        if code in current:
            check(admin.call('DELETE', links[code]) is True, '原角色撤销失败')
            current.remove(code)
        else:
            check(admin.grant(links[code], 'NONE' if code == DIRECTORY else 'CHECK'), '个人授权失败')
            current.add(code)
        verify()
    check(set(row(client, rows[2]['id'])['actions']) == {RESET} and not row(client, '12344')['actions'],
          '重置停用目标和系统账户的动作不符')
    check(row(admin, uid)['protectedAccount'] is True and row(admin, target)['protectedAccount'] is False,
          '管理员应能核对受保护与普通账户')
    check(admin.call('DELETE', links[DIRECTORY]), '收回目录权失败')
    current.remove(DIRECTORY)
    verify()
    check(admin.call('DELETE', links[RESET]), '收回重置权失败')
    admin.grant(links[UPDATE], 'CHECK')
    current.clear()
    current.add(UPDATE)
    verify()
    print('PASS A05/A06/A07/A18/A19 真实角色变更，读取四组合、仅修改、跨角色双权、目录加修改或重置，'
          '本人、停用及系统目标，旧资料和目录分别核对')


def governance(lab, admin, rows):
    """核对带长标识的仓库回显。仅在独占库短暂移除系统角色完整读取，确保目录不泄漏治理动作。"""
    uid = rows[43]['id']
    path = scope(uid)
    current = admin.call('GET', path)
    check(current['subjectId'] == uid and current['version'] == '0', '仓库范围回读缺目标或版本')
    proposed = {'read': selection('ALL'), 'write': selection('NONE'), 'version': current['version']}
    impact = admin.call('POST', path + '/impact', proposed)
    check(impact['subjectId'] == uid and impact['proposal'] == proposed and impact['requiresCheck'],
          '仓库预览与实际提案无法对应')
    manage = {'user:role:manage', 'warehouse:scope:manage'}
    check(manage <= set(row(admin, uid)['actions']), '原系统账户可办操作缺失')
    with without_system_permission(lab, READ):
        summary = row(admin, uid)
        check(summary['protectedAccount'] is None and not set(summary['actions']) & (manage | {UPDATE}),
              '只保留目录后不能显示保护标志、编辑及治理动作')
        admin.call('GET', USERS, expect=403)
        admin.call('GET', USERS + '/' + uid, expect=403)
        admin.call('GET', path, expect=403)
        admin.call('POST', path + '/impact', proposed, 403)
        admin.call('PUT', path, {**proposed, 'fingerprint': impact['fingerprint'], 'confirmed': True}, 403)
        check(admin.call('GET', USERS + '/' + uid + '/roles') == [], '不应撤销已授权独立查询的资格')
    check(admin.call('GET', path) == current and manage <= set(row(admin, uid)['actions']), '恢复后状态不符')
    print('PASS A13/A18 长ID仓库目标和提案版本回显、缺完整读取时目录200且无治理、旧列表详情及仓库三入口403')


def verify(lab, args):
    lab.start_lab('+08:00')
    lab.assert_lab()
    lab.s['first_id'] = 12344
    for key in ('second', 'changed', 'reset'):
        lab.s[key] = secrets.token_hex(24)
    lab.save()
    lab.provision(args.delivery)
    deploy(lab, args)

    traces = []

    def logs(text):
        check(all(trace in text for trace in traces), '缺少实际故障的关联记录')
        check('user-directory?' not in text and 'keyword=' not in text and 'Parameters:' not in text,
              '日志含查询串或 SQL 参数')
        print('PASS 服务日志未见测试凭据、敏感标记、目录查询串或 SQL 参数，故障关联号可检索')

    with server(lab, str(args.jar), FRESH, PLATFORM_AUTH_ACCESS_TTL='20m', verify_logs=logs) as web:
        admin = Browser(web, LOGIN, lab.s['first'])
        rows = fixed_sample(lab, admin)
        snapshot(lab, admin, rows)
        invalid(admin)
        traces.extend(dependencies(lab, admin, rows[43]['id']))
        roles(lab, web, admin, rows)
        governance(lab, admin, rows)
    for limit in ('PLATFORM_WEB_MAX_PAGE_SIZE', 'PLATFORM_MYBATIS_MAX_PAGE_SIZE'):
        with server(lab, str(args.jar), FRESH, **{limit: '10'}) as web:
            print('独立进程上限', limit)
            deployment_probe(Browser(web, LOGIN, lab.s['first']), limited=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'jar', 'tool'):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    args = parser.parse_args()
    os.umask(0o077)
    os.environ['TZ'] = 'Asia/Shanghai'
    with tempfile.TemporaryDirectory(prefix='wp05-directory-') as work:
        lab = Lab(work)
        try:
            verify(lab, args)
        finally:
            if lab.s.get('container'):
                lab.assert_lab()
                success(run(['docker', 'stop', lab.s['container']]), '回收本轮独占 MySQL')
                print('已回收本批 MySQL')


if __name__ == '__main__':
    main()
