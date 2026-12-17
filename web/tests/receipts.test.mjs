import { test } from "node:test";
import assert from "node:assert/strict";
import { readReceipt } from "../src/api/receipts.ts";
import { requestReference, responseError } from "../src/api/feedback.ts";
import { catalogCode, catalogText, checkNewPassword, checkProfile, checkRole, checkUsername, strip } from "../src/api/input.ts";

const envelope = data => ({ code: "0", message: "success", data, traceId: "request-1" });
const unknown = error => error.stage === "unknown" && error.message.includes("尚未确认");
const account = { id: "2", username: "staff", status: "NORMAL", profile: { nickname: "员工", avatar: null, phone: null, email: null },
  protectedAccount: false, actions: [] };
const role = { id: "3", code: "reader", name: "查询员", description: null, enabled: true, protectedRole: false };
const saved = { id: "4", version: 1 };

test("A04、A07–08、A16–17 只有约定的空 204 可以结束办理", () => {
  for (const [method, path] of [
    ["put", "/account/password"], ["put", "/admin/users/2/status"], ["post", "/admin/users/2/reset-password"],
    ["put", "/admin/permissions/4/status"], ["put", "/admin/permissions/4/policy"]
  ]) {
    assert.equal(readReceipt(method, path, {}, 204, ""), null);
    assert.throws(() => readReceipt(method, path, {}, 200, envelope(true)), unknown);
    assert.throws(() => readReceipt(method, path, {}, 204, envelope(null)), unknown);
  }
});

test("A05–06、A09–11、A18–27 核对具体 DTO、目标标识、状态及正版本，异常成功回执保留未知", () => {
  for (const [method, path, data] of [
    ["post", "/admin/users", account], ["put", "/admin/users/2/profile", { ...account, protectedAccount: null }],
    ["post", "/admin/roles", role], ["put", "/admin/roles/3", role], ["put", "/admin/roles/3/status", role],
    ["put", "/admin/organizations/4/move", saved],
    ...["organizations", "products", "warehouses"].flatMap(resource => [
      ["post", "/admin/" + resource, saved], ["put", "/admin/" + resource + "/4", saved],
      ["put", "/admin/" + resource + "/4/status", saved]
    ])
  ]) {
    const read = (status, value) => readReceipt(method, path, { enabled: true }, status, value);
    assert.deepEqual(read(200, envelope(data)), data);
    for (const invalid of [null, false, { id: data.id }, { ...data, id: "0" }, { ...data, id: "9223372036854775808" }]) {
      assert.throws(() => read(200, envelope(invalid)), unknown);
    }
    if (method === "put") assert.throws(() => read(200, envelope({ ...data, id: "88" })), unknown);
    assert.throws(() => read(204), unknown);
    assert.throws(() => read(202, envelope(data)), unknown);
    assert.throws(() => read(200, { code: "0", data }), unknown);
  }
  assert.throws(() => readReceipt("put", "/admin/roles/3/status", { enabled: false }, 200, envelope(role)), unknown);
  assert.throws(() => readReceipt("post", "/admin/products", {}, 200, envelope({ id: "4", version: 0 })), unknown);
});

test("A12–15、A28 保留 true/false，各页面按新增、解除和范围变更解释，不接受伪 boolean", () => {
  for (const [method, path] of [
    ["put", "/admin/users/2/roles/3"], ["delete", "/admin/users/2/roles/3"],
    ["put", "/admin/roles/3/permissions/4"], ["delete", "/admin/roles/3/permissions/4"],
    ["put", "/admin/users/2/warehouse-scope"]
  ]) {
    for (const changed of [true, false]) assert.equal(readReceipt(method, path, {}, 200, envelope(changed)), changed);
    for (const value of ["true", 1, null, {}, undefined]) {
      assert.throws(() => readReceipt(method, path, {}, 200, envelope(value)), unknown);
    }
    assert.throws(() => readReceipt(method, path, {}, 204), unknown);
  }
  const preview = { changed: false, requiresCheck: false, sensitive: [], fingerprint: "a".repeat(64),
    creationBefore: null, creationAfter: null };
  assert.deepEqual(readReceipt("post", "/admin/users/2/warehouse-scope/impact", {}, 200, envelope(preview)), preview);
  assert.throws(() => readReceipt("post", "/admin/users/2/warehouse-scope/impact", {}, 200, envelope(true)));
});

