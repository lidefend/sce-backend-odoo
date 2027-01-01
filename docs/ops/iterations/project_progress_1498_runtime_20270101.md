# #1498 项目工作包维护与施工进度正式入口验收

## 身份与边界

- Branch: `audit/project-progress-1498-runtime-20270101`
- Base main: `c093cd6ab940515187fac1aa26dab5d67147d17f`
- Formal Product Layer: P4 runtime acceptance
- Layer Target: 当前 main 已合并的 P1 工作包维护与施工进度行为
- Environment: disposable `local.clean / sc_clean`
- Exclusions: P0-P3 产品代码、ACL/记录规则、持久 Demo 业务数据、生产部署

PR #1510 已将 #1498 的产品实现合并进 main。旧 PR #1509 因 `fix/*` 分支携带
运行时扩展且基线过期而失败；替代 Draft PR #1541 合并当前 main 后相对主线无产品
净差，因此二者不承载新的发布结果。本 run 直接对当前 main 补全安装态与正式浏览器证据。

## 验收结果

- `verify.product.fact_closure.orm`：PASS，1/1；原始日志
  `.runtime/progress-1498/product-fact-closure.log`。
- `verify.local.clean.project_progress_1498`：PASS；浏览器回执
  `.runtime/project-progress-1498/browser-r18/receipt.json`，原始日志
  `.runtime/progress-1498/project-progress-browser-r18.log`。
- served source revision：`c093cd6ab940515187fac1aa26dab5d67147d17f`。
- served frontend build SHA-256：
  `99ba79e9f1df97490d6ecf4acf210b65b134ca74800bfa004246eb14b80fe8e9`。
- 普通项目经理（user 9）从正式项目台账创建并重开工作包 id 3；
  项目 3、节点角色 `work_package`、创建人 9。
- 正式施工进度入口创建并保存进度 id 2；项目 3、工作包 3、工程量 2、
  累计完成比例 35、原生草稿保存；提交后重新打开为 `submitted`，状态和原值一致。
- 正式进度候选未出现同公司异项目工作包；异项目错挂新建由服务端以 HTTP 422
  `VALIDATION_ERROR` 拒绝且未落库。
- 已提交进度直接写 `state` 的请求被服务端拒绝（HTTP 400），记录保持 `submitted`。
- 只读项目角色对工作包的 create、write、unlink 均被拒绝。

## P4 验证与登记

- `verify.verification.lane_coverage`：77 tests PASS；新增人工 browser-acceptance
  目标已登记处置并同步冻结总数，不把它解释为自动发布门禁的功能证明。
- `verify.frontend.dev.incremental.unit`：401 tests PASS。
- `verify.ci.path_ownership.unit`：37 tests PASS。
- `verify.frontend.playwright_vendor_coupling.guard`：7 tests PASS。
- `verify.agent.ledger.unit`：18 tests PASS。

## 失败分类与结论

本批迭代中出现的登录夹具身份、口令路径、可见 DOM 定位、浏览器真实记录路由、
认证回放上下文、异步状态轮询、只读控件读取、恢复运行状态以及冻结基线计数问题，
均已定位并修正为 P4 验收工具或基线登记问题。未发现需要修改 P0-P3 产品运行码、
ACL、记录规则、公司范围或前端业务判断的缺陷。

剩余动作仅是提交并受管发布本 P4 验收工具和记录，关闭已被替代的 #1509/#1541，
再向 #1498 提供当前 main 的最终证据；不修改或部署生产环境。
