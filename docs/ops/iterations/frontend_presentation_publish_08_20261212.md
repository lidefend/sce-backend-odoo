# 前端呈现生成证据刷新与发布 08

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-08`
- Goal：`FRONTEND-PRESENTATION-PUBLISH-08-20261212`
- Formal Product Layer：P4
- Layer Target：前端渲染生成清单与精确 HEAD 发布
- 目标：刷新内容绑定证据并恢复受管发布前置

## 边界

- 不改变产品源码、页面行为、契约、权限或数据；
- 不放宽生成器或守卫规则；
- 不执行 ORM、数据库、浏览器矩阵或部署。

## 验证

刷新结果：

- `component-professionalization-inventory-v1.json` 仅更新 `sourceIdentity` 和 `inputDigest`；
- `visual-projection-inventory-v1.json` 仅更新 5 个源文件摘要及 `currentInputDigest`；
- 表面、归属、状态词形、视觉投影和缺口内容没有变化；
- 官方设计清单无需刷新，独立 `--check` 为 PASS。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.rendering_detail_state.unit` | PASS | 79 个测试；渲染清单 surfaces=196 gaps=0；visual projection PASS；official design 四项 gap=0 |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=642、runs=628、未闭合守卫残差保持 2 |

说明：

- 日志中的 `FAIL incomplete={'internalVendorSelectorGapCount': 1}` 是生成器单测的预期负例；
  同一目标随后执行的正式 `--check` 为 PASS，`internalVendorSelectorGapCount=0`。

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态或部署。

## 影响与风险

- 影响模块：仅前端渲染生成证据与 agent 记录；
- 产品行为、Contract V2、schema、启动链、路由、权限和数据：否；
- 风险 P2：若后续产品源码再次变化而未刷新清单，rendering 门禁会继续 fail-closed。

## 产物

- rendering 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-PUBLISH-08-20261212/rendering_detail.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-PUBLISH-08-20261212/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复上一版生成清单；不涉及产品源码、契约、数据、权限、数据库或部署回滚。

## 后续

提交后重新执行受管 `make pr.push`，以精确 HEAD 的 targeted gate 通过后发布分支；
远端 PR CI 成功属于独立阶段，合并与部署分别另行判定。
