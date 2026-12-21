# Demo 种子链单一专题收口

- Baseline: `e931628bfa3e9c9a461e38d7c86166bcbc35e969`
- Branch: `fix/demo-seed-chain-closeout-20261220`
- Layer: P1 `smart_construction_demo`
- Status: verification_pending

## 范围

本轮从最新主线新建单一 Demo 专题，一次性处理场景项目范围、工资与奖金办理席位、
生命周期链和按记录覆盖席位，不再按单次重建失败逐项追加 PR。

## 统一整改

- 为全部 Release 场景登记其实际使用的 Demo 项目，并统一向每个项目补齐全部已声明
  Demo 经办、复核与业务样例席位。
- 将项目成员准备集中到 `_prepare_demo_project_scope`；种子步骤、场景加载和项目
  业务数据准备都消费同一份成员集合。
- 工资登记使用同时具备项目经办门槛与业务发起 ACL 的最小复合席位；奖金完成使用
  同时具备业务配置门槛与行业配置 ACL 的最小复合席位，不借用管理员或超级用户。
- 设备使用和分包结算的演示链补齐提交步骤，再按原生业务动作完成审批与确认。
- 按记录声明的动作席位由 `drive_seeded_record` 自动解析，场景加载与后续业务推进
  不再依赖调用方重复传参。
- 现有 Demo 离线回归增加场景项目映射、完整参与席位、工资/奖金门槛与 ACL、
  生命周期链和记录级席位解析断言。

## 排除

- 不修改产品 ACL、记录规则、模型、契约或前端判断。
- 不恢复历史过程测试，不新增验证框架或 CI 门禁。
- 仅登记修订后合成 Demo XML 的精确内容摘要，不放宽公共扫描规则。

## 当前证据

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| Python 语法 | passed | `py_compile` |
| Demo 生命周期离线回归 | passed | `make verify.demo.lifecycle.unit`，154 tests |
| Demo 场景步骤回归 | passed | `make verify.demo.scenario_step.unit`，9 tests |
| Demo 基线就绪回归 | passed | `make verify.demo.baseline_readiness.unit`，11 tests |
| Demo 使用基础回归 | passed | `make verify.demo.usage_foundation.unit`，17 tests |
| Demo 使用角色范围回归 | passed | `make verify.demo.usage_foundation_role_scope.unit`，16 tests |
| Demo 体验重置范围回归 | passed | `make verify.demo.experience_reset_scope.unit`，4 tests |
| 精确 HEAD PR 集成 | pending | 等待四项必需检查 |
| 合并后每日 `demo_full` 重建 | pending | 等待合并后由现有受管入口执行 |

## 回滚

回滚本提交即可；不涉及产品规则、数据库结构或正式交付制品。

## 合并后真实重建补充

- PR #1303 已合并到 `0062477fcded5ce8a4afbe9a8058edcd42210ea4`。
- 日常主线发布成功，`demo_full` 从空库重建时继续暴露了一个真实记录规则缺口：
  奖金完成席具备业务配置门槛和模型 ACL，但不在薪酬单据的项目记录范围内。
- 将 `user_sc_payroll_config_admin` 调整为同时持有 `business_config_admin`
  与 `project_manager`；前者满足产品方法门槛，后者满足模型 ACL 与项目记录规则。
- 离线回归补上记录范围断言，要求工资/奖金提交人满足本人记录规则，完成人满足
  项目负责人记录范围。
- 后续空库重建继续定位到字段组边界：`sc.settlement.order.purchase_order_ids`
  属于采购只读字段，项目发起席不能写入。该类写入改由本已有采购只读能力的结算
  经办席执行，不给项目发起席扩权。
- Demo 复合席位补齐其实际写入字段所需的只读能力：项目发起补项目资金只读，
  项目审批补项目经营只读，成本审批补成本利润只读，合同审批补项目经营只读。
  离线回归同时验证这些字段组交集，避免仅凭模型 ACL 误判可写。
- 统一为全部 Demo 经办与业务模型席补齐数据中心只读能力，使业务字典等受 ACL
  约束的基础读取在真实办理路径中存在；回归按 `sc.dictionary` 的实际读取组逐席
  核对，避免某一步骤依赖隐含的超级用户权限。
- 空库重建已跑完所有业务种子，仅在最终负责人自检发现：Demo 自检要求 `wutao`
  同时携带业务配置角色和业务全功能聚合，但两个 Demo 用户种子路径只声明了前者。
  两条路径统一补齐 `group_sc_business_full`，未修改产品角色定义。
