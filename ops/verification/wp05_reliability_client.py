"""WP05 grant-v1 独立客户端。只连接本轮新装夹具，明确确认后才登记，不刷新、不重发业务。

报文构造和响应核对分离，供耗时测量在 CSRF 准备后只计一次请求。
脱敏规则要求凭据和原始回执仅留在内存，不能输出异常正文、操作号、登记键或请求内容。
"""
from datetime import datetime, timedelta
import http.client
import json
import re
import secrets
from urllib.request import HTTPCookieProcessor, Request

from t04_mysql import check
from t04_r02 import Browser


G = '/api/admin/grants/v1'
OPS = G + '/operations'
PREFIX = '/api/admin'
RESULTS = {'CHANGED', 'UNCHANGED', 'SAVED', 'NOT_EXECUTED', 'ROLLED_BACK', 'SEALED'}
# 与普通权限、用户状态路由严格区分，禁止按 /status 后缀猜测。
RESOURCES = (
    (r'/roles/([1-9][0-9]*)/permissions/([1-9][0-9]*)', ('roleId', 'permissionId'),
     'BIND_PERMISSION', 'UNBIND_PERMISSION'),
    (r'/users/([1-9][0-9]*)/roles/([1-9][0-9]*)', ('subjectId', 'roleId'), 'ASSIGN_ROLE', 'REVOKE_ROLE'),
    (r'/roles/([1-9][0-9]*)/status', ('roleId',), 'ENABLE_ROLE', 'DISABLE_ROLE'),
    (r'/permissions/([1-9][0-9]*)/status', ('permissionId',), 'ENABLE_PERMISSION', 'DISABLE_PERMISSION'),
)


def resource(path, enable):
    """从受控的完整资源路径独立计算目标和方向，避免照抄响应再判断成功。"""
    for pattern, fields, positive, negative in RESOURCES:
        match = re.fullmatch(PREFIX + pattern, path)
        if match and all(int(value) < 2**63 for value in match.groups()) and type(enable) is bool:
            target = dict(subjectId=None, roleId=None, permissionId=None)
            target.update(zip(fields, match.groups(), strict=True))
            return positive if enable else negative, target
    raise ValueError('授权资源或目标状态无效')


def review_path(path, enable=True):
    resource(path, enable)
    return G + path[len(PREFIX):] + ('/impact' if enable else '/withdrawal')


def check_review(path, review, enable=True, *, version="3.3"):
    action, target = resource(path, enable)
    check(isinstance(review, dict) and review.get('protocol') == 'grant-v1'
          and review.get('action') == action and review.get('target') == target
          and review.get('expected') is enable and review.get('ready') is True,
          '办理前序返回的协议、动作、目标或状态不符')
    if version == '3.3':
        check(review.get('fingerprintVersion') == 'grant-account-v4', '办理核对的指纹版本不符')
    else:
        check(version == '3.2' and 'fingerprintVersion' not in review, '非预期的历史核对版本')
    check(isinstance(review['predecessor'], str) and re.fullmatch('[0-9a-f]{144}', review['predecessor']),
          '未取得有效的前序')
    kind, fingerprint = review['kind'], review['fingerprint']
    if kind == 'NONE':
        check(fingerprint is None, '普通确认不能夹带范围摘要')
    else:
        check(kind in ('TEXT', 'CHECK', 'NOTICE') and isinstance(fingerprint, str)
              and re.fullmatch('[0-9a-f]{64}', fingerprint), '缺少有效的确认范围')
    if enable:
        preview = review['preview']
        check(preview['kind'] == kind and preview['fingerprint'] == fingerprint,
              '办理前序与实际预览不一致')
    else:
        check(kind == 'NONE' and review['preview'] is None
              and set(review) == {'protocol', 'action', 'target', 'expected', 'kind', 'fingerprint',
                                  'predecessor', 'preview', 'ready'} | ({'fingerprintVersion'} if version == '3.3' else set()),
              '独立收权不得披露额外信息')


def registration(review, key=None):
    """登记不带确认答案，不接受重用的执行凭据。"""
    fields = ('action', 'target', 'expected', 'kind', 'fingerprint', 'predecessor')
    return dict(registrationKey=secrets.token_hex(16) if key is None else key,
                **{field: review[field] for field in fields})