test("A25/A28 代理 4xx 与明确拒绝分离，技术错误只带安全支持信息", () => {
  for (const path of ["/admin/warehouses", "/admin/users/2/warehouse-scope"]) {
    for (const status of [400, 403, 404, 409, 429, 500, 503]) {
      for (const body of ["<html>PRIVATE</html>", { data: null, message: "PRIVATE", code: "UNKNOWN", traceId: "request-2" },
        { code: "CORE_FORBIDDEN", data: {}, message: "PRIVATE" }, { code: "USER_INVALID_PROFILE", data: null, message: "PRIVATE" }]) {
        const error = responseError(path, status, body, "request-1", path.endsWith("scope") ? "put" : "post");
        assert.ok(unknown(error));
        assert.doesNotMatch(error.message, /PRIVATE|html|UNKNOWN/);
        assert.match(error.message, /request-1/);
      }
    }
    const error = responseError(path, 403, { code: "PERMISSION_ACCESS_DENIED", data: null, message: "权限操作未获授权" }, null, path.endsWith("scope") ? "put" : "post");
    assert.equal(error.stage, "rejected");
    const failure = responseError(path, 503, { code: "REFERENCE_STORAGE_FAILURE", message: "PRIVATE", data: null }, "hdr", path.endsWith("scope") ? "put" : "post");
    assert.equal(failure.stage, "unknown");
    assert.match(failure.message, /hdr.*REFERENCE_STORAGE_FAILURE/);
    assert.doesNotMatch(failure.message, /PRIVATE/);
  }
  assert.equal(requestReference({ traceId: "body-1" }, "head-2"), "编号不一致，响应头 head-2，响应体 body-1");
  assert.equal(requestReference({ traceId: "a".repeat(129) }, "bad\nid"), "");
  assert.equal(requestReference({ traceId: "body" }, undefined), "body");
});

test("409 公开冲突必须对应写动作与资源，不能跨页面确认拒绝", () => {
  const conflict = (method, path, message, code = "REFERENCE_POLICY_CONFLICT") =>
    responseError(path, 409, { code, message, data: null }, "row-1", method);
  for (const [method, path, text] of [
    ["post", "/admin/products", "商品编码已使用，请检查已有商品或更换编码。"],
    ["put", "/admin/products/2/status", "商品已变化或不存在，请刷新后重试。"],
    ["post", "/admin/warehouses", "仓库编码已使用，请检查已有仓库或更换编码。"],
    ["put", "/admin/warehouses/2", "仓库资料已变化，请刷新后重新操作。"],
    ["put", "/admin/users/2/warehouse-scope", "仓库范围已被修改，请刷新后重新核对。"],
    ["put", "/admin/users/2/roles/1", "账户已停用，无法授予角色。"],
    ["put", "/admin/permissions/1/policy", "策略已变化，请刷新后重新核对。"]
  ]) {
    assert.equal(conflict(method, path, text).stage, "rejected");
    assert.ok(unknown(conflict("delete", path, text)));
    assert.ok(unknown(conflict(method, "/admin/organizations/1", text)));
  }
  const duplicate = "商品编码已使用，请检查已有商品或更换编码。";
  assert.ok(unknown(conflict("put", "/admin/warehouses/2", duplicate)));
  assert.ok(unknown(conflict("put", "/admin/products/2", duplicate)));
  const role = "创建角色时发生数据冲突，请核对当前范围内的角色编码";
  assert.equal(conflict("post", "/admin/roles", role, "PERMISSION_CONFLICT").message, role);
  assert.ok(unknown(conflict("put", "/admin/users/1/roles/2", role, "PERMISSION_CONFLICT")));
});

