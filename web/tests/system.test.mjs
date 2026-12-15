import { test } from "node:test";
import assert from "node:assert/strict";
import { readResponse, readNetworkError } from "../src/api/system.ts";

const response = {
  code: "0", message: "success", data: { application: "platform-reference-app", status: "UP" }, traceId: "body-id"
};
test("成功保留真实状态，头体编号不同保留冲突事实", () => {
  assert.deepEqual(readResponse(200, response, "header-id"), {
    kind: "success", data: response.data, traceId: "编号不一致，响应头 header-id，响应体 body-id"
  });
});
test("HTTP 200 的字符串业务错误可操作，缺失体追踪时读取 X-Request-Id", () => {
  const error = readResponse(200, { code: "CORE_CONFLICT", message: "状态冲突", data: null }, "header-id");
  assert.equal(error.kind, "business");
  assert.match(error.message, /核对服务配置/);
  assert.doesNotMatch(error.message, /CORE_CONFLICT|状态冲突/);
  assert.equal(error.traceId, "header-id");
});
test("HTTP 错误优先；读取平台公开消息，屏蔽未知代理响应原文", () => {
  const unexpected = readResponse(503, { ...response, code: "CORE_UNAVAILABLE", message: "代理内部消息" });
  assert.equal(unexpected.kind, "http");
  assert.match(unexpected.message, /查询服务异常/);
  assert.doesNotMatch(unexpected.message, /CORE_UNAVAILABLE|代理内部消息/);
  const error = readResponse(502, "<html>private proxy details</html>", "proxy-id");
  assert.equal(error.kind, "http");
  assert.doesNotMatch(error.message, /private proxy details/);
  assert.equal(error.traceId, "proxy-id");
});
test("缺字段及数字业务码不能认作成功", () => {
  for (const body of [null, "<html>", { ...response, code: 0 }, { ...response, data: null }, { ...response, data: { status: "UP" } }]) {
    assert.equal(readResponse(200, body, undefined).kind, "protocol");
  }
});
test("断网和超时返回可重试提示，均不虚构追踪标识", () => {
  assert.match(readNetworkError("ERR_NETWORK").message, /网络/);
  assert.match(readNetworkError("ECONNABORTED").message, /超时/);
  assert.equal(readNetworkError().traceId, null);
});
