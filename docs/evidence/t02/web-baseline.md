# T02 前端模板及独立构建记录

2026-12-04，L3 实施起点为 `dev` 分支 `6f3bad54e44ec07f6ed239ac8a51f47c9cb1822f`，开工时 `web/` 尚未建立。TD04 选用官方非国际化精简版。已验证从空目录安装、自身类型检查和测试、独立生产构建、模板交互及依赖已知公告。浏览器到真实运行后端的故障与恢复见 T02 主验收记录。

## 官方来源与复用

官方 `main` 在本轮读取时为 `f0ff132561ab684bb78379239adf29f9a38ac7f1`，`package.json` 版本 6.2.0，中文 README 明确为非国际化版。上游 tar.gz 的 SHA-256 为 `786c5dd3d7d9155abd2e8c9e50b090a5ebbda5621a67144b3b8849cff295c8d6`。原样保留的模板 MIT 许可文件 SHA-256 为 `595d3c8dc79997d191374bde6fbfa251923441ebefcd42151947d8b2a2407f2d`。[官方固定修订](https://github.com/pure-admin/pure-admin-thin/tree/f0ff132561ab684bb78379239adf29f9a38ac7f1) · [原始 MIT 许可](https://github.com/pure-admin/pure-admin-thin/blob/f0ff132561ab684bb78379239adf29f9a38ac7f1/LICENSE)

| 范围 | 实际复用和适配 |
| --- | --- |
| 布局、菜单、主题 | 沿用 `layout/index.vue` 的响应式侧栏、遮罩、固定头部和内容区编排，`NavVertical` 从本地 Vue Router 记录选择可见菜单。复用 SidebarLogo、折叠按钮、主题 hook、纵向布局样式。上游 Pinia 安装、app/settings/epTheme Store、响应式布局存储、theme/reset/transition/Tailwind 样式保持原样。 |
| 标签、路由与错误页 | `useTag`、`multiTags` 和 `lay-tag/index.vue` 保留实际标签集合、已打开标签切换、关闭、重载、滚动与上下文菜单，原样保留 TagChrome 和 redirect 组件。Vue Router 使用本地静态组件表，固定概览，未知路径进入模板 404。有独立浏览器开关标签的实测。404 使用上游插图，补齐独立 SVG 资源需要的命名空间。 |
| 概览、表单与表格 | 状态来自同源 Axios GET。沿用模板接入的 Element Plus 表单筛选真实字段，`@pureadmin/table` 渲染响应数据，`el-skeleton`/按钮/告警分别表示加载、手动重试和失败。页面显示“HTTP 接口状态”、应用名称、接口报告的状态及服务端返回的 traceId。 |
| 请求与应用边界 | 上游 Axios 实例适配为 `src/utils/http/index.ts` 的同源实例，保留 10 秒超时和完整 HTTP 信息。平台成功码使用字符串 `"0"`。先判 HTTP，再判业务码和 DTO，优先使用响应体 `traceId`，可回退到响应头 `X-Request-Id`。进入页面时读取，离开时取消，重试限此 GET。 |
| 裁剪 | 移除模板演示登录、用户与权限 Store、Token 刷新、模拟 API、动态后端路由、在线图标、CDN、iframe、假消息和演示业务。图标、404 与中文页面资源随应用提供。保留浏览器中的界面偏好，T02 公开概览没有身份凭据或管理员菜单。 |

主要模板文件逐行比对中，`layout/index.vue` 有 221 行与上游原文一致（上游 235 行），`lay-tag/index.vue` 为 594/690，`useTag.ts` 为 237/252，`multiTags.ts` 为 131/138。统计按同一文件中保持顺序的相同文本行计算。复核实际来源可执行：

```sh
git ls-remote --symref https://github.com/pure-admin/pure-admin-thin.git HEAD refs/heads/main
revision=f0ff132561ab684bb78379239adf29f9a38ac7f1
upstream_dir=$(mktemp -d)
curl -fLsS "https://codeload.github.com/pure-admin/pure-admin-thin/tar.gz/$revision" -o "$upstream_dir/upstream.tar.gz"
shasum -a 256 "$upstream_dir/upstream.tar.gz"
tar -xzf "$upstream_dir/upstream.tar.gz" --strip-components=1 -C "$upstream_dir"
cmp "$upstream_dir/LICENSE" public/LICENSE-pure-admin.txt
diff -u "$upstream_dir/src/layout/components/lay-tag/index.vue" src/layout/components/lay-tag/index.vue
```

## 依赖、兼容与许可

模板声明的 Node 范围含 `>=22.13.0`，pnpm 范围为 `>=9`。本工程 `.nvmrc` 固定 Node 22.16.0 LTS，`packageManager` 与 `engines.pnpm` 固定 pnpm 10.20.0，`.npmrc` 启用 engine-strict。Vite 7.3.8 声明支持 Node 22.12 及以上。最终锁 SHA-256 为 `cf5f6a8c34a0661490f7ba37e26f7d77a1c87ae51f70c9ef03df4faca5a429e8`。修复安全公告后维持模板库的同主版本，并在此包组合上复测。

| 直接生产依赖 | 固定版本与用途 |
| --- | --- |
| Vue、Vue Router、Pinia | 3.5.47、4.6.3、3.0.3。应用渲染、受控路由、标签和界面状态。 |
| Element Plus、Element Plus Icons Vue | 2.11.5、2.3.2。表单、导航、告警与离线图标。 |
| @pureadmin/table、@pureadmin/utils | 3.3.0、2.6.2。上游表格、布局、主题和标签的配套实现。 |
| @vueuse/core、responsive-storage | 14.0.0、2.2.0。模板交互和布局偏好。 |
| Axios | 1.22.0。真实同源 HTTP、超时、取消和响应头。 |

上述直接生产包声明 MIT。完整生产解析还包括 BSD、ISC、Apache-2.0 等许可。随产物保留模板原文、依赖的版权及许可文字；个别 npm 包的许可只在 README 或上游仓库提供，已按实际来源补齐。lodash-unified 1.0.3 的浏览器入口是一条 lodash-es 再导出，其 npm 包声明 MIT，保留作者信息与 lodash-es 原许可。前端依赖及维护工作归 L3。核对时使用了安装目录内的 package.json、随包许可/README、Element Plus 官方源码固定修订及 Vue Devtools 6.6.4 标签。[随包模板许可](../../../web/public/LICENSE-pure-admin.txt) · [依赖声明](../../../web/public/THIRD-PARTY-NOTICES.txt) · [Element Plus 许可来源](https://github.com/element-plus/element-plus/blob/4f328f021ac9d0180de7389a10cc2dea15a9770a/LICENSE) · [Vue Devtools 许可来源](https://github.com/vuejs/devtools-v6/blob/v6.6.4/LICENSE)

首次裁剪得到的生产锁审计报告 21 高、25 中、1 低，包含开发构建链的完整锁为 30 高、34 中、2 低。逐项核对受影响链后，Vue 3.5.22 → 3.5.47（同版 SSR 包随 Vue 更新）、Axios 1.12.2 → 1.22.0、Vite 7.1.12 → 7.3.8。安全修复连带更新 PostCSS、nanoid、Rollup、form-data 和 follow-redirects。对仍命中的 Lodash 两个包、picomatch 两个主版本、immutable、source-map-js 和 YAML 采用限定主版本的 pnpm override；YAML 在当前最终图中为 Vite 可选 peer。间接依赖随上述包按 npm 元数据重新解析。最终 npm 官方审计生产 94 项、全图 232 项，严重、高、中、低已知公告均为 0。结论对应 2026-12-04 的官方公告库和本锁文件。[前后审计摘要](web-audit.json)

## 构建与浏览器验证

在 `web/` 及独立临时目录使用 Node v22.16.0、Corepack 0.32.0 和 pnpm 10.20.0（macOS arm64）。联网安装以 npm 官方 registry 为源并使用隔离 store。再将最终输入复制到没有 node_modules 的目录，使用同一已验证 store 执行 `install --frozen-lockfile --offline`，安装 148 个本机适用包。空目录与原工作目录生成的 15 个 dist 文件逐个比对，全部相同。前端包及 dist 均不依赖平台源码或 Maven 构建。

```sh
node --version
corepack pnpm --version
corepack pnpm install --frozen-lockfile
corepack pnpm audit --prod --audit-level low --json
corepack pnpm audit --audit-level low --json
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
corepack pnpm licenses list --prod --json
corepack pnpm dev
```

- **类型与契约**　两次 `vue-tsc --noEmit` 分别覆盖整个模板工程及严格配置下的 L3 请求、响应、状态页和 Vite 配置。5 项 Node 测试通过，涵盖成功、字符串业务错误、HTTP 拒绝、非 JSON/异常 DTO、断网、超时和头/体 traceId。Node 22.16 的原生 TS 类型擦除会给出实验特性提示。
- **生产构建**　Vite 7.3.8 完成 1,551 个模块转换。主 JS 压缩后 511.36 kB，gzip 178.70 kB，超过 Vite 的默认 500 kB 提示阈值。保留该提示与构建输出。静态文件及两份许可均进入产物。[构建输出与产物 SHA-256](web-build.txt)
- **本机开发入口**　`http://127.0.0.1:5173/` 进入工程概览。Vite 默认将同源 `/api` 转发至 `http://127.0.0.1:8080`，保留原路径。验证环境可用 `L3_API_PROXY_TARGET` 覆盖开发代理目的地，浏览器持续使用同源相对地址。端口被占用时启动失败并提示占用。
- **真实标签与布局**　最终候选使用 Chrome 独立临时会话，在 1366×900 与 390×844 视口验证未知路径、真实标签往返、关闭后回到固定标签、重载触发同源 GET、主题切换、桌面折叠及移动侧栏。断言浏览器无未处理异常、无站外 HTTP 请求。为避免与主联调占用同一端口，本项通过 `corepack pnpm dev --port 15173` 启动，运行结束后停止。可用下方命令在具备 Playwright 的验收机复验；如使用机器已有的 Chrome，可通过 `BROWSER_EXECUTABLE` 指定可执行文件，`PLAYWRIGHT_MODULE` 可指向已安装模块的 `index.mjs`。[布局检查脚本](web-layout-check.mjs)

```sh
WEB_ORIGIN=http://127.0.0.1:15173 node ../docs/evidence/t02/web-layout-check.mjs
```
