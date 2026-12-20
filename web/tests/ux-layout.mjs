// 对同一生产构建核对显示、键盘路径与布局。任何密码表单只检验控件，不截取原图。
import assert from "node:assert/strict";
import {
  browser, button, click, close, complete, desk, dialog, dir, enter, faults, hidden, input, login,
  menu, phone, row, search, shot, stage, step, submit, target
} from "./wp05-browser-base.mjs";

const dimensions = [320, 375, 390, 560, 720, 760, 768, 900, 990, 991, 1024, 1140, 1280, 1540];
const recordsPath = "/api/admin/grants/v1/operations/search";
const frame = p => p.evaluate(async () => {
  for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
});
async function resize(p, width) {
  await p.setViewportSize({ width, height: width === desk.width ? desk.height : width < 380 ? 720 : width < 760 ? 844 : 768 });
  await frame(p);
}
async function bounds(p, title) {
  const sizes = await p.evaluate(() => {
    const navbar = document.querySelector(".navbar");
    const header = document.querySelector(".admin-heading");
    const main = document.querySelector(".app-main");
    const area = document.querySelector(".admin-page .el-card__body");
    const off = e => e ? Math.max(0, Math.round(Math.max(
      e.scrollWidth - e.clientWidth, e.getBoundingClientRect().right - window.innerWidth))) : 0;
    return [window.innerWidth, off(document.documentElement), off(navbar), off(header), off(main), off(area)];
  });
  if (sizes.slice(1).some(n => n > 2)) {
    console.log("布局越界", title, ...sizes);
    console.log("组件尺寸", await p.evaluate(() => {
      const nodes = document.querySelectorAll(".admin-heading, .admin-heading > *, .filter-bar, .user-list, .pager, .el-pagination, .el-card__body, .admin-page, .main-container");
      return [...nodes].map(n => [n.classList[0], Math.round(n.getBoundingClientRect().x), n.clientWidth, n.scrollWidth]);
    }));
    throw new Error();
  }
}
async function capture(p, name) {
  step(name);
  await shot(p, name);
  await bounds(p, name);
}
async function draft(p, width) {
  step("用户筛选稳定性 " + width);
  const field = p.locator("#user-keyword");
  const marker = p.locator("#query-state");
  const box = async () => (await p.locator(".user-list").boundingBox()).y;
  await resize(p, width);
  await bounds(p, "用户管理");
  if (width === 768) {
    await menu(p, "系统管理").waitFor();
    const icons = p.locator(".el-menu--collapse > .el-sub-menu > .el-sub-menu__title .el-icon:first-child, .el-menu--collapse > .el-menu-item .el-icon");
    const centers = await icons.evaluateAll(items => items.map(item => {
      const { x, width } = item.getBoundingClientRect();
      return Math.round(x + width / 2);
    }));
    console.log("折叠菜单中心", ...centers);
    assert.ok(centers.length >= 2 && centers.every(center => Math.abs(center - 27) <= 3));
  }
  const y = await box(), count = p.metrics.directory;
  if ([320, 390, 768, 1024, 1280, 1540].includes(width)) {
    await capture(p, "layout-users-" + width);
  }
  await field.fill("林舟");
  await marker.filter({ hasText: /回车或查询.*翻页/ }).waitFor();
  assert.ok(await marker.evaluate(e => e.offsetWidth <= 1 && getComputedStyle(e).position === "absolute"));
  assert.doesNotMatch(await p.locator(".query").textContent(), /显示上次结果|尚未查询/);
  await frame(p);
  const typed = await box();
  assert.ok(Math.abs(typed - y) < 1);
  await bounds(p, "用户草稿");
  if ([320, 390, 1024, 1540].includes(width)) await capture(p, "layout-draft-" + width);
  await field.fill("");
  assert.equal((await marker.innerText()).trim(), "");
  assert.ok(Math.abs((await box()) - y) < 1);
  assert.equal(p.metrics.directory, count);
  const first = await p.locator(".user-row").first().boundingBox();
  const title = await p.locator(".navbar").boundingBox();
  assert.ok(title.height < 70);
  console.log("位置", width, ...[y, typed, first.height, title.height].map(Math.round));
}

