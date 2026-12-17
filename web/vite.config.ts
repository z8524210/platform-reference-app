import { defineConfig, loadEnv } from "vite";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig(({ mode }) => {
  // 仅开发服务器读取代理目的地，浏览器始终请求当前来源下的 /api。
  const env = loadEnv(mode, process.cwd(), "L3_");
  const target = env.L3_API_PROXY_TARGET || "http://127.0.0.1:8080";
  return {
    plugins: [vue(), tailwindcss()],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target,
          configure(proxy) {
            // 转发已经失败，Vite 随后会把 req.url 用于错误诊断。只保留路径，避免记录检索原文。
            proxy.on("error", (_error, req) => {
              if (req.url) req.url = req.url.split("?", 1)[0];
            });
          }
        }
      }
    }
  };
});
