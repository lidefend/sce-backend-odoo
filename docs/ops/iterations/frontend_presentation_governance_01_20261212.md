# 前端呈现治理门禁对账 01

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-01`
- Goal：`FRONTEND-PRESENTATION-GOVERNANCE-01-20261212`
- Formal Product Layer：P0 前端呈现 + P4 治理工具
- Layer Target：守卫匹配、生成清单、ownership 台账和文档治理接线
- Module：`frontend/apps/web` 的静态治理输入、`scripts/verify`、`scripts/audit`、`docs/frontend_productization/rendering-detail`
- 目标：让当前治理门禁与已实现的契约消费语义一致，恢复未归属 P0 呈现表面为零

## 不做

- 不修改 Vue/TS 产品运行逻辑；
- 不修改 Contract V2、后端业务事实、ACL、Record Rule、菜单或动作；
- 不实施页面视觉重设计或标题身份协议；
- 不运行 ORM、数据库、部署或浏览器矩阵。

## 实施项

1. 修正业务语义守卫对“状态契约校验先于空值返回”的源码形状匹配。
2. 将 `docs.contract_sync` 与历史只读 identity 审计解耦，保留二者各自独立入口。
3. 为 `BatchFailureResult.vue` 与 `RelationSearchControlsPanel.vue` 登记 P0 ownership，并刷新生成清单。
4. 区分共享表面的“模型身份一致性比较”和“业务模型字面量分支”，增加正反例单测。
5. 重新生成原生 Scene、渲染专业化和视觉投影清单。

## 验证与状态

全部通过：

| 检查 | 结果 |
| --- | --- |
| `verify.frontend.business_semantics.unit` | PASS，40 个守卫测试；业务值行为断言继续非零通过 |
| `verify.frontend.shared_surface_semantic_boundary.guard` | PASS，2 个正反例；扫描 59 个共享表面文件 |
| `verify.frontend.rendering_detail_state.unit` | PASS，79 个测试；196 个表面、未归属 gap 为 0 |
| `verify.docs.all` | PASS，14 个测试；文档、产品边界与原生 Scene 清单一致 |
| `verify.agent.ledger.unit` | PASS，18 个测试 |

结果：

- `BatchFailureResult.vue` 和 `RelationSearchControlsPanel.vue` 已登记为 P0 治理表面；
- 渲染专业化清单为 196 个表面、129 个 governed composite、48 个 governed primitive、19 个 P3 排除、0 个 gap；
- official design alignment：内部 vendor selector gap、visual literal gap、orphan appearance variant 均为 0；
- native Scene 清单已按当前生成器刷新；
- `docs.contract_sync` 仍保留为独立文档检查，历史 identity 只读审计继续使用独立入口，不再阻断无关文档批次。

本批次未执行：

- `ci.local.iteration`；
- ORM、数据库、浏览器矩阵、部署或用户验收。

当前状态：

- 批次实现：完成；
- 本地静态定向验证：完成；
- 精确候选提交：待提交；
- 远端 PR 集成：未开始；
- 部署与用户验收：不适用。

回滚：撤回本批次守卫、ownership、生成清单和批次登记提交即可；无数据库或运行时状态需要恢复。
