# #1489 合并后受管环境项目创建验收

## 身份与边界

- Branch: `audit/custom-frontend-1489-runtime-20270101`
- Merged main baseline: `daf917f31d278f9fff055ae1515e987e8a59065e`
- Formal Product Layer: P4 ops delivery tool
- Layer Target: 合并主线产物在既有 `sc-local-clean` 环境的装载身份与正式项目创建旅程
- Database role: isolated rehearsal database `sc_clean`
- Compose project: `sc-local-clean`
- 排除：产品代码修改、ACL/record rule 放宽、registry cache 广播、绕过正式产品链的手工数据空间授权赋值、数据库重建或清空、无关验收缺口

## 已确认事实

- PR #1535 的产品修复已 squash 合并为 `daf917f31d278f9fff055ae1515e987e8a59065e`，本地与 `origin/main` 一致。
- 既有 `sc-local-clean` 当前挂载的是另一专题工作树，而不是合并后的主线；切换前必须保留
  `sc_clean` 数据库和固定卷，只更换受管服务使用的源码与静态产物。
- 2027-01-01 的只读健康检查曾报告 `sc_clean` 有 1 条业务记录且前端 `/` 返回 404；在确认
  实际挂载、源码与静态产物身份前，不把该状态归因为合并候选产品缺陷。

## 当前断点

运行记录已登记。服务已在不重建数据库的前提下重绑到合并主线源码和前端：

- `SC_SOURCE_REVISION=daf917f31d278f9fff055ae1515e987e8a59065e`
- frontend build SHA256=`c06854ab86eccabd80b0d7e3f9d9055e6b69bb7e5c884738bb6c025eaaac797e`
- project=`sc-local-clean`，database=`sc_clean`，dbfilter=`^sc_clean$`
- 固定卷 `sc_local_clean_db_data`、`sc_local_clean_redis_data`、
  `sc_local_clean_odoo_data` 未重建或清空

`local.clean.health` 装载前只读结果：

- `clean_business_counts` 为 `1,0,0,0`（既存样本，仍保留）
- `frontend_http` 为 404

装载后同一入口只报告既存的 `clean_business_counts=1,0,0,0`，不再报告 `frontend_http`
失败；`local.clean.entry_identity.verify` 回读 alias=`clean`、database=`sc_clean`、
lifecycle=`active`。新增的受管浏览器入口回读 `/api/runtime-version`，上述源码 SHA、
前端构建 SHA256 和数据库身份全部匹配。

## 首个有效阻断

验收工具新增 `verify.local.clean.project_create_1489`，只允许该 clean profile 和显式写入
确认，并以普通账号 `fixture_role_project_manager` 登录。两次可诊断尝试均停在登录前：

1. 使用当前 `.env.local.clean` 中 `SC_ACCEPTANCE_FIXTURE_PASSWORD`：登录请求 HTTP 401，
   `AUTH_REQUIRED`。
2. 使用 `make/dev.mk` 声明的固定默认 `scdevpass`：仍为 HTTP 401，`AUTH_REQUIRED`。

最初据 2026-12-25 的 clean finance fixture 回执假设该账号仍是 uid 10；env 文件在
2026-12-30 被修改，两组测试凭据均不能登录。两次失败均在登录页，未进入立项表单，
`project.project create` 请求数为 0，因此不能归因为产品缺陷，也没有新增业务记录。
后续 UID 身份回读进一步证明该 fixture 账号已经不存在，详见下一节。

装载与浏览器日志：

- `.runtime/project-create-1489/local-clean-frontend-daf.log`
- `.runtime/project-create-1489/local-clean-up-daf.log`
- `.runtime/project-create-1489/local-clean-health-after-up.log`
- `.runtime/project-create-1489/local-clean-entry-identity-after-up.log`
- `.runtime/project-create-1489/project-create-runtime-r3.log`

保留的失败回执：

- `.runtime/project-create-1489/browser-r2-login-401/receipt.json`
- `.runtime/project-create-1489/browser-r3-login-401/receipt.json`

## 授权尝试与目标漂移（历史）

所有者已明确授权“重置 `sc_clean` 项目负责人测试密码”，授权范围固定为
`sc-local-clean / sc_clean`、UID 10、登录名 `fixture_role_project_manager`，
仅备份和重置密码哈希，不改变角色、公司、数据空间、ACL、规则或业务数据。

执行时该目标已发生身份漂移，入口在写前 fail-closed：

1. 第一次受管准备通过 `res.users` ORM 读取 UID 10，因 `sc_clean` 缺少当前主线源码
   声明的 `res_users.sc_tenant_owner_company_authority` 列而报 `UndefinedColumn`。
   未生成备份，未写密码。
2. 为避免扩大为模块升级，准备逻辑收窄为纯 SQL 后，发现 UID 10 当前登录名是
   `role-uat-1497-r1-partner-manager`，`fixture_role_project_manager` 在此库中不存在。
3. 只读角色回读确认 UID 10 的直接角色是“客商资料管理员”，不是默认项目经理；
   它不具备本次验收所需的普通项目经理角色。

