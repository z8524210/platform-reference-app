import test from "node:test";
import assert from "node:assert/strict";
import { computed, effectScope, ref } from "vue";
import { useRoleSearch } from "../src/views/admin/useRoleSearch.ts";
import { allowsMode, allowsWarehouse, planMode, refreshNames, savedWarehouses, withinRange } from "../src/views/admin/warehouseRangeRules.ts";

const none = { mode: "NONE", warehouseIds: [] };
const all = { mode: "ALL", warehouseIds: [] };
const specified = (...warehouseIds) => ({ mode: "SPECIFIED", warehouseIds });

test("冲突后保留草稿只更新同 ID 同编码的名称，不补入新范围或误替换旧仓库", () => {
  const east = { id: "9007199254740992", code: "EAST", name: "原东仓" };
  const west = { id: "9007199254740993", code: "WEST", name: "西仓" };
  const renamed = { ...east, name: "东仓" };
  const draft = [west, east];
  const actual = refreshNames(draft, [{ ...west, code: "OTHER" }, renamed, { ...west, id: "5" }]);
  assert.deepEqual(actual, [west, renamed]);
  assert.deepEqual(refreshNames(draft, []), draft);
  assert.equal(draft[1].name, "原东仓");
});

test("停用账户仅可保持或缩小原范围，原全仓仍可缩至指定仓库", () => {
  for (const [saved, allowed] of [[none, ["NONE"]], [specified("1"), ["NONE", "SPECIFIED"]],
    [all, ["NONE", "SPECIFIED", "ALL"]]]) {
    assert.deepEqual(["NONE", "SPECIFIED", "ALL"].filter(mode => allowsMode(saved, mode)), allowed);
    assert.ok(withinRange(saved, none));
    assert.ok(withinRange(saved, saved));
  }
  assert.ok(withinRange(all, specified("1", "2")));
  assert.ok(allowsWarehouse(all, "2"));
  assert.equal(withinRange(none, specified("1")), false);
  assert.equal(withinRange(specified("1", "2"), all), false);
  assert.equal(allowsWarehouse(none, "2"), false);
});

test("查看与维护分别比对，禁止换仓或复制扩权，允许恢复原勾选和移除越界草稿", () => {
  const read = specified("1", "9007199254740993");
  const write = specified("1");
  assert.ok(allowsWarehouse(read, "9007199254740993"));
  assert.equal(allowsWarehouse(read, "9007199254740992"), false);
  assert.equal(allowsWarehouse(write, "9007199254740993"), false);
  assert.equal(withinRange(write, read), false);
  assert.equal(withinRange(write, specified("9007199254740993")), false);
  assert.ok(withinRange(read, specified("9007199254740993", "1")));
  assert.ok(withinRange(read, write));
  assert.ok(withinRange(write, specified("1")));
  assert.equal(withinRange(read, specified("2", "1")), false);
  assert.ok(withinRange(read, specified("1")));
});

test("只核对原有仓库时，取消勾选不排走当前行，冲突草稿另列且不覆盖最新名称", () => {
  const first = { id: "1", code: "A", name: "一仓" };
  const second = { id: "2", code: "B", name: "二仓" };
  const old = { id: "3", code: "C", name: "原三仓" };
  const saved = [first, second];
  assert.deepEqual(savedWarehouses(saved, [second]), [first, second]);
  assert.deepEqual(savedWarehouses(saved, [old, { ...first, name: "旧名称" }]), [first, second, old]);
  assert.deepEqual(savedWarehouses(saved, []), [first, second]);
});

function rolePage(t) {
  const scope = effectScope();
  t.after(() => scope.stop());
  const allowed = ref(true);
  const calls = [];
  const page = {
    total: ref(47), size: 20, number: ref(1), error: ref(""), loading: ref(false),
    async load(current, criteria, afterSave) {
      this.number.value = current;
      calls.push([current, criteria.keyword, afterSave]);
    },
    reset() { this.total.value = 0; this.error.value = ""; }
  };
  const catalog = scope.run(() => useRoleSearch(page, computed(() => allowed.value)));
  return { allowed, page, calls, catalog, scope };
}

