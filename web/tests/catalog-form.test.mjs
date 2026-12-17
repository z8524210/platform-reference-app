import assert from "node:assert/strict";
import test from "node:test";
import { AuthError, responseError } from "../src/api/feedback.ts";
import { readReceipt } from "../src/api/receipts.ts";
import { creationReceipt, organizationOrder, sameRecord } from "../src/views/admin/catalogForm.ts";

test("组织排序支持有符号整数边界，空白、指数和小数不能悄悄转成合法排序", () => {
  assert.equal(organizationOrder("0"), 0);
  assert.equal(organizationOrder("  -2147483648 "), -2147483648);
  assert.equal(organizationOrder("+2147483647"), 2147483647);
  for (const value of ["", "　", "1e2", "0x10", "0.0", "-2147483649", "2147483648", "1 2"]) {
    assert.throws(() => organizationOrder(value), AuthError);
  }
});

const label = { code: "East-A", name: "配送部" };
const id = "9223372036854775807";

test("商品、组织和仓库定位保留长 ID，拒绝同名、同码异 ID 及 ID 与编码不匹配的资料", async () => {
  for (const path of ["/admin/products", "/admin/organizations", "/admin/warehouses"]) {
    const saved = readReceipt("post", path, label, 200, { code: "0", message: "success", data: { id, version: 1 } });
    const receipt = await creationReceipt({ ...label, description: "无需展示" }, Promise.resolve(saved));
    assert.deepEqual(receipt, { ...label, id });
    assert.equal(sameRecord(receipt, { ...label, id, name: "改名后" }), true);
    assert.equal(sameRecord(receipt, { ...label, id: "9223372036854775806" }), false);
    assert.equal(sameRecord(receipt, { ...label, id, code: "East-B" }), false);
    assert.equal(sameRecord(receipt, undefined), false);
  }
});

test("前置失败和明确拒绝可纠正，结果不明只保留核对线索，不能误报已创建", async () => {
  const duplicate = responseError("/admin/products", 409,
    { code: "REFERENCE_POLICY_CONFLICT", message: "商品编码已使用，请检查已有商品或更换编码。", data: null }, "", "post");
  for (const cause of [duplicate, new AuthError("尚未发出", 403, "preflight")]) {
    await assert.rejects(creationReceipt(label, Promise.reject(cause)), error => error === cause);
  }
  const unknown = responseError("/admin/products", 403,
    { code: "CORE_FORBIDDEN", message: "PRIVATE", data: null }, "proxy-403", "post");
  const pending = await creationReceipt(label, Promise.reject(unknown));
  assert.equal(pending.id, undefined);
  assert.equal(pending.code, label.code);
  assert.match(pending.guidance, /请求编号 proxy-403/);
  assert.doesNotMatch(pending.guidance, /PRIVATE/);
  for (const value of [null, true, { id: 1 }, { id: "0" }, { id: "9223372036854775808" }]) {
    assert.equal((await creationReceipt(label, Promise.resolve(value))).id, undefined);
  }
});
