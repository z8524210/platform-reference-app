import test from "node:test";
import assert from "node:assert/strict";
import { criteria, directory, directoryPath, verifiedDetail } from "../src/api/userDirectory.ts";
import { sameRanges, verifiedImpact, verifiedScope } from "../src/api/warehouseScope.ts";

const empty = { keyword: "", userId: "", status: "" };
const id = "9007199254740993";
const row = { id, username: "night_043", nickname: "林舟", status: "NORMAL", protectedAccount: null, actions: [] };
const request = { pageNumber: 1, pageSize: 20 };
const result = { request, totalItems: 1, items: [row] };

test("仅提交启用的筛选条件，按 Java strip 与码点计长，标点按原文传输", () => {
  const filter = keyword => criteria({ ...empty, keyword });
  assert.equal(directoryPath(filter("\t　\n"), 1), "/admin/user-directory?pageNumber=1&pageSize=20");
  const keyword = "𠀀".repeat(64);
  assert.equal(filter("　" + keyword + "\t").keyword, keyword);
  assert.equal(filter("\u00a0x\uFEFF").keyword, "\u00a0x\uFEFF");
  for (const invalid of [keyword + "a", "a\nb", "a\u0080b", "\ud800"]) assert.throws(() => filter(invalid));
  const literal = "0&x=%_+# ?";
  const query = new URLSearchParams(directoryPath({ keyword: literal, userId: id, status: "DISABLED" }, 2).split("?")[1]);
  assert.deepEqual(Object.fromEntries(query), { pageNumber: "2", pageSize: "20", keyword: literal, userId: id, status: "DISABLED" });
  for (const userId of [" ", " 12", "0", "-1", "+2", "09", "1e2", "2.0", "9223372036854775808"]) {
    assert.throws(() => directoryPath({ ...empty, userId }, 1));
  }
  assert.throws(() => criteria({ ...empty, status: "normal" }));
});

test("目录首错按字段标识，编号提示简化后仍拒绝非法输入并允许修正", () => {
  const invalid = { keyword: "名".repeat(65), userId: "01", status: "normal" };
  assert.throws(() => criteria(invalid), { field: "keyword" });
  assert.throws(() => criteria({ ...invalid, keyword: "林\n舟" }), { field: "keyword" });
  for (const userId of ["01", "0", "-2", " 3", "三", "3.0", "9223372036854775808", "1".repeat(20)]) {
    assert.throws(() => criteria({ ...invalid, keyword: "", userId }), {
      field: "userId", message: "请输入有效的账户 ID，例如 123。"
    });
  }
  assert.throws(() => criteria({ ...invalid, keyword: "", userId: "123" }), { field: "status" });
  for (const userId of ["123", id, "9223372036854775807"]) {
    assert.equal(criteria({ ...empty, userId }).userId, userId);
  }
});

test("目录整页校验，拒绝多余资料、错误动作、错误计数或错配的分页与同名对象", () => {
  const byId = { ...empty, userId: id };
  assert.deepEqual(directory(result, byId, 1).items, [row]);
  for (const invalid of [{ id: 123 }, { id: "9007199254740992" }, { profile: null }, { phone: "" },
    { nickname: undefined }, { status: "OTHER" }, { protectedAccount: "true" }, { actions: ["user:restore"] },
    { actions: ["user:read"] }, { actions: ["user:disable", "user:disable"] }]) {
    assert.throws(() => directory({ ...result, items: [{ ...row, ...invalid }] }, byId, 1));
  }
  for (const changes of [{ request: { ...request, pageSize: 19 } }, { request: { ...request, pageNumber: 2 } },
    { totalItems: Number.MAX_SAFE_INTEGER + 1 }, { totalItems: 0 }, { totalItems: 2 }, { items: [] },
    { totalItems: 2, items: [row, row] }, { totalItems: 2, items: [row, { ...row, id: "1" }] }]) {
    assert.throws(() => directory({ ...result, ...changes }, empty, 1));
  }
  assert.throws(() => directory(result, { ...empty, status: "DISABLED" }, 1));
  assert.deepEqual(directory({ ...result, request: { ...request, pageNumber: 2 }, items: [] }, empty, 2).items, []);
});

test("编辑只接受同一账户最新动作与资料，保留头像等原值", () => {
  const profile = { nickname: row.nickname, avatar: "test", email: null, phone: null };
  const detail = { ...row, profile, actions: ["user:update"] };
  assert.equal(verifiedDetail(detail, row, true).profile.avatar, "test");
  assert.equal(verifiedDetail({ ...detail, actions: [] }, row, false).id, id);
  for (const invalid of [{ id: "9007199254740992" }, { username: "other" }, { actions: [] },
    { status: "DISABLED" }, { protectedAccount: true }, { profile: { ...profile, nickname: "改名" } }]) {
    assert.throws(() => verifiedDetail({ ...detail, ...invalid }, row, true));
  }
});

test("仓库授权读取与预览均核对目标，版本和两列范围必须对应同一次提交", () => {
  const none = { mode: "NONE", warehouseIds: [] };
  const base = { read: none, write: none, version: id };
  const proposal = { ...base, read: { mode: "SPECIFIED", warehouseIds: ["2"] } };
  const data = { ...base, subjectId: id, warehouses: [] };
  const preview = { subjectId: id, proposal, changed: true, requiresCheck: false, sensitive: [],
    fingerprint: "0".repeat(64), creationBefore: null, creationAfter: null };
  assert.equal(verifiedScope(data, id).version, id);
  assert.throws(() => verifiedScope(data, "1"));
  assert.equal(verifiedImpact(preview, id, proposal).changed, true);
  assert.throws(() => verifiedImpact(preview, "1", proposal));
  for (const change of [undefined, base, { ...proposal, version: "3" }, { ...proposal, write: proposal.read }]) {
    assert.throws(() => verifiedImpact({ ...preview, proposal: change }, id, proposal));
  }
});

test("查看或维护改回原范围后无需核对，指定全部现有仓仍与覆盖未来新增有别", () => {
  const none = { mode: "NONE", warehouseIds: [] };
  const all = { mode: "ALL", warehouseIds: [] };
  const both = { mode: "SPECIFIED", warehouseIds: ["1", id] };
  const saved = { version: "1", read: both, write: none };
  const draft = structuredClone(saved);
  assert.ok(sameRanges(saved, draft));
  draft.read.warehouseIds.reverse();
  assert.ok(sameRanges(saved, draft));
  draft.write = both;
  assert.ok(!sameRanges(saved, draft));
  draft.write = none;
  assert.ok(sameRanges(saved, draft));
  draft.read = all;
  assert.ok(!sameRanges(saved, draft));
  assert.ok(!sameRanges({ ...draft, write: all }, { ...draft, write: both }));
  draft.read = both;
  assert.ok(sameRanges(saved, draft));
});
