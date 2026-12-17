// 从 web 目录运行。仅使用一次性回环地址，验证代理真实失败时 Vite 的默认日志路径。
import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import { createLogger, preview } from "vite";

const loopback = "127.0.0.1";
const marker = crypto.randomUUID();
let received = false;
const upstream = createServer((req, res) => {
  received = new URL(req.url, "http://localhost").searchParams.get("keyword") === marker;
  res.destroy();
});
upstream.listen(0, loopback);
await once(upstream, "listening");
let app;
try {
  process.env.L3_API_PROXY_TARGET = "http://" + loopback + ":" + upstream.address().port;
  const errors = [];
  const logger = createLogger("error");
  logger.error = text => errors.push(text);
  app = await preview({ customLogger: logger, preview: { host: loopback, port: 0, strictPort: true } });
  const base = "http://" + loopback + ":" + app.httpServer.address().port;
  const path = "/api/admin/user-directory";
  const response = await fetch(base + path + "?keyword=" + marker + "&pageSize=20");
  assert.equal(response.status, 500);
  assert.ok(received, "代理必须原样转交参数");
  assert.ok(errors.some(line => line.includes(path)), "保留失败接口供诊断");
  assert.ok(errors.every(line => !line.includes(marker) && !line.includes("keyword=") && !line.includes("pageSize=")),
    "代理诊断不得记录查询参数");
  console.log("PASS A15 预览代理转发完整，回环异常返回 500，诊断保留接口，不含查询串及合成标记");
} finally {
  await app?.close();
  upstream.close();
}
