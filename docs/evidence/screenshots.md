# 历史浏览器截图索引

[2027-01-01 · L3-T06 第 4 步](inventory-baseline/README.md#第-4-步业务和交互修订稿)　业务与交互稿待评审。按 12 组岗位故事查本机静态原型截图、修正与复验，使用模拟数据，未做库存工程或现场验收。

[2026-12-31 · PLAT-AUTH-01 收尾验证](plat-auth-01/finish/README.md#页面与证据)　本人会话、范围、授权竞争与交接、办理记录。负责人已[批准两轮成果收口](../status.md#plat-auth-01)。截图来自本地合成身份的工程验证，未作人工验收。

[2026-12-31 · PLAT-AUTH-01 首轮验证](plat-auth-01/README.md#竞争故障和页面)　仓库授权、组织归属、商品和本人身份恢复。原批证据保留。

[2026-12-21 · F019-05 人工复核批注](../../.local/evidence/wp05/ux4-manual-20261221-01/scroll.png)　说明及筛选区随列表滚动。

[2026-12-20 · F019-03、F019-04、F020-01、F020-02 实测对照](f019-f020/README.md)按问题列出 W22 和整改后原件、分辨率及加载位置，含切回指定时丢勾的补图。新批次与原人工核验分开保存。

2026-12-13 从 `dev@d8ebf35` 工作树迁移 31 张截图，共 4,412,891 字节。下表以任务区分同名文件，列出的提交是截图入库来源。迁移前后逐件比对原始字节、大小和 SHA-256，全部一致。历史报告与当时的文件清单仍对应原验收批次，未重跑或变更验收结论。

表中路径相对于原目录 `docs/evidence/`，迁移后相对于本机 `.local/evidence/`。每个任务只迁入一组原件，未添加批次层。后续复验须另建批次。可在工程根执行 `shasum -a 256 .local/evidence/t04-r03/risk.png` 核对单件。

日常评审包与完整源码包均不含这些本地原件。按任务及文件名向保管人索取，经脱敏检查后单独交付。Git 不备份本地目录，验收负责人须另行备份重要原件并核验可恢复性。

## F019 S4 直接查询与停止恢复

2026-12-20　[实际流程与复用范围](f019-s4/browser.md)　·　[原图批次、相对路径和 SHA-256](f019-s4/web/screens.tsv)　·　[本机体验](f019-s4/practice.md)。本组路径从 `.local/evidence/wp05/` 起算，打开其中 `f019-s4-review-20261220-01/index.html` 查看复核选图。W10 人工反馈、W21 首败和 W22 复验分列。生成的设计示意不计为实测。

## ROLE-02 办理对象与当前目录

2026-12-20　[原版、a05、增量版及双向读取兼容](role02/README.md) · [截图索引](role02/screenshots.tsv)。与下方 A 版原批次分开登记。浏览器实际步骤使用合成身份，受控异常单独标明。仅本机查看，未作负责人验收。

## WP05-F019 独立专项

2026-12-20　[体验复核与操作对比](wp05-f019-a/README.md) · [各步批次、原件及摘要](wp05-f019-a/screenshots.tsv)。原件仅在本机 L3 的 `.local/evidence/wp05/` 目录。与 [review-04 的人工反馈](ux-r3/manual-results.md)分批，未经正式验收。

## T02

[验收记录](../status.md) · 2 张 · 入库提交 `0b4c3b9`

| 原相对路径 | 页面或场景 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| `t02/browser-down.png` | 失败截图 | 31258 | `676fc8b0bf7f0b6669b84286af7e25578d01661e8514361df0a91f852b9640db` |
| `t02/browser-up.png` | 成功截图 | 44164 | `15317563784441d843c70f7449e06e773d64d94ef920d9c59566f3d00b05a926` |

## T03

[验收记录](t03/README.md) · 2 张 · 入库提交 `3b670fd`

| 原相对路径 | 页面或场景 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| `t03/login.png` | 登录页 | 16068 | `1b29b69ff83eb9c7e284ccc29c312c7addcc1d56fc926bddc1cd1dfaaefaad94` |
| `t03/overview.png` | 受保护首页 | 54028 | `b9d5e6b2e9c8eea71bfc1802a5e2224ed718f43f9b47dc2a48654c7da3fa77bf` |

## T04

[验收记录](t04/web.md) · 8 张 · 入库提交 `f83e2a2`

| 原相对路径 | 页面或场景 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| `t04/admin-menu.png` | 管理员菜单 | 59920 | `29b6bb3d03992038359399c2a7e70ba7d04342bb8e5fcf5a42ebf9a2d6875ae7` |
| `t04/ordinary-users.png` | 普通用户菜单和按钮 | 50621 | `2ff83cbf3c92193763c5c0a0bd5c4bca0efc87d606b2b643d0630abb8a010d32` |
| `t04/permission-directory.png` | 权限目录 | 199583 | `ed6636f0ca5eda02ebbd2cc531f38c17021b53e2781ccccc360ab0d5b65eeaa7` |
| `t04/revoked-feedback.png` | 撤权后的页面 | 47811 | `41212cc95e2abc41acd4bb89e142846d90c51e65e4315b04d4beb65484498bfa` |
| `t04/role-permissions.png` | 角色权限 | 129637 | `893f26a1a633d802cdd6adb43e23994c7d1682c9f0a8e9333effef21aebb9dda` |
| `t04/roles.png` | 角色管理 | 71302 | `2247f43d6cc5f9cfb6583eb0fb270cf971fda38bdd7508ed8281d72a2bb38b0e` |
| `t04/user-roles.png` | 用户角色 | 94565 | `db5c1bb15f5ab9147b18fd59be1a245f3df1460b231e1c11f34f432f689402fd` |
| `t04/users.png` | 用户管理 | 57572 | `f9e53877c92c403f81c29063aa4a66b6fa72ab9b0cc03a71ce173183714a413c` |

## T04-R02

[验收记录](t04-r02/README.md) · 10 张 · 入库提交 `6176acd`

| 原相对路径 | 页面或场景 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| `t04-r02/additional.png` | 增加账户保护 | 262017 | `4ca85856ce25f085e6212a574240e54ed4f8c27cadcbfc2b5b36a23deef6d7c0` |
| `t04-r02/assigned.png` | 交接完成后的实际角色关系 | 106436 | `e040d1c9a8d6a022f8794bfe98bded1f16fd756054660a0cc68295dd1ed91fa8` |
| `t04-r02/conflict.png` | 冲突角色及停用状态 | 263751 | `db1349236f78cfff9de96d76fbb31a32879116b0671634a4d1611f11d2dd2c32` |
| `t04-r02/core.png` | 核心属性及只读原因 | 261884 | `94fa0522ed9427e35c2980e01ae41c2d7bc5388c85e700f79dee9bb3c2b461a7` |
| `t04-r02/delegation.png` | 取消允许分配 | 261667 | `e27f7a81783d9638e0074cae69a340b9fa64eaed73aaad706bbd8f4216785068` |
| `t04-r02/directory.png` | 目录三项属性 | 262950 | `c676f8c428e1431e72d2d789ce40495acc069d4ff2391b85e31c7c68edefa154` |
| `t04-r02/disabled.png` | 全局停用 | 262535 | `bc59642062500cae1d710368956ec9087da80a9d6c1afb0cbf89c8d1f5537832` |
| `t04-r02/hr.png` | 人事能操作的目标 | 76873 | `af448362a14ebb378c3e6baa21e5bfcc1aef38810b4d959b9d439720b5f8f8ba` |
| `t04-r02/it.png` | 运维可重置的目标 | 72452 | `84bdf89e9cadc8d22bbc1b53b4beea4a6d54b9e5b7885112cece85878196bf0e` |
| `t04-r02/profile.png` | 无头像地址的资料编辑 | 76632 | `ef23c56b913e941abdb9eb83bcdde4c1c3e0fa1cb346138940a00178e12e3c65` |

## T04-R03

[验收记录](t04-r03/README.md) · 9 张 · 入库提交 `d8ebf35`

| 原相对路径 | 页面或场景 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| `t04-r03/assigned.png` | 授权后角色 | 124783 | `073becfde91aca5028ad1ecf5026dda22fb44519d192315997ebf2bcced36957` |
| `t04-r03/batch.png` | 已有两人角色 | 190855 | `1fd8bd3cd976f90c7728a38ab6e1c19a19455f8879d15adf823b0fdf97c3b560` |
| `t04-r03/bound.png` | 绑定后权限 | 159525 | `555983e754414d7931698a06ee405f4a22f70340054ad5715196592c6defa36d` |
| `t04-r03/changed.png` | 清空并显示新人数 | 197429 | `0932e64ce93498b1d948a4ecc5fb0c027a1cd8720f4b56011992412f00659326` |
| `t04-r03/core.png` | 核心项无开关 | 261884 | `94fa0522ed9427e35c2980e01ae41c2d7bc5388c85e700f79dee9bb3c2b461a7` |
| `t04-r03/it.png` | IT 可管理普通目标，受保护目标无重置入口 | 88682 | `e3013c17ab76cd588e500824f0eb8f2b77fe5f85158c4ab1d88a54d8f0469c5c` |
| `t04-r03/restore.png` | 恢复确认 | 267662 | `3051c705f0a38b2cb06b0fa9c473ff6550408d6736c7c5b76cf395cc68cfe0df` |
| `t04-r03/risk.png` | 红色提示、账户、角色、敏感权限及勾选 | 158061 | `5007375f184941c0b8e323a05de9b9c1d797bb0f0c551042354c999a17df4076` |
| `t04-r03/text.png` | 文字确认 | 200284 | `25891e2a0e1748309a65cdbf2960cd963c2ca9faac2fdadc320c3103f3db5dff` |

## 历史浏览器复验

仅在复验相应历史批次时使用。核对当时修订、独立夹具和[浏览器证据归档要求](../../AGENTS.md#浏览器证据归档)。使用未占用的新批次，不覆盖历史目录。

| 任务 | 截图输出与目录创建 |
| --- | --- |
| [T03](t03/README.md)、[T04](t04/README.md) | 分别用 `T03_EVIDENCE`、`T04_EVIDENCE` 指向预建的独占空目录。 |
| [WP01](wp01/README.md#执行与复验) | `t05.py` 使用 `--dist`、`--batch`，批次名为非空且未使用的单段名称。末级目录由编排器创建，不得预建。 |
| [T04-R02](t04-r02/README.md)、[T04-R03](t04-r03/README.md) | `t04_r02.py` 使用 `--dist`、`--evidence`，指定非空且未使用的批次路径。末级目录由编排器创建，不得预建。 |
