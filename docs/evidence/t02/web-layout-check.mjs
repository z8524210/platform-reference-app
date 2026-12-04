// 通过现有 Playwright 和独立的临时 Chromium 会话核验布局，无需写入用户配置。
import assert from "node:assert/strict";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const browser = await chromium.launch({
  headless: true,
  ...(process.env.BROWSER_EXECUTABLE ? { executablePath: process.env.BROWSER_EXECUTABLE } : {})
});
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  const origin = new URL(process.env.WEB_ORIGIN || "http://127.0.0.1:5173").origin;
  assert.equal(new URL(origin).hostname, "127.0.0.1");
  const outside = new Set();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => {
    const url = new URL(request.url());
    if (["https:", "http:"].includes(url.protocol) && url.origin !== origin) outside.add(url.origin);
  });
  await page.goto(origin + "/unknown-template-route");
  const tabs = page.getByRole("navigation", { name: "已打开的页面" });
  await page.getByRole("heading", { name: "404" }).waitFor();
  assert.equal(await tabs.locator(".scroll-item").count(), 2);
  await tabs.locator(".scroll-item").filter({ hasText: "工程概览" }).click();
  await page.getByRole("heading", { name: "工程概览" }).waitFor();
  await tabs.locator(".scroll-item").filter({ hasText: "页面不存在" }).click();
  await page.getByRole("heading", { name: "404" }).waitFor();
  await tabs.getByRole("button", { name: "关闭页面不存在" }).click();
  await page.getByRole("heading", { name: "工程概览" }).waitFor();
  assert.equal(await tabs.locator(".scroll-item").count(), 1);
  console.log("PASS 未知路径进入模板 404，两个真实页签切换并关闭后回到固定概览");
  await tabs.getByRole("button", { name: "标签操作" }).click();
  const next = page.waitForRequest(request => request.url() === origin + "/api/system/status");
  await page.getByRole("menuitem", { name: "重新加载" }).click();
  await next;
  await page.getByRole("heading", { name: "工程概览" }).waitFor();
  console.log("PASS 固定标签重新加载触发真实同源 GET");
  const theme = page.getByRole("button", { name: "切换菜单主题" });
  const before = await page.locator("html").getAttribute("data-theme");
  await theme.click();
  assert.notEqual(await page.locator("html").getAttribute("data-theme"), before);
  await page.getByRole("button", { name: "收起导航" }).first().click();
  await page.locator(".app-wrapper.hideSidebar").waitFor();
  await page.getByRole("button", { name: "展开导航" }).first().click();
  await page.locator(".app-wrapper.openSidebar").waitFor();
  console.log("PASS 菜单折叠、展开及模板主题切换");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator(".app-wrapper.mobile.hideSidebar").waitFor();
  await page.getByRole("button", { name: "展开导航" }).click();
  await page.getByRole("navigation", { name: "主导航" }).getByRole("menuitem", { name: "工程概览" }).click();
  await page.locator(".app-wrapper.mobile.hideSidebar").waitFor();
  assert.deepEqual(errors, []);
  assert.deepEqual([...outside], []);
  console.log("PASS 移动端抽屉及选择后收起；浏览器无未处理异常和站外 HTTP 请求");
} finally {
  await browser.close();
}
