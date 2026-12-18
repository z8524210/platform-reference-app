// 独占目录夹具。慢回读使用可释放的真实请求，不替换响应，不采集个人资料或表单。
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
  browser, input, login, button, menu, row, target, dir, users, enter, click, complete,
  close, hidden, both, shot, step, stage, faults, search, submit, matches, phone, desk
} from "./wp05-browser-base.mjs";

const keyword = p => p.locator("#user-keyword");
const frames = p => p.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
const top = item => item.evaluate(e => e.getBoundingClientRect().top);
const focused = (p, item, name) => p.waitForFunction(([id, label]) => {
  const e = document.activeElement;
  return e.closest(".user-row")?.dataset.id === id && e.innerText.trim() === label;
}, [item.id, name]);
const directory = "**/api/admin/user-directory?*";
const current = (p, item, label) => button(target(p, item), label);

async function hold(p, trigger, check) {
  const release = Promise.withResolvers();
  await p.route(directory, async route => {
    await release.promise;
    await route.continue();
  }, { times: 1 });
  const observed = p.waitForRequest(r => new URL(r.url()).pathname === dir);
  try {
    await trigger();
    await observed;
    await p.locator(".directory-results .empty").waitFor();
    assert.equal(await p.locator(".user-row").count(), 0);
    await frames(p);
    await check();
  } finally {
    release.resolve();
  }
  await complete(p);
}

const labels = { "角色": "分配角色", "仓库授权": "仓库授权", "编辑资料": "编辑资料" };
async function open(p, item, label) {
  const path = users + "/" + item.id + ({ "角色": "/roles", "仓库授权": "/warehouse-scope", "编辑资料": "" })[label];
  const trigger = current(p, item, label);
  await trigger.evaluate(e => e.scrollIntoView({ block: "center" }));
  await frames(p);
  const y = await top(target(p, item));
  const scroll = await p.evaluate(() => window.scrollY);
  await click(p, trigger, "GET", path);
  const during = await p.evaluate(() => window.scrollY);
  const panel = await both(p, labels[label], [item.username, item.id]);
  return { panel, y, scroll, during, path };
}
async function run(p, item, label, mode) {
  step(label + " · " + mode);
  const { panel, y, scroll, during, path } = await open(p, item, label);
  const field = panel.locator("#profile-nickname");
  const write = mode === "保存";
  let done = label === "角色" || write ? "完成" : "取消";
  if (label === "编辑资料") {
    await field.fill("拣货连办");
    if (write) done = "保存";
  } else if (label === "角色" && write) {
    const action = button(row(panel, "east-query"), "授予");
    const ex = /\/grants\/v1\/users\/\d+\/roles\/\d+\/impact$/;
    const preview = await click(p, action, "GET", ex);
    assert.equal(preview.target.subjectId, item.id);
    const confirm = await both(p, "确认授予角色", [item.id, item.username]);
    const receipt = await click(p, button(confirm, "确认授予角色"), "PUT", /\/grants\/v1\/users\/\d+\/roles\/\d+$/);
    assert.equal(receipt.result, "CHANGED");
    assert.equal(receipt.target.subjectId, item.id);
    await hidden(confirm);
    await button(row(panel, "east-query"), "解除").waitFor();
  } else if (label === "仓库授权" && write) {
    await panel.locator(".modes .el-radio-group").first().getByText("指定仓库", { exact: true }).click();
    await row(panel, "EAST").locator("label.el-checkbox").first().click();
    const impact = await click(p, button(panel, "核对变更"), "POST", path + "/impact");
    assert.equal(impact.subjectId, item.id);
    assert.equal(impact.requiresCheck, false);
    assert.equal(await click(p, button(panel, "确认保存"), "PUT", path), true);
    await panel.getByText("本次仓库授权已保存").waitFor();
  }
  const finish = async () => {
    if (mode === "关闭") await close(panel);
    else if (write && label === "编辑资料") {
      const profile = await click(p, button(panel, done), "PUT", path + "/profile");
      assert.equal(profile.id, item.id);
    } else await button(panel, done).click();
    await hidden(panel);
  };
  const ready = await p.evaluate(() => window.scrollY);
  const before = p.metrics.directory;
  if (write || label !== "编辑资料") {
    await hold(p, finish, async () => {
      const seen = await p.locator(".directory-results").evaluate(e => [window.scrollY, e.offsetHeight,
        document.documentElement.scrollHeight, e.getBoundingClientRect().top, e.style.minHeight]);
      console.log("回读位置", stage, scroll, during, ready, ...seen);
      for (const position of [during, ready, seen[0]]) assert.ok(Math.abs(position - scroll) <= 2);
    });
    assert.equal(p.metrics.directory, before + 1);
  } else {
    await finish();
    assert.equal(p.metrics.directory, before);
  }
  await focused(p, item, label);
  await frames(p);
  const delta = await top(target(p, item)) - y;
  console.log("行顶差值", stage, delta);
  assert.ok(Math.abs(delta) <= 2);
  assert.equal(await keyword(p).inputValue(), "草稿");
}