def check_receipt(review, receipt, state, result, operation_id=None):
    """查证和执行都要比较本号、精确资源及终态，不把当前关系等同于原结果。"""
    check(isinstance(receipt, dict) and receipt['protocol'] == 'grant-v1'
          and receipt['action'] == review['action'] and receipt['target'] == review['target']
          and set(receipt) == {'protocol', 'operationId', 'action', 'target', 'state', 'result',
                               'createdAt', 'expiresAt', 'claimedAt', 'closedAt'}, '授权回执不匹配')
    check(isinstance(receipt['operationId'], str) and re.fullmatch('[0-9a-f]{32}', receipt['operationId'])
          and int(receipt['operationId'], 16) > 0 and (operation_id is None or receipt['operationId'] == operation_id),
          '操作号无效或发生替换')
    check(receipt['state'] == state and receipt['result'] == result and state in ('PENDING', 'CLAIMED', 'CLOSED')
          and (result in RESULTS if state == 'CLOSED' else result is None), '本次授权状态或结果不正确')
    created = datetime.fromisoformat(receipt['createdAt'])
    expires = datetime.fromisoformat(receipt['expiresAt'])
    check(expires - created == timedelta(minutes=5), '受理期不正确')
    check((receipt['closedAt'] is not None) == (state == 'CLOSED'), '终态时间不符')
    if state == 'PENDING':
        check(receipt['claimedAt'] is None, '尚未发送却已受理')
    if state == 'CLAIMED' or result in ('CHANGED', 'UNCHANGED', 'SAVED', 'ROLLED_BACK', 'SEALED'):
        check(receipt['claimedAt'] is not None, '缺少受理时刻')
    last = created
    if receipt['claimedAt'] is not None:
        last = datetime.fromisoformat(receipt['claimedAt'])
        check(created <= last < expires, '受理时刻不在登记有效期内')
    if state == 'CLOSED':
        check(datetime.fromisoformat(receipt['closedAt']) >= last, '终态早于登记或受理')


def check_registration(review, body, envelope):
    """仅完整、首次且参数相同的登记回执可用于执行。"""
    check(body == registration(review, body['registrationKey']) and envelope['created'] is True
          and set(envelope) == {'registrationKey', 'created', 'proof', 'receipt'}
          and re.fullmatch('[0-9a-f]{32}', body['registrationKey']) and int(body['registrationKey'], 16) > 0
          and envelope['registrationKey'] == body['registrationKey']
          and isinstance(envelope['proof'], str) and re.fullmatch('[0-9a-f]{64}', envelope['proof']), '未取得首次执行资格')
    check_receipt(review, envelope['receipt'], 'PENDING', None)


def execution(path, review, envelope):
    """生成一次获准的业务请求。调用方按原会话发送一次，丢失回执只能转入只读查证。"""
    enable = review['expected']
    check_review(path, review, enable)
    check_registration(review, registration(review, envelope['registrationKey']), envelope)
    confirmation = None
    if review['kind'] != 'NONE':
        confirmation = dict(fingerprint=review['fingerprint'],
                            answer='我已了解该风险' if review['kind'] == 'TEXT' else review['kind'])
    if path.endswith('/status'):
        method, body = 'PUT', dict(enabled=enable)
        if confirmation:
            body['confirmation'] = confirmation
    else:
        method, body = ('PUT' if enable else 'DELETE'), confirmation
    return method, G + path[len(PREFIX):], body, {
        'X-Grant-Operation': envelope['receipt']['operationId'], 'X-Grant-Proof': envelope['proof']}


def lookup_request(receipt):
    return 'GET', OPS + '/result', None, {'X-Grant-Operation': receipt['operationId']}


def request(browser, method, path, body=None, headers=None, *, expect=200, timeout=90, discard=False, csrf=None):
    """独立回环连接只发一次；不跟随重定向。测试可在已提交后丢弃响应，不将响应用于恢复。"""
    check(path.startswith(PREFIX + '/'), '禁止非管理路径')
    if method != 'GET' and csrf is None:
        csrf = browser.call('GET', '/api/auth/csrf')['token']
    values = dict(headers or {})
    if browser.token:
        values['Authorization'] = 'Bearer ' + browser.token
    if method != 'GET':
        values.update({'Origin': browser.web.origin, 'X-XSRF-TOKEN': csrf})
    if body is not None:
        values['Content-Type'] = 'application/json'
    req = Request(f'http://127.0.0.1:{browser.web.port}' + path)
    jar, = [handler.cookiejar for handler in browser.opener.handlers if isinstance(handler, HTTPCookieProcessor)]
    jar.add_cookie_header(req)
    values.update(req.header_items())
    connection = http.client.HTTPConnection('127.0.0.1', browser.web.port, timeout=timeout)
    try:
        connection.request(method, path, headers=values, body=None if body is None else json.dumps(body).encode())
        response = connection.getresponse()
        if discard:
            return None
        raw = response.read()
        check(response.status in (expect if isinstance(expect, tuple) else (expect,)),
              f'{method} {path.split("?")[0]} 预期 {expect}，实际 {response.status}')
        check('no-store' in (response.getheader('Cache-Control') or ''), '授权响应必须禁止缓存')
        check((response.getheader('Content-Type') or '').split(';')[0] == 'application/json', '非 JSON 授权回执')
        payload = json.loads(raw)
        if response.status >= 400:
            check(payload.get('data') is None and payload.get('code') not in ('0', None), '错误回执含成功或业务信息')
            return payload['code']
        check(response.status == 200 and payload['code'] == '0' and payload['message'] == 'success',
              '授权成功回执不完整')
        return payload['data']
    finally:
        connection.close()