test("分配页候选角色独立筛选，翻页和保存刷新沿用条件，末页消失只纠正一次", async t => {
  const { page, calls, catalog } = rolePage(t);
  const other = rolePage(t);
  await catalog.search("分拣");
  await catalog.load(3);
  assert.equal(other.catalog.applied.value, "");
  assert.deepEqual(other.calls, []);
  page.total.value = 40;
  assert.equal(catalog.visibleTotal.value, undefined);
  await catalog.load(3, true);
  assert.deepEqual(calls, [[1, "分拣", false], [3, "分拣", false], [3, "分拣", true], [2, "分拣", true]]);
  assert.equal(catalog.visibleTotal.value, 40);
  page.total.value = 0;
  await catalog.load(2);
  assert.equal(calls.length, 5);
  assert.equal(catalog.number.value, 1);
  assert.match(catalog.emptyText.value, /未找到匹配/);
  await catalog.search("");
  assert.deepEqual(calls.at(-1), [1, undefined, false]);
});

test("旧查询迟到不能抢占新条件，撤权后不再补读或保留已提交条件", async t => {
  for (const action of ["search", "revoke", "dispose"]) {
    const { allowed, page, calls, catalog, scope } = rolePage(t);
    const pending = Promise.withResolvers();
    const load = page.load.bind(page);
    page.load = async (...args) => {
      await load(...args);
      if (args[0] === 3) await pending.promise;
    };
    await catalog.search("旧条件");
    const previous = catalog.load(3);
    page.total.value = 1;
    if (action === "search") await catalog.search("新条件");
    if (action === "revoke") {
      allowed.value = false;
      catalog.reset();
      await catalog.search("不可提交");
      assert.equal(catalog.applied.value, "");
      assert.equal(catalog.number.value, 1);
    }
    if (action === "dispose") {
      scope.stop();
      await catalog.load(1);
    }
    pending.resolve();
    await previous;
    assert.equal(calls.length, action === "search" ? 3 : 2);
    if (action === "search") assert.deepEqual(calls.at(-1), [1, "新条件", false]);
  }
});

test("请求中隐藏旧计数，已保存后的查询异常不重新发起或误报写入失败", async t => {
  const { page, calls, catalog } = rolePage(t);
  page.loading.value = true;
  assert.equal(catalog.visibleTotal.value, undefined);
  page.loading.value = false;
  page.error.value = "读取失败";
  await catalog.load(3, true);
  assert.equal(catalog.visibleTotal.value, undefined);
  assert.match(catalog.error.value, /本次已保存.*请勿重复提交.*读取失败/);
  assert.deepEqual(calls, [[3, undefined, true]]);
});

test("指定名单按 ID 独立记忆，全部和未分配不泄漏名称或 ID，主动清空不使用首次默认值", () => {
  const warehouses = ["1", "2"].map(id => ({ id, name: "同名", code: "W" + id }));
  const draft = { read: specified("1", "2"), write: specified("2"), version: "1", warehouses };
  const off = planMode(draft, {}, "read", "NONE");
  assert.ok(off.warning);
  assert.deepEqual([off.read, off.write, off.warehouses], [none, none, []]);
  const back = planMode({ ...draft, ...off }, off.saved, "read", "SPECIFIED");
  assert.deepEqual([back.read, back.write, back.warehouses], [draft.read, none, warehouses]);
  const both = planMode({ ...draft, ...back }, back.saved, "write", "SPECIFIED");
  assert.deepEqual(both.write, draft.write);
  const full = planMode(draft, {}, "read", "ALL");
  assert.deepEqual([full.read, full.warehouses], [all, [warehouses[1]]]);
  const current = { ...draft, ...full };
  assert.deepEqual(planMode(current, {}, "read", "SPECIFIED").read, draft.write);
  const empty = planMode(current, { read: [] }, "read", "SPECIFIED");
  assert.match(empty.warning, /W2/);
  assert.deepEqual([empty.read, empty.write, empty.warehouses], [specified(), specified(), []]);
  assert.deepEqual(current.write, specified("2"));
});

test("恢复指定维护时只保留可查看的仓库，取消前不改变原名单，100 个仓库往返不截断", () => {
  const warehouses = Array.from({ length: 100 }, (_, i) => ({ id: String(i + 1), name: "仓", code: "W" + i }));
  const ids = warehouses.map(w => w.id);
  const draft = { read: all, write: specified(...ids), version: "1", warehouses };
  const off = planMode(draft, {}, "write", "NONE");
  const current = { ...draft, ...off };
  assert.deepEqual(planMode(current, off.saved, "write", "SPECIFIED").write, draft.write);
  const read = specified(...ids.slice(1));
  const limited = planMode({ ...current, read, warehouses: warehouses.slice(1) }, off.saved, "write", "SPECIFIED");
  assert.match(limited.warning, /W0/);
  assert.deepEqual(limited.write, read);
  assert.deepEqual(limited.warehouses, warehouses.slice(1));
  assert.deepEqual(off.saved.write, warehouses);
});