授权恢复的写前检查日志：

- `.runtime/project-create-1489/project-create-runtime-r4-authorized-reset.log`
- `.runtime/project-create-1489/project-create-runtime-r5-authorized-reset.log`
- `.runtime/project-create-1489/project-create-runtime-r6-identity-check.log`
- `.runtime/project-create-1489/project-create-runtime-r7-role-readback.log`

本轮没有生成正式凭据备份文件，没有修改任何密码或角色，也没有发出项目创建请求。
失败尝试留下的四份 `.uid-10-backup.*` 临时原始输出已精确删除；失效的 UID 10 重置
入口也从验证脚本移除，避免后续误写。

## 授权后的最终执行

所有者明确指示：`sc_clean` 是一次性隔离库，无需备份，直接执行。随后按该授权完成：

1. 经 `local.clean.upgrade MODULE=smart_core` 执行受管升级。Odoo 按依赖闭包加载
   77 个模块，补齐 `res_users.sc_tenant_owner_company_authority` 等当前主线 schema；
   未建库、未清库、未备份，原有项目样本保留。
2. 仅创建验收账号 `fixture_role_project_manager_1489`（UID 12），公司固定为
   UID 1 对应公司，分配 `base.group_user` 与默认
   `smart_construction_core.group_sc_role_project_manager`。未修改既有账号。
3. 运行态确认数据空间身份是显式授权事实：未登记前，已发布入口和启用的创建按钮
   正常出现，但 create 返回 403。调用既有
   `enroll_data_space_identities(purpose="test")` 后，UID 12 进入正式非客户数据域；
   该登记不广播 registry cache，也未重启 Odoo。
4. 在同一运行中的 HTTP worker 上，登记后的首个 `project.project create` 返回
   HTTP 200。该成功不是靠缓存广播，直接证明 #1489 的规则缓存键修复有效。

最终受管浏览器旅程（`r12`）结果：

- 普通项目经理登录 UID 12；正式发布入口为
  `smart_construction_core.menu_sc_project_initiation`，action=808、menu=379。
- 契约有效 render profile=`create`，“创建项目”按钮可见且启用。
- 创建前同名项目数为 0；首个 create HTTP 200，记录 ID=7，trace
  `ee90257a-c69b-4aab-ba94-b3424ffd9cd1`。
- API 权威回读：
  - title=`#1489 主线验收项目 1798741865256`
  - company=`[1, 本地练习公司]`
  - manager=`[12, 验收项目负责人 1489]`
  - lifecycle_state=`draft`，sc_approval_state=`draft`，stage=`[5, 筹备中]`
- 从正式“项目台账”入口搜索并重新打开记录 ID=7：标题与负责人一致，URL 为
  `/t/clean/p/entry.smart_construction_core.menu_sc_project_project?...&record_id=7`。
- 浏览器 Chromium 147.0.7727.15，视口 1440×1000，locale=`zh-CN`。
- 无失败 Intent、无 console/page 错误；保存三张截图。
- 服务 `/api/runtime-version` 绑定：
  - source revision=`daf917f31d278f9fff055ae1515e987e8a59065e`
  - frontend build SHA256=`c06854ab86eccabd80b0d7e3f9d9055e6b69bb7e5c884738bb6c025eaaac797e`
  - database=`sc_clean`

为区分验证工具缺陷与产品结果，最终成功前共处理三类 P4 问题：手工伪造第二次
`system.init`（409 `CONTRACT_VERSION_UNSUPPORTED`）、错误要求场景记录跳转到
`/f/...`（实际为 `/p/...?...&record_id=...`）、以及同一条 create trace 被重复记账。
这些修复只改变验收入口，不改变产品源码。r10 在记录 ID=5 时已取得首个 create 200；
r11 在 ID=6 时已完成全部业务回读和台账重开；r12 在 ID=7 时取得最终完整 PASS。

最终证据：

- `.runtime/project-create-1489/browser/receipt.json`
- `.runtime/project-create-1489/browser/screenshots/01-intake-ready.png`
- `.runtime/project-create-1489/browser/screenshots/02-created.png`
- `.runtime/project-create-1489/browser/screenshots/03-ledger-reopened.png`
- `.runtime/project-create-1489/project-create-runtime-r12-final.log`
- `.runtime/project-create-1489/local-clean-upgrade-smart-core-daf.log`
- `.runtime/project-create-1489/project-create-runtime-r10-enroll-no-signal.log`
- `.runtime/agent-runs/CUSTOM-FRONTEND-1489-RUNTIME-ACCEPTANCE-20270101/project_create_runtime.json`

## 收口状态

- 批次验收完成：P4 验收入口、覆盖登记、证据与 run 记录已形成。
- 主线集成完成：产品修复 PR #1535 已合并为 `daf917f31d278f9fff055ae1515e987e8a59065e`。
- 本地运行态验收完成：#1489 的普通项目经理项目创建与台账重开在本轮目标环境通过。
- 不代表生产部署或整体产品交付；本结果仅关闭 #1489 的合并后运行态验收范围。