test("框架格式校验和分页只接受公开规则，排除原值和超界数字", () => {
  const error = (message, method) => responseError("/admin/products?pageNumber=1", 400,
    { code: "CORE_INVALID_ARGUMENT", message, data: null }, null, method);
  for (const text of ["请检查请求内容是否完整、格式是否正确", "请补充必填请求参数", "请求参数类型不正确，请检查输入格式",
    "请核对请求参数", "请核对提交内容", "字段类型或格式不正确", "请补充必填内容", "请检查输入长度或项目数量",
    "请检查输入数值范围", "请检查字段格式"]) assert.equal(error(text, "post").message, text);
  for (const text of ["页码只能指定一次", "每页条数必须是正整数且不能超过2147483647", "每页条数不能超过100"]) {
    assert.equal(error(text).message, text);
    assert.ok(unknown(error(text, "post")));
  }
  for (const text of ["请补充必填内容 PRIVATE", "每页条数不能超过0", "每页条数不能超过2147483648"]) {
    assert.equal(error(text).stage, "read");
  }
});

test("T14 对齐字符、UTF-8 字节与 Java 空白，保留密码策略和已有合法输入", () => {
  assert.equal(strip("\u3000\u00a0x\u00a0\t"), "\u00a0x\u00a0");
  checkUsername(" 1.a ");
  assert.throws(() => checkUsername(".aa"), /开头/);
  assert.throws(() => checkUsername("a".repeat(33)), /32/);
  checkProfile({ ...account.profile, nickname: "📦".repeat(64) });
  assert.throws(() => checkProfile({ ...account.profile, nickname: "📦".repeat(65) }), /昵称.*64/);
  assert.throws(() => checkProfile({ ...account.profile, email: "x\u0000" }), /邮箱/);
  checkNewPassword("x");
  checkNewPassword("📦".repeat(256));
  assert.throws(() => checkNewPassword("📦".repeat(256) + "x"), /1024/);
  assert.throws(() => checkNewPassword("\ud800"), /无效/);
  checkRole(" " + "📦".repeat(120), "📦".repeat(500), "a".repeat(80));
  assert.throws(() => checkRole("员工", "", "Reader"), /小写/);
  assert.throws(() => checkRole("员工", " ".repeat(501)), /500/);
  assert.equal(catalogText("📦".repeat(120), "商品名称", 120).length, 240);
  assert.throws(() => catalogText(" ".repeat(10), "单位", 32), /单位/);
  assert.throws(() => catalogCode("a".repeat(81)), /80/);
});

test("同一公开码仅在预期业务及消息契约内给出字段指引，拒绝套用到无关接口", () => {
  for (const message of ["用户名长度须为3至32个字符", "用户名首位须为英文字母或数字"]) {
    const body = { code: "USER_INVALID_USERNAME", message, data: null, traceId: "safe-id" };
    const error = responseError("/admin/users", 400, body, null, "post");
    assert.equal(error.message, message);
    assert.equal(error.code, body.code);
    assert.equal(error.reference, body.traceId);
    assert.equal(error.stage, "rejected");
    assert.ok(unknown(responseError("/admin/products", 400, body, null, "post")));
  }
  for (const message of ["请填写必填项", "单位须为1至32个有效字符，且首尾不能有空白"]) {
    const body = { code: "CORE_INVALID_ARGUMENT", message, data: null };
    assert.equal(responseError("/admin/products", 400, body, null, "post").message, message);
  }
  const login = { code: "AUTH_INVALID_INPUT", message: "登录请求体不能超过16 KiB", data: null };
  assert.equal(responseError("/auth/login", 400, login, null).message, login.message);
  const body = { code: "CORE_INVALID_ARGUMENT", message: "PRIVATE", data: null };
  assert.ok(unknown(responseError("/admin/products", 400, body, null, "post")));
});