async function keyboard() {
  step("目录岗位的真实键盘选取和身份核对");
  const p = await login(input.IT);
  await enter(p);
  const field = p.locator("#user-keyword");
  const code = p.locator("#user-id");
  for (const width of [desk.width, phone.width]) {
    await resize(p, width);
    for (const name of ["staff002", "night_043"]) {
      const result = await search(p, name, "", true);
      assert.equal(result.items.length, 1);
      const person = result.items[0];
      assert.equal(person.username, name);
      const item = target(p, person);
      for (let i = 0; i < 16 && !await item.locator(".id:focus").count(); i++) await p.keyboard.press("Tab");
      await item.locator(".id:focus").waitFor();
      const selected = await p.evaluate(() => getSelection()?.toString());
      assert.equal(selected, person.id);
      if (name === "night_043") {
        assert.equal(selected, "9007199254740993");
        await capture(p, "layout-id-" + width);
      }
      await field.fill("");
      await code.fill(selected);
      const exact = await submit(p, () => code.press("Enter"));
      assert.deepEqual(exact.items.map(x => x.id), [person.id]);
      const reset = button(item, "重置密码");
      for (let i = 0; i < 16 && !await reset.evaluate(el => el.matches(":focus")); i++) await p.keyboard.press("Tab");
      assert.ok(await reset.evaluate(el => el.matches(":focus")));
      await p.keyboard.press("Enter");
      const win = dialog(p, "重置密码");
      await win.getByText(new RegExp(person.id)).first().waitFor();
      await win.locator("#admin-password").fill("密".repeat(342));
      await button(win, "显示新密码").click();
      assert.equal(await win.locator("#admin-password").getAttribute("type"), "text");
      await button(win, "确认重置密码").click();
      await win.locator("#admin-password:focus").waitFor();
      assert.ok(await win.locator("#admin-password").evaluate(e => !e.value && e.type === "password"));
      await p.keyboard.press("Escape");
      await hidden(win);
      await p.waitForFunction(() => document.activeElement?.innerText?.includes("重置密码"));
    }
  }
  assert.deepEqual(p.metrics, { directory: 9, detail: 0, legacy: 0, writes: 0 });
  await p.close();
  console.log("PASS 单岗键盘短号及长号各两次，目录 9、详情 0、旧列表 0、写入 0，拒绝后清密");
}

