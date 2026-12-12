# 前端呈现表达专题启动记录 v1

日期：2026-12-12

## 批次边界

- 批次：`FE-PRESENTATION-00`
- Goal：`FRONTEND-PRESENTATION-RULES-01-20261212`
- Formal Product Layer：P0 通用前端呈现治理
- Layer Target：契约呈现表达规则、责任边界与收敛计划
- Module：`docs/architecture`、`.agent`、现有文档治理入口
- Standard vs User-Specific：平台通用标准
- Why Here：当前问题首先是指南、责任表和验证口径未统一，不是某个页面组件缺少局部实现
- Why Not Elsewhere：本轮不修改 Contract V2、Odoo 业务事实、行业配置或数据库
- Blast Radius：仅新增治理规范、run/goal 记录和现有规范链接，不改变运行时产品行为

## 唯一目标

建立前端呈现收敛专题的正式规则基线，并冻结后续批次边界。

## 不做

- 不重画页面，不修改 Vue/TS 产品代码；
- 不修改 Contract V2 schema、后端行为、ACL、Record Rule、菜单、动作或数据库；
- 不修复当前渲染清单和行业审计中的产品缺口；
- 不实施标题身份投影协议；
- 不部署、不热修、不创建或重建运行环境。

## 启动盘点

基线：

- baseline：`64fcbfb4169bab8db0340364bfc003712cc27f8f`
- branch：`feature/frontend-presentation-convergence-20261212`
- starting worktree：clean

已成立：

- `system.init` 提供导航/启动事实，`ui.contract.v2` 提供产品页面事实；
- Contract V2 表达权威矩阵：16 个根域、447 个字段、0 个未分类；
- 契约依据台账：48 个绑定、9 个机制豁免、0 个未闭合缺陷；
- 字段值、表单、动作、集合 renderer、声明区域和页面身份已有统一消费入口。

启动时门禁观察：

1. `verify.frontend.business_semantics.unit` 的业务值行为断言通过，但静态守卫仍按旧单条件源码形状匹配，属验证工具漂移。
2. 当前渲染清单重建为 196 个表面，其中 `BatchFailureResult.vue` 和
   `RelationSearchControlsPanel.vue` 为未归属 P0 缺口；签入清单仍为旧结果。
3. 共享表面守卫在 `api/myWork.ts` 报两处模型比较，实际是动作与工作项目标身份核对及 route authority 查找，需要将“身份校验”与“业务分支”分开判定。
4. 行业无关性强制审计有 105 条命中，包含代码条件、代码标识、字符串和文档；必须先按 P0/P1/P3 与语义角色分层，再逐项裁决。
5. 标题身份投影仍为设计方案，未形成运行时协议。

完整规则见 `docs/architecture/frontend_presentation_expression_v1.md`。

## 计划

### Step 1

操作：新增前端呈现表达总体规范。

完成判据：

- 明确四层权责、状态词表、表达域责任表和禁止项；
- 与现有原生视图、契约运行时、布局、动作 renderer 和区域规范一致；
- 文档不声明尚未实现的能力。

### Step 2

操作：登记 goal/run 和当前批次记录。

完成判据：

- run 使用 schema v2；
- 声明本地、远端、发布三层责任；
- 当前 red 项按产品、工具、载体和未完成能力分类；
- `next_exact_step` 指向下一独立批次。

### Step 3

操作：执行文档治理验证。

完成判据：

- 文档链接、契约同步和治理检查非零通过；
- diff 仅包含本批次声明范围；
- 不因文档变化触发无关 ORM、浏览器矩阵或发布车道。

## 验证结果

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.docs.inventory` | PASS | 文档清单生成成功，`docs_markdown_count=2974` |
| `verify.docs.links` | PASS | 5 个测试，非零通过 |
| `verify.docs.temp_guard` | PASS | 临时文档守卫通过 |
| `verify.docs.product_boundary` | PASS | 7 个测试，13 个模块和 5 个产品层边界通过 |
| `verify.frontend.contract_basis.enforce` | PASS | 8 个测试；48 个绑定、9 个豁免、0 个未闭合缺陷 |
| `verify.docs.all` | FAIL | 前置 `verify.identity.architecture.audit.unit` 固定使用 2026-11-23 基线，在当前 main 上把全部后续产品源码判为变化；已按 `PIT-017` 记录，不修产品语义换绿 |
| `verify.native_scene.inventory.unit` | FAIL | 2 个测试通过，但 5 个签入的原生 Scene 盘点 JSON 已过期；已按 `PIT-010` 记录 |
| `make ci.local.iteration` | INTERRUPTED | 文档路径被规划器扩展到前后端混合目标；执行被人工中断，不作为 PASS、不记录为产品验证 |

本批次不执行：

- `verify.product.fact_closure.orm` 或其他 ORM；
- 浏览器、运行态、数据库或部署检查；
- `ci.local.iteration`。

上述失败均为既有治理输入或规划器问题，不改变本批次产品代码和数据库事实。规则文档本身已通过链接、临时文件、产品边界和契约依据检查。

## 当前状态

- 批次规则基线：完成；
- 批次产品实现：不适用；
- 精确候选提交：待本记录更新后提交；
- 远端 PR 集成：未开始；
- 部署与用户验收：不适用。

## 后续批次入口

`FE-PRESENTATION-01`：呈现治理门禁对账。

只处理：

- 修正已确认的过期守卫匹配；
- 刷新渲染细节清单并清点未归属表面；
- 将共享表面和行业审计按 P0/P1/P3、身份校验和业务分支分类；
- 为每个残余缺口建立可执行 owner、closure condition 和目标批次。

不处理页面视觉重设计、Contract V2 schema 或标题身份协议。

## 回滚

撤回本批次新增的规范、goal/run、active-runs 绑定和原规范链接即可。无数据库、配置、产品代码或运行时状态需要恢复。