def preview(browser, path, enable=True):
    review = request(browser, 'GET', review_path(path, enable))
    check_review(path, review, enable)
    browser.web.secret_values.add(review['predecessor'])
    return review


def register(browser, review, key=None):
    body = registration(review, key)
    envelope = request(browser, 'POST', OPS, body)
    check_registration(review, body, envelope)
    browser.web.secret_values.update((body['registrationKey'], envelope['proof'], envelope['receipt']['operationId']))
    return envelope


def lookup(browser, receipt):
    return request(browser, *lookup_request(receipt))


class GrantBrowser(Browser):
    """仅供已明确选择 grant-v1 的原岗位验证入口。旧发行版仍使用独立的 Browser。

    原断言中的布尔值来自经本号查证的 CHANGED/UNCHANGED。目录启停保留旧测试的
    204 空值语义，新版 HTTP 始终要求 200 且 SAVED。外层错误或其他路径绝不映射。
    """
    def __init__(self, *args, **kwargs):
        self.reviews = {}
        self.wrong_first = {}
        super().__init__(*args, **kwargs)

    def call(self, method, path, data=None, expect=200):
        inspecting = method == 'GET' and path.endswith('/impact')
        base = path.removesuffix('/impact') if inspecting else path
        if not ((inspecting or method in ('PUT', 'DELETE'))
                and any(re.fullmatch(PREFIX + pattern, base) for pattern, *_ in RESOURCES)):
            return super().call(method, path, data, expect)
        status = base.endswith('/status')
        enable = True if inspecting else data['enabled'] if status else method == 'PUT'
        check(inspecting or method == ('PUT' if status or enable else 'DELETE'), '授权动词错误')
        if expect == 403:
            # 先拒绝核对，再直调新版执行。越权时不能靠凭据存在性区分不同拒绝原因。
            refused = request(self, 'GET', review_path(base, enable), expect=403)
            if not inspecting:
                headers = {'X-Grant-Operation': secrets.token_hex(16), 'X-Grant-Proof': secrets.token_hex(32)}
                check(request(self, method, G + base[len(PREFIX):], data, headers, expect=403) == refused,
                      '独立核对和越权直调拒绝原因不一致')
            return refused
        if inspecting:
            check(expect == 200 and data is None and base not in self.wrong_first, '预览参数或状态不符')
            self.reviews[base] = preview(self, base)
            return self.reviews[base]['preview']
        prior = self.reviews.pop(base, None)
        if expect == 409:
            # 仅兼容原成对样本故意让缺少 CHECK 的篡改包先到。原正确包保留同一登记，无补发。
            check(prior is not None and prior['kind'] == 'CHECK' and data is None
                  and not status and enable and base not in self.wrong_first, '非指定的错误确认反例')
            envelope = register(self, prior)
            _, url, _, headers = execution(base, prior, envelope)
            check(request(self, method, url, None, headers, expect=409) == 'REFERENCE_GRANT_MISMATCH'
                  and lookup(self, envelope['receipt']) == envelope['receipt'], '错答未保留原登记')
            self.wrong_first[base] = (prior, envelope)
            return None
        check(expect == (204 if status and base.startswith(PREFIX + '/permissions/') else 200), '原调用约定错误')
        if base in self.wrong_first:
            review, envelope = self.wrong_first.pop(base)
        else:
            review = prior if prior and enable else preview(self, base, enable)
            envelope = register(self, review)
        args = execution(base, review, envelope)
        check(args[0] == method and args[2] == data, '原确认内容、目标状态或方向与真实核对不一致')
        reply = request(self, *args)
        check(reply['result'] in (('SAVED',) if status else ('CHANGED', 'UNCHANGED')), '写回执类型不符')
        check_receipt(review, reply, 'CLOSED', reply['result'], envelope['receipt']['operationId'])
        check(lookup(self, reply) == reply, '执行回执与本号查证不一致')
        if status:
            return None if expect == 204 else reply
        return reply['result'] == 'CHANGED'