async function users(p) {
  step("用户筛选、权限标识和个人办理窗口");
  await menu(p, "系统管理").click();
  await enter(p);
  for (const width of dimensions) await draft(p, width);
  await menu(p, "用户管理").waitFor();
  const field = p.locator("#user-keyword");
  const code = p.locator("#user-id");
  const before = p.metrics.directory;
  await code.fill("012345");
  await code.press("Enter");
  const queryError = p.locator("#query-error");
  await queryError.waitFor();
  assert.equal(await queryError.innerText(), "请输入有效的账户 ID，例如 123。");
  await p.locator("#user-id:focus").waitFor();
  assert.equal(p.metrics.directory, before);
  assert.equal(await code.getAttribute("aria-invalid"), "true");
  assert.equal(await code.getAttribute("aria-describedby"), "query-error");
  assert.notEqual(await field.getAttribute("aria-invalid"), "true");
  await code.fill("");
  await hidden(queryError);
  assert.notEqual(await code.getAttribute("aria-invalid"), "true");
  assert.equal(await code.getAttribute("aria-describedby"), "query-state");
  await field.fill("分拣");
  const second = await submit(p, p.locator(".btn-next"), 2);
  assert.equal(second.totalItems, 45);
  assert.equal(await field.inputValue(), "分拣");
  await submit(p, button(p, "刷新"), 2);
  await submit(p, button(p, "重置"));
  assert.equal(await field.inputValue(), "");
  step("长昵称从桌面切到手机，侧栏切换前后都不应挤压操作");
  const longest = await search(p, "箱📦".repeat(32));
  assert.equal(longest.totalItems, 1);
  const item = target(p, longest.items[0]);
  const reads = p.metrics.directory;
  for (const width of [390, 320, 390, 320]) {
    await p.setViewportSize({ width, height: 720 });
    const [left, overflow, right] = await item.evaluate(e => [
      e.closest(".main-container").getBoundingClientRect().left,
      e.scrollWidth - e.clientWidth, e.getBoundingClientRect().right
    ]);
    assert.ok(left === 0 && overflow <= 2 && right <= width);
    await frame(p);
    assert.ok(await item.evaluate(e => e.scrollWidth <= e.clientWidth + 2));
    await resize(p, desk.width);
  }
  assert.equal(p.metrics.directory, reads);
  const people = await search(p, "林舟", "", true);
  assert.equal(people.totalItems, 2);
  await capture(p, "layout-twins");
  for (const person of people.items) {
    const panel = dialog(p, "分配角色");
    await button(target(p, person), "角色").click();
    await panel.getByText("暂未分配角色").waitFor();
    if (person.status === "DISABLED") {
      await panel.getByText(/已停用.*不可授予/).first().waitFor();
      assert.equal(await panel.locator("#assignment-keyword").count(), 0);
    } else await button(row(panel, "east-query"), "授予").waitFor();
    await capture(p, "layout-assignment-" + person.status.toLowerCase());
    await close(panel);
    await complete(p);
  }
  await button(target(p, people.items[1]), "仓库授权").click();
  const panel = dialog(p, "仓库授权");
  await panel.getByText("指定仓库", { exact: true }).first().waitFor();
  await capture(p, "layout-scope");
  await resize(p, 390);
  await capture(p, "layout-scope-mobile");
  await close(panel);
  await complete(p);
  const toggle = button(p, "展开导航");
  await toggle.click();
  await p.locator(".sidebar-logo-link:focus").waitFor();
  await capture(p, "layout-navigation-mobile");
  await p.keyboard.press("Escape");
  await frame(p);
  console.log("关闭侧栏", await p.evaluate(() => [
    document.querySelector(".app-wrapper").className,
    document.activeElement?.tagName, document.activeElement?.getAttribute("aria-label")
  ]));
  await p.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "展开导航");
  assert.equal(await p.getByRole("navigation", { name: "主导航" }).count(), 0);
  await resize(p, 1024);
  await menu(p, "用户管理").waitFor();
  await capture(p, "layout-navigation-restored");
  await resize(p, 768);
  await button(p, "展开导航").click();
  await menu(p, "用户管理").waitFor();
  await capture(p, "layout-tablet-expanded");
  await p.setViewportSize(desk);
  const switcher = button(p, "切换菜单主题");
  await switcher.click();
  await p.locator('html[data-theme="light"]').waitFor();
  await capture(p, "layout-light");
  await switcher.click();
  await p.locator('html[data-theme="default"]').waitFor();
  await button(p, "收起导航").click();
  await button(p, "展开导航").click();
  await menu(p, "用户管理").waitFor();
  console.log("PASS 用户列表 14 档无跳动，折叠、展开、主题和小屏键盘开关");
}