test("组织输入拒绝保留实际字段、长度、编码与版本提示，区分平台和应用预检", () => {
  const root = "/admin/organizations";
  const assertRejected = (method, path, message, code = "ORGANIZATION_INVALID_INPUT") => {
    const body = { code, message, data: null, traceId: "org-1" };
    assert.throws(() => readReceipt(method, path, {}, 400, body, "org-1"), error =>
      error.stage === "rejected" && error.code === code && error.message === message && error.reference === "org-1");
  };
  for (const [method, path] of [["post", root], ["put", root + "/2"]]) {
    for (const message of ["名称不能为空白", "名称首尾不能包含空白", "名称不能超过 120 个字符",
      "说明不能为空白", "说明首尾不能包含空白", "说明不能超过 500 个字符", "输入不符合组织契约"]) {
      assertRejected(method, path, message);
    }
    assertRejected(method, path, "名称须为1至120个有效字符，且首尾不能有空白", "CORE_INVALID_ARGUMENT");
  }
  assertRejected("post", root, "编码须为 1–80 位，以英文字母或数字开头，其余可含英文字母、数字、点、下划线和连字符");
  assertRejected("post", root, "业务对象编号必须为正整数");
  for (const suffix of ["", "/move", "/status"]) {
    assertRejected("put", root + "/2" + suffix, "业务对象编号必须为正整数");
    assertRejected("put", root + "/2" + suffix, "预期版本不能为负数");
  }
});

test("组织提示不接受错配动作、非契约字段、伪造限额或附带敏感内容的响应", () => {
  const root = "/admin/organizations";
  const body = { code: "ORGANIZATION_INVALID_INPUT", message: "名称不能超过 120 个字符", data: null };
  for (const [method, path, status, data] of [
    ["post", "/admin/products", 400, body], ["put", root + "/2/move", 400, body],
    ["put", root + "/2/status", 400, body], ["delete", root + "/2", 400, body],
    ["put", root + "/2", 400, { ...body, message: "编码须为 1–80 位，以英文字母或数字开头，其余可含英文字母、数字、点、下划线和连字符" }],
    ["post", root, 400, { ...body, message: "预期版本不能为负数" }],
    ["post", root, 400, { ...body, code: "CORE_INVALID_ARGUMENT" }],
    ["post", root, 409, body], ["post", root, 400, { ...body, data: "PRIVATE" }],
    ["post", root, 400, "<html>PRIVATE</html>"],
    ...["未知组织错误", "名称不能超过 121 个字符", "说明不能超过 120 个字符", "任职结束时间必须晚于开始时间",
      "名称不能超过 120 个字符 SQL=PRIVATE", "名称不能为空白\nPRIVATE"].map(message =>
      ["post", root, 400, { ...body, message }])
  ]) {
    const error = responseError(path, status, data, "org-2", method);
    assert.ok(unknown(error));
    assert.equal(error.code, "");
    assert.match(error.message, /勿重复提交/);
    assert.doesNotMatch(error.message, /PRIVATE|SQL|名称|说明|编码|任职/);
  }
});

test("错配创建回执、动作和返回类型不证明本次操作成功", () => {
  assert.throws(() => readReceipt("post", "/admin/users", { username: "other" }, 200, envelope(account)), unknown);
  assert.throws(() => readReceipt("post", "/admin/roles", { code: "other" }, 200, envelope(role)), unknown);
  assert.throws(() => readReceipt("put", "/admin/products/4/move", {}, 200, envelope(saved)), unknown);
  assert.throws(() => readReceipt("post", "/admin/permissions/4/policy", {}, 204, null), unknown);
  assert.throws(() => readReceipt("post", "/admin/users/2/warehouse-scope", {}, 200, envelope(true)), unknown);
});

