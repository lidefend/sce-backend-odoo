# 自定义前端系统收敛专题重启记录

## 身份与边界

- Branch: `feature/custom-frontend-system-convergence-20261231`
- Baseline: `f9c975a902e39a948e7d0728b0a9d05975cdf7f2`
- Formal Product Layer: P4 ops delivery tool
- Layer Target: 自定义前端系统收敛专题的现状基线、阶段控制与下一批次决策
- Module: `docs/planning/custom-frontend-integration`
- 排除：产品运行码、契约、ACL、数据库、运行态、发布与部署

## 重启原因

专题目录最后一条实现记录停在 G7.4-B（PR #445）。当前 `main` 已继续演进到
`f9c975a9`，但总控 README、G1 能力清单和 G6/G7 状态文字仍保留历史“进行中”
或“未批准”表述。此记录用于把专题恢复到当前可执行状态，不把旧实现记录重复
执行成新的交付。

## 基线守卫

- `make verify.frontend.systemic.convergence.guard`：在基线 `f9c975a9` PASS；
  文本、内联样式、split、富文本和控制台五类门禁仍成立。
- `make verify.g1.acceptance.baseline`：在基线 `f9c975a9` PASS；三份验收
  环境资产指纹可复现，基线证据仍绑定 `386bc0f61668`。

## 对账结果

### 十专题当前状态

1. **Design System**：Token 单点源、`Sc*` 组件、TDesign 桥接和系统性静态
   门禁仍在主线；本批不增加组件抽象。
2. **Theme**：亮/暗/系统模式、产品 profile 和 manual preference 已落地；
   品牌权威仍属于 P2/P3，未新增平行 `ui.theme` 运行事实。
3. **BOQ**：导入预检、层级工作表、数量行内修改、数据域页签、XLSX 导出与
   危险导入都有当前源码与契约，不应按历史 G1 快照判定为“未实现”。
4. **Excel**：当前是 BOQ 专用导入/导出与受管文件链；没有通用 Excel 平台
   引擎，也没有因此恢复 SheetJS。
5. **Gantt**：ADR-003 维持本期否决；当前只有原生 gantt 视图的可读记录
   降级，不宣称时间轴、依赖、拖拽或 500 任务能力。
6. **PDF**：当前 PDF 由 Odoo 原生 QWeb Report 承担，正式报表动作经契约投影，
   预览/下载/页面打印共用授权边界。ADR-005 的 WeasyPrint/job 方案未采用，
   不能按旧计划另建 PDF 引擎。
7. **Editor**：项目概况受限富文本编辑、服务端净化和摘要基线已落地；不是
   通用页面编辑器。
8. **Chart/ECharts**：`echarts@6.1.0` 精确锁版并位于懒加载 chunk；注册表、
   数据 intent、四态组件和既有单位检查都在当前主线。
9. **Mobile**：正式 Web 继续复用同一 Contract V2、路由和 renderer；
   `mobile-harmony-shell` 的存在不构成第二页面或第二事实源。
10. **Menu Governance**：M0-M4 已有收口记录与机器清单，后续只做增量治理。

### 文档结论

- G1 与 G4/G5/G6/G7 均是特定基线的历史证据，不能把其中“待推进”文字
  直接当当前任务池。
- 当前状态统一回收到 `README.md`，避免每个专题再维护一份独立状态表。
- 当前主线有 3 个直接相关的开放产品流程：#1489 创建能力与原生规则/缓存
  生效链分歧、#1495 材料进场复选采购单的到场/合格量误预填、#1358 角色配置
  与后续真实办理验收。它们均未被本批标记为关闭。
- 首个下一批选择 #1489：它直接证明 Contract V2 能力和实际执行权威不一致，
  且需要同时核对正式开户/用途身份登记到 HTTP 权限生效的交付链与拒绝后的
  草稿恢复；这是系统职责，而不只是局部文案问题。

### 当前下一步

为该专题建立独立 P0/P1 实施批次，围绕 #1489 对账：

1. 同一普通项目经理创建请求在正式开户、用途身份登记、原生 record rule 与
   HTTP worker registry/default cache 间的事实传播；
2. 不降低原生 ACL/record rule 的合规创建路径与精确失效机制；
3. Contract V2 能力声明与真实执行结果一致，拒绝时保留草稿并提供可恢复反馈。

本文件所在 P4 批次到上述决策边界为止，不直接修改产品运行码。

## 验证

- `make verify.frontend.systemic.convergence.guard`：基线 `f9c975a9` PASS。
- `make verify.g1.acceptance.baseline`：基线 `f9c975a9` PASS。
- `make verify.docs.links`：本候选 PASS，6 tests；原始日志由同 run receipt 绑定。
- `make verify.agent.ledger.unit`：本候选 PASS，18 tests，goals=882、
  runs=867、pinned_residuals=2、open_run_allowlist=2；原始日志由同 run
  receipt 绑定。

本批只修改 P4 计划、现状记录和 `.agent` 运行数据，没有修改产品运行码、
契约、ACL、数据库、服务或部署。远端 PR 检查、主线合并与产品交付均未发生，
不得由本地回执推定。

## 下一项精确动作

本批已形成通过本地检查的 P4 文档候选。下一步由所有者选择：需要交付时按精确
HEAD 进入受管 PR CI；继续产品恢复时另行启动 #1489 的 P0/P1 事实与执行一致性
批次。当前 run 不自动发布，也不越层修复产品。