async function catalogs(p) {
  const modules = [
    ["角色管理", "roles", "创建角色"], ["权限目录", "permissions"],
    ["组织管理", "organizations", "新增组织"], ["商品管理", "products", "新增商品"],
    ["仓库管理", "warehouses", "新增仓库"]
  ];
  for (const [name, key, action] of modules) {
    step("工作入口 " + name);
    if (!await menu(p, name).isVisible()) await menu(p, "系统管理").click();
    await menu(p, name).click();
    await p.getByRole("heading", { name, exact: true }).first().waitFor();
    await complete(p);
    const heading = p.locator(".admin-heading");
    await heading.waitFor();
    if (key === "permissions") await p.locator(".directory table").waitFor();
    if (key === "organizations") await row(p, "SUPPLY").first().waitFor();
    for (const width of [1540, 1024, 768, 390, 320]) {
      await resize(p, width);
      await bounds(p, name);
      if ([1540, 390].includes(width)) await capture(p, "layout-" + key + "-" + width);
      const table = p.locator(".admin-page .el-table:visible").first();
      if (await table.count()) {
        const size = await table.evaluate(e => {
          const body = e.querySelector(".el-table__body-wrapper .el-scrollbar__wrap");
          return body ? body.scrollWidth - body.clientWidth : 0;
        });
        if (size > 2) console.log("表内滚动", key, width, size);
        assert.ok(size <= 2);
      }
      if (action && [1540, 320].includes(width)) {
        await button(heading, action).click();
        const win = dialog(p, key === "roles" ? "创建普通角色" : action);
        await win.waitFor();
        await capture(p, "layout-" + key + "-form-" + width);
        assert.ok(await win.evaluate(e => e.scrollWidth <= e.clientWidth + 2 && e.getBoundingClientRect().right <= innerWidth));
        await close(win);
      }
    }
    if (key === "products" || key === "warehouses") {
      const form = p.locator("form.catalog-search");
      const query = form.locator("input").first();
      await query.fill("absent-code");
      const none = await click(p, () => query.press("Enter"), "GET", "/api/admin/" + key);
      assert.equal(none.totalItems, 0);
      await complete(p);
      for (const width of [320, 390, 1024]) {
        await resize(p, width);
        const empty = p.locator(".admin-page .el-table__empty-text");
        await empty.filter({ hasText: "未找到" }).waitFor();
        await capture(p, "layout-" + key + "-empty-" + width);
        assert.ok(await empty.evaluate(e => e.getBoundingClientRect().height <= 110 &&
          e.clientWidth >= e.closest(".el-table").clientWidth - 2));
      }
    }
    await resize(p, desk.width);
    if (key === "roles") {
      await button(row(p, "system-admin"), "查看权限").click();
      const drawer = p.locator(".role-drawer");
      await drawer.locator("#permission-keyword").waitFor();
      await drawer.locator(".permission-list[aria-busy=false]").waitFor();
      await drawer.getByRole("region", { name: "权限清单" }).waitFor();
      await capture(p, "layout-drawer-desktop");
      for (const width of [390, 320]) {
        await resize(p, width);
        const all = button(drawer, "查看全部已配置");
        const history = button(drawer, "我的授权办理");
        const a = await all.boundingBox(), h = await history.boundingBox();
        const list = await drawer.locator(".permission-list").boundingBox();
        assert.ok(a.y + a.height <= h.y + 1 && h.y + h.height <= list.y + 1);
        await all.click();
        await drawer.getByText("全部已配置 28 项", { exact: true }).waitFor();
        await button(drawer, "返回原筛选").click();
        await all.waitFor();
        await capture(p, width === 390 ? "layout-drawer-mobile" : "layout-drawer-narrow");
      }
      if (input.version === "s4") {
        step("窄屏权限抽屉内可见办理列表异常，原入口恢复后收起");
        const list = dialog(p, "我的授权办理");
        const open = button(drawer, "我的授权办理");
        const warning = drawer.locator("#permission-history-warning");
        const writes = p.metrics.writes;
        await p.route("**" + recordsPath + "?*", r => r.fulfill({ status: 503, json: {} }), { times: 1 });
        const failure = await click(p, open, "GET", recordsPath, 503);
        assert.deepEqual([...new URL(failure.url()).searchParams].sort(), [["mode", "exact"], ["page", "1"]]);
        await list.locator(".page-status").filter({ hasText: "读取失败" }).waitFor();
        await button(list, "逐页查看").waitFor();
        assert.equal(await list.locator(".grant-record").count(), 0);
        await button(list, "关闭").click();
        await hidden(list);
        await warning.waitFor();
        assert.equal(await warning.innerText(), "办理列表未更新，请在「我的授权办理」核对。");
        assert.equal(await open.getAttribute("aria-describedby"), await warning.getAttribute("id"));
        await capture(p, "layout-drawer-retry");
        assert.ok(await warning.evaluate(el => {
          const r = el.getBoundingClientRect();
          return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
            el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
        }));
        assert.ok(await open.evaluate(el => el.matches(":focus")));
        const page = await click(p, () => p.keyboard.press("Enter"), "GET", recordsPath);
        assert.equal(page.mode, "exact");
        assert.equal(page.page, "1");
        await list.locator(".unresolved").waitFor();
        await list.locator(".page-status").filter({ hasText: "共 " + page.total + " 条" }).waitFor();
        await button(list, "关闭").click();
        await hidden(list);
        assert.equal(await warning.count(), 0);
        assert.ok(await open.evaluate(el => el.matches(":focus")));
        assert.equal(p.metrics.writes, writes);
      }
      const done = button(drawer, "完成");
      await done.scrollIntoViewIfNeeded();
      assert.ok(await done.evaluate(b => {
        const { top, bottom } = b.getBoundingClientRect();
        return top >= 0 && bottom <= innerHeight;
      }));
      await done.click();
      await hidden(drawer);
      await resize(p, desk.width);
    }
    console.log("PASS 页面", name, "五档布局");
  }
  step("已打开页面切换");
  const change = button(p, "已打开的页面");
  await change.click();
  const tabs = p.locator(".tab-panel");
  await tabs.locator(".tag-title").filter({ hasText: "用户管理" }).waitFor();
  await capture(p, "layout-tabs");
  const back = tabs.getByRole("link").filter({ hasText: "用户管理" });
  await back.press("Enter");
  await p.locator("#user-keyword").waitFor();
  await hidden(tabs);
  await resize(p, 390);
  await change.click();
  await button(tabs, "查看后面的页面").click();
  await button(tabs, "查看前面的页面").click();
  await back.focus();
  await tabs.locator('[aria-current="page"]').filter({ hasText: "用户管理" }).waitFor();
  await capture(p, "layout-tabs-mobile");
  await p.keyboard.press("Escape");
  await hidden(tabs);
  assert.ok(await change.evaluate(b => b === document.activeElement));
  await resize(p, desk.width);
}