async function stable(p) {
  const data = await enter(p);
  const [a, b] = data.items.slice(17, 19);
  await keyword(p).fill("草稿");
  await run(p, a, "编辑资料", "保存");
  await run(p, b, "编辑资料", "保存");
  assert.equal(await p.locator(".user-row strong").filter({ hasText: "拣货连办" }).count(), 2);
  for (const name of Object.keys(labels)) {
    for (const action of ["关闭", "取消"]) await run(p, a, name, action);
    if (name !== "编辑资料") await run(p, a, name, "保存");
  }
  await shot(p, "continuity-desktop");
  await p.setViewportSize(phone);
  await run(p, b, "角色", "关闭");
  await run(p, b, "仓库授权", "取消");
  await run(p, b, "编辑资料", "取消");
  await shot(p, "continuity-mobile");
  await p.setViewportSize(desk);
  step("原行改名后退出当前筛选");
  await search(p, "拣货连办");
  const { panel, path } = await open(p, a, "编辑资料");
  await panel.locator("#profile-nickname").fill("复核员工");
  await click(p, button(panel, "保存"), "PUT", path + "/profile");
  await complete(p);
  await p.getByText(/该账户已不在当前页/).waitFor();
  await p.locator("#user-keyword:focus").waitFor();
  assert.equal(await keyword(p).inputValue(), "拣货连办");
  assert.equal(await target(p, a).count(), 0);
  assert.equal(await target(p, b).count(), 1);
  console.log("PASS 同昵称相邻账户分别核对，编辑退出筛选不指向他人");
}
async function remember(p) {
  step("第二页保留已提交条件与草稿，切页返回");
  await search(p, "staff");
  const second = await submit(p, p.locator(".btn-next"), 2);
  const person = second.items.at(-2);
  await keyword(p).fill("未提交");
  await current(p, person, "编辑资料").evaluate(e => e.scrollIntoView({ block: "center" }));
  const y = await top(target(p, person));
  await click(p, menu(p, "商品管理"), "GET", "/api/admin/products");
  await click(p, menu(p, "用户管理"), "GET", dir);
  await complete(p);
  await frames(p);
  const restored = await top(target(p, person));
  console.log("换页返回行顶", y, restored, await p.evaluate(() => [scrollY, document.activeElement.tagName]));
  assert.ok(Math.abs(restored - y) <= 2);
  assert.equal(await keyword(p).inputValue(), "未提交");
  await p.locator(".el-pager .is-active").filter({ hasText: "2" }).waitFor();
  step("筛选外开户，长 ID 回执定位和返回");
  await button(p, "创建用户").click();
  const win = await both(p, "创建用户");
  await win.locator("#admin-username").fill("ux.r2.new");
  await win.locator("#profile-nickname").fill("拣货连办");
  await win.locator("#admin-password").fill(randomBytes(24).toString("hex"));
  const [created] = await Promise.all([click(p, button(win, "保存"), "POST", users),
    p.waitForResponse(r => matches(r, "GET", dir))]);
  await complete(p);
  assert.ok(BigInt(created.id) > BigInt(Number.MAX_SAFE_INTEGER));
  const hit = await click(p, button(p, "定位新账户"), "GET", dir);
  assert.deepEqual(hit.items.map(x => x.id), [created.id]);
  await p.locator(".user-row.highlighted").waitFor();
  await shot(p, "continuity-located");
  const back = await click(p, button(p, "返回原列表"), "GET", dir);
  await complete(p);
  assert.deepEqual(back, second);
  assert.equal(await keyword(p).inputValue(), "未提交");
  assert.equal(await p.locator("#user-id").inputValue(), "");
  step("慢回读期间另查长编号，旧请求不抢回焦点");
  const { panel } = await open(p, person, "角色");
  await hold(p, () => close(panel), async () => {
    await keyword(p).fill("");
    const id = p.locator("#user-id");
    await id.fill(created.id);
    await click(p, () => id.press("Enter"), "GET", dir);
  });
  assert.equal(await target(p, created).count(), 1);
  assert.equal(await target(p, person).count(), 0);
  await p.locator("#user-id:focus").waitFor();
  console.log("PASS 切页返回、筛选外开户、原 ID 定位与回退，主动查询优先");
}

try {
  const p = await login(input["管理员"]);
  await stable(p);
  await remember(p);
  assert.deepEqual(faults, []);
  await p.close();
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-continuity|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, error.name, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
