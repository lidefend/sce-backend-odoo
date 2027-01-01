# #1500 / #1504 施工进度草稿保存与项目汇总闭环

## 身份与边界

- Branch: `audit/project-progress-1500-1504-20270101`
- Base main: `563808b1bcb3cea28b42dbc7cb431f9382afd84d`
- Formal Product Layer: P4 runtime acceptance
- Environment: disposable `local.clean / sc_clean`
- Exclusions: P0-P3 产品运行码、ACL/记录规则、持久 Demo 业务数据、生产部署

## 已有产品事实

- #1500 已由提交 `52664bd9e` 修复：`project.progress.entry.state` 由原生模型字段
  声明 `readonly=True`，API 新建不再把模型草稿默认值误判为显式状态写入。
- #1504 已在 `project.project._compute_cost_control_stats` 中对单一进度分组使用
  `lazy=False`；P1 安装态业务回归覆盖零条、单条、多项目与跨公司范围。
- 两项修复已由 PR #1510 合入，当前 main 相对 #1544 正式运行态验收源码的产品路径零差异。

## 本批验证目标

扩展现有正式浏览器验收入口：普通项目经理提交进度并重开后，以认证 Intent 读取
项目 `progress_entry_count` 与 `progress_rate_latest`，并与直接从进度记录计算的
条数和最高比例逐项对账；夹具最终回读再做独立核对。

## 验收结果

- `verify.product.fact_closure.orm`：PASS，1/1。
- `verify.local.clean.project_progress_1498`：PASS；源码
  `563808b1bcb3cea28b42dbc7cb431f9382afd84d`，前端构建
  `8d4d2a70a0e0457b712c0d9d5380d2b49b2bd3ce2914f3852c97afb816614d2f`，
  回执 `.runtime/project-progress-1500-1504/browser-r2/receipt.json`。
- 普通项目经理从正式施工进度入口新建并保存进度 id 6，未显式提交 `state`；
  原生状态为草稿，正式提交并重开后为 `submitted`，工程量 2、比例 35。
- 项目 3 的 `progress_entry_count=3`、`progress_rate_latest=35`，与同项目进度
  记录直接计算的 3 条和最高 35 逐项一致。
- 正式候选未出现同项目外工作包；跨项目新建以 HTTP 422 拒绝；只读角色不能维护
  工作包；最终夹具回读一致。
- `verify.product.project_center.wave1.guard`：4 tests PASS。
- `verify.frontend.dev.incremental.unit`：401 tests PASS。
- `verify.frontend.playwright_vendor_coupling.guard`：7 tests PASS。
- `verify.agent.ledger.unit`：18 tests PASS。

未修改 P0-P3 产品运行码、ACL、记录规则、前端业务逻辑或持久业务数据库。