async function accountLayout(p) {
  step("个人中心分栏、空提交、短窗口错误回焦和键盘顺序");
  const fields = p.locator(".account-security input[type=password]");
  const submit = button(p, "修改密码并重新登录");
  assert.equal(await fields.count(), 3);
  for (const width of dimensions) {
    await p.setViewportSize({ width, height: width > 900 ? 640 : 500 });
    await frame(p);
    await bounds(p, "个人中心");
    const cards = p.locator(".account-columns > .el-card");
    const [identity, security] = await Promise.all([cards.first().boundingBox(), cards.last().boundingBox()]);
    const area = await p.locator(".account-page").boundingBox();
    assert.ok(area.width <= 961);
    assert.ok(await cards.evaluateAll(items => items.length === 2 &&
      items.every(el => el.scrollWidth <= el.clientWidth + 1)));
    if (area.width >= 700) {
      assert.ok(identity.x + identity.width < security.x && Math.abs(identity.y - security.y) < 1);
    } else {
      assert.ok(identity.y + identity.height < security.y && Math.abs(identity.x - security.x) < 1);
    }
    if (![320, 390, 768, 1024, 1540].includes(width)) continue;
    await submit.click();
    await p.locator("#current-password:focus").waitFor();
    await frame(p);
    assert.equal(await p.locator(".account-security .field-help[role=alert]").count(), 3);
    assert.ok(await p.locator("#current-password-help").evaluate(error => {
      const top = document.querySelector(".navbar").getBoundingClientRect().bottom;
      const item = error.closest(".el-form-item").getBoundingClientRect();
      return item.top >= top - 1 && item.bottom <= innerHeight + 1;
    }));
    await p.keyboard.press("Tab");
    await p.locator("#next-password:focus").waitFor();
    await p.keyboard.press("Tab");
    await p.locator("#confirm-password:focus").waitFor();
    await p.keyboard.press("Tab");
    assert.ok(await submit.evaluate(b => b === document.activeElement));
    assert.equal(p.metrics.writes, 0);
    console.log("个人中心", width, "身份、改密面板宽", Math.round(identity.width), Math.round(security.width));
  }
  await resize(p, desk.width);
  step("无昵称时只显示一次用户名");
  const user = await p.locator(".navbar .operator").textContent();
  await p.route("**/api/auth/me", async route => {
    const response = await route.fetch();
    const json = await response.json();
    json.data.nickname = null;
    await route.fulfill({ response, json });
  }, { times: 1 });
  await p.reload();
  const card = p.locator(".account-identity");
  await card.waitFor();
  assert.equal(await card.locator("h2").textContent(), user);
  assert.equal(await card.locator("dt").count(), 1);
  assert.equal(await card.locator("dt").innerText(), "账户 ID");
  assert.equal(await fields.count(), 3);
  console.log("PASS 个人中心 14 档宽度，短窗口错误可见、键盘顺序、无昵称替代和零发送");
}