test("WP05 A14/A15 只信任目录与详情各自的 GET、状态、公开码和受控消息", () => {
  const directory = "/admin/user-directory";
  const detail = "/admin/users/9223372036854775807";
  const receive = (path, status, code, message, method) =>
    responseError(path, status, { data: null, code, message }, "unit-42", method);
  for (const [path, status, code, message] of [
    [directory, 400, "CORE_INVALID_ARGUMENT", "账户状态只能是 NORMAL 或 DISABLED"],
    [directory, 400, "CORE_INVALID_ARGUMENT", "用户检索参数只能指定一次"],
    [directory, 400, "CORE_INVALID_ARGUMENT", "关联标识必须为有效的正十进制整数"],
    [directory, 400, "CORE_INVALID_ARGUMENT", "每页条数不能超过100"],
    [directory, 400, "USER_INVALID_REQUEST", "查询关键词不能超过64个字符"],
    [directory, 400, "USER_INVALID_REQUEST", "查询关键词包含控制字符或无效编码"],
    [detail, 404, "USER_ACCOUNT_UNAVAILABLE", "用户不可用"],
    ...[directory, detail].flatMap(path => [
      [path, 403, "PERMISSION_ACCESS_DENIED", "权限操作未获授权"],
      [path, 403, "USER_ACCESS_DENIED", "无权执行用户操作"],
      [path, 503, "PERMISSION_AUTHORITY_FAILURE", "权限资格或管理策略不可用"],
      [path, 503, "PERMISSION_STORAGE_FAILURE", "权限存储不可用"],
      [path, 503, "AUTH_UNAVAILABLE", "认证服务暂不可用"],
      [path, 503, "USER_STORAGE_FAILURE", "用户服务暂时不可用"],
      [path, 500, "CORE_INTERNAL_ERROR", "Internal error"]
    ])
  ]) {
    const error = receive(path + "?keyword=PRIVATE", status, code, message);
    assert.equal(error.code, code);
    assert.equal(error.reference, "unit-42");
    assert.doesNotMatch(error.message, /PRIVATE|已经删除|不存在/);
    assert.equal(receive(path, status, code, message, "post").code, "");
    assert.equal(receive(path, status, code, message + "PRIVATE").code, "");
  }
  assert.equal(receive(detail, 404, "USER_ACCOUNT_UNAVAILABLE", "用户不可用").message,
    "当前无法读取该账户，请刷新后重新核对。");
  assert.match(receive(directory, 404, "CORE_NOT_FOUND", "Resource not found").message, /版本/);
  assert.match(receive(directory, 500, "CORE_INTERNAL_ERROR", "Internal error").message, /版本/);
  for (const path of [directory, detail, "/admin/users/0", "/admin/users/9223372036854775808", "/admin/users/1/detail"]) {
    assert.equal(receive(path, 400, "USER_PASSWORD_REQUIRED", "请输入新密码").code, "");
    if (path !== detail) assert.equal(receive(path, 404, "USER_ACCOUNT_UNAVAILABLE", "用户不可用").code, "");
  }
});

test("WP05 A20 写回执不得附赠可办动作、错误的保护状态、错配头像或个人信息", () => {
  const saved = { ...account, protectedAccount: null };
  const input = { nickname: "员工", original: account.profile };
  assert.deepEqual(readReceipt("put", "/admin/users/2/profile", input, 200, envelope(saved)), saved);
  for (const [method, path, receipt] of [["post", "/admin/users", account], ["put", "/admin/users/2/profile", saved]]) {
    for (const change of [{ actions: ["user:update"] }, { protectedAccount: true }, { private: "PRIVATE" },
      { profile: { ...account.profile, private: "PRIVATE" } }]) {
      assert.throws(() => readReceipt(method, path, input, 200, envelope({ ...receipt, ...change })), unknown);
    }
  }
  assert.throws(() => readReceipt("put", "/admin/users/2/profile", input, 200,
    envelope({ ...saved, profile: { ...account.profile, avatar: "other" } })), unknown);
});

test("WP05 A13 预览保留原始目标和提案供窗口复核，原有影响校验仍然生效", () => {
  const proposal = { read: { mode: "ALL", warehouseIds: [] }, write: { mode: "NONE", warehouseIds: [] }, version: "1" };
  const preview = { subjectId: "2", proposal, changed: true, requiresCheck: true, sensitive: [],
    fingerprint: "a".repeat(64), creationBefore: false, creationAfter: true };
  const decode = data => readReceipt("post", "/admin/users/2/warehouse-scope/impact", proposal, 200, envelope(data));
  assert.deepEqual(decode(preview), preview);
  assert.throws(() => decode({ ...preview, fingerprint: "" }));
});
