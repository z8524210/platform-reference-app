// 只接受 wp05_browser.py 通过私有管道传入的合成身份，任何失败均只记录步骤及脚本行号。
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import path from "node:path";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.WP05_ORIGIN;
const evidence = process.env.WP05_EVIDENCE;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.equal(path.dirname(evidence), path.resolve("../.local/evidence/wp05"));
const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
export const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
export const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
export const button = (box, name) => box.getByRole("button", { name, exact: true });
export const menu = (p, name) => p.getByRole("navigation").getByRole("menuitem", { name, exact: true });
export const dialog = (p, name) => p.getByRole("dialog", { name, exact: true });
export const row = (box, value) => box.getByRole("row").filter({ hasText: value });
export const target = (p, person) => p.locator('.user-row[data-id="' + person.id + '"]');
export const users = "/api/admin/users";
export const dir = "/api/admin/user-directory";
export const desk = { width: 1540, height: 1000 };
export const phone = { width: 390, height: 844 };
export let stage = "启动";
export const step = value => { stage = value; };
export const faults = [];
export const hidden = x => x.waitFor({ state: "hidden" });
export const complete = p => p.locator(".admin-page [aria-busy=false]").first().waitFor();
export const results = [];
export const matches = (r, method, url) => {
  const pathname = new URL(r.url()).pathname;
  return r.request().method() === method && (url instanceof RegExp ? url.test(pathname) : url === pathname);
};

export async function shot(p, name) {
  await p.locator(".el-message:visible").last().waitFor({ state: "hidden" });
  assert.equal(await p.locator("input[type=password]").count(), 0);
  await p.evaluate(async () => {
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    await Promise.allSettled(document.getAnimations()
      .filter(animation => Number.isFinite(animation.effect?.getComputedTiming().endTime))
      .map(animation => animation.finished));
  });
  await writeFile(path.join(evidence, name + ".png"), await p.screenshot({ animations: "disabled" }),
    { flag: "wx", mode: 0o600 });
}
export async function fit(box, ...labels) {
  const text = await box.innerText();
  for (const part of labels) assert.ok(text.includes(part));
  assert.ok(await box.evaluate(e => e.scrollWidth <= e.clientWidth + 2 && e.getBoundingClientRect().right <= innerWidth + 2));
}
export async function click(p, trigger, method, url, status = 200) {
  const [response] = await Promise.all([
    p.waitForResponse(r => matches(r, method, url)),
    typeof trigger === "function" ? trigger() : trigger.click()
  ]);
  assert.equal(response.status(), status);
  if (status >= 400 || status === 204) return response;
  const body = await response.json();
  assert.equal(body.code, "0");
  return body.data;
}
export async function login(identity = input.admin, system = true) {
  const p = await browser.newPage({ viewport: desk, locale: "zh-CN", reducedMotion: "reduce" });
  const counters = { directory: 0, detail: 0, legacy: 0, writes: 0 };
  p.metrics = counters;
  results.push(counters);
  p.on("pageerror", () => faults.push(stage));
  p.on("request", r => {
    const path = new URL(r.url()).pathname;
    if (path === dir) counters.directory++;
    if (r.method() === "GET" && path === users) counters.legacy++;
    if (/^\/api\/admin\/users\/\d+$/.test(path) && r.method() === "GET") counters.detail++;
    if (/^\/api\/admin\//.test(path) && r.method() !== "GET" && !path.endsWith("/impact")) counters.writes++;
  });
  p.setDefaultTimeout(8000);
  await p.goto(origin + "/login");
  await p.locator("#login-username").fill(identity.username);
  await p.locator("#login-password").fill(identity.password);
  const context = await click(p, button(p, "登录"), "GET", "/api/auth/access-context");
  p.rights = context.permissions;
  await p.waitForURL("**/overview");
  if (system) await menu(p, "系统管理").click();
  return p;
}
export async function enter(p) {
  const values = await click(p, menu(p, "用户管理"), "GET", dir);
  await complete(p);
  assert.equal(p.metrics.legacy, 0);
  return values;
}
export async function submit(p, control, number = 1) {
  const count = p.metrics.directory;
  const values = await click(p, control, "GET", dir);
  await complete(p);
  assert.equal(values.request.pageNumber, number);
  assert.equal(values.request.pageSize, 20);
  assert.equal(p.metrics.directory, count + 1);
  assert.equal(await p.locator(".user-row").count(), values.items.length);
  return values;
}
export async function search(p, keyword = "", id = "", keyboard = false) {
  const field = p.locator("#user-keyword");
  const before = p.metrics.directory;
  await field.fill(keyword);
  await p.locator("#user-id").fill(id);
  assert.equal(p.metrics.directory, before);
  return submit(p, keyboard ? () => field.press("Enter") : button(p, "查询"));
}
export async function status(p, label) {
  await p.locator("form.query .el-select__wrapper").click();
  await p.getByRole("option", { name: label, exact: true }).click();
}
export async function close(win) {
  await win.locator("button.el-dialog__headerbtn").first().click();
  await hidden(win);
}
export async function fault(p, url, transform) {
  await p.route(url, async route => {
    const response = await route.fetch();
    const json = await response.json();
    transform(json.data);
    await route.fulfill({ response, json });
  }, { times: 1 });
}
export async function both(p, name, labels = []) {
  const win = dialog(p, name);
  await win.waitFor();
  for (const label of labels) await win.getByText(label, { exact: false }).first().waitFor();
  return win;
}