async function missing(p) {
  step("个人中心与无效地址恢复");
  await p.locator(".navbar .identity").click();
  await p.locator("#next-password").waitFor();
  assert.equal(await p.locator(".account-page input[type=password]").count(), 3);
  await accountLayout(p);
  await p.goto(process.env.WP05_ORIGIN + "/missing-ux");
  await p.waitForURL("**/error/404");
  await p.locator(".not-found").waitFor();
  await capture(p, "layout-404");
  await resize(p, 320);
  await capture(p, "layout-404-mobile");
  await button(p, "返回首页").click();
  await p.locator(".workbench .pending").waitFor();
  await capture(p, "layout-overview-mobile");
  const history = dialog(p, "我的授权办理");
  if (input.version === "s4") {
    const page = await click(p, button(p, "去核对"), "GET", recordsPath);
    assert.equal(page.mode, "exact");
    assert.equal(page.page, "1");
    const filters = history.locator("#grant-filters");
    await button(filters, "查询").waitFor();
    await button(filters, "重置").waitFor();
    await history.locator(".page-status").filter({ hasText: "共 " + page.total + " 条" }).waitFor();
    for (const area of [filters, history.locator(".el-dialog__footer")]) {
      assert.ok(await area.evaluate(e => e.scrollWidth <= e.clientWidth + 1));
    }
  } else await button(p, "去核对").click();
  await history.locator(".unresolved").waitFor();
  await hidden(history.getByText(input.version === "s4" ? "正在核对第 1 页…" : "正在核对本人办理记录…"));
  await capture(p, "layout-history-mobile");
  assert.ok(await history.evaluate(e => e.scrollWidth <= e.clientWidth + 1));
  await button(history, "关闭").click();
  assert.equal(p.metrics.writes, 0);
  await p.close();
}
try {
  const p = await login(input["管理员"], false);
  await p.locator(".workbench .pending").waitFor();
  await p.locator(".workbench .health").filter({ hasText: "UP" }).waitFor();
  await capture(p, "layout-overview");
  await users(p);
  await catalogs(p);
  await missing(p);
  await keyboard();
  assert.deepEqual(faults, []);
  console.log("PASS 布局、独立岗位键盘、弹层、诊断和恢复");
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-layout|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
