# P0-A 契约装配完整性

本批从 GitHub 主线 `de217703fa2061f218c3c772bdd8b251a23b0780` 在独立后端工作树执行。P0 `smart_core` 负责原生 Scene 执行重读、目标一致性和装配缓存身份。现有 P1 付款业务规则及前端实现保留其原有所有者。变更影响由正式 Scene 发起的按钮执行及装配缓存失效，无持久库迁移。回滚需同步撤回执行逻辑、缓存版本和输入摘要。

## 来源与范围

原候选 `cb37b02e4baa58f1403accb16847a361f7396866` 的装配摘要不同于主线声明。58 个输入中只有 `addons/smart_core/handlers/execute_button.py` 内容变化，对照到 `386ff16d8`。本批只承接该 P0 生产文件及配套边界测试。它们的文件对象在两个来源提交中逐字节一致。交付候选使用已发布的 Scene 入口重新读取执行契约，并核对 Scene、模型、动作、已有菜单身份和视图。已有关系来源和工作项来源仍分别通过各自的执行裁决。

| 验证层 | 责任 |
| --- | --- |
| L0 身份和范围 | 精确主线、候选、原始文件身份及 diff |
| L1/L2 本地 | Scene 执行授权、装配与缓存命中、失效和重装配、受影响静态检查 |
| L3 产品门槛 | `make verify.product.fact_closure.orm` 仅执行 `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`，须同时证明 `database_installation` 与 `installed_facts_to_generated_contract` |
| 全模块 ORM、原生机制和浏览器矩阵 | excluded，按产品迭代唯一门槛和后端范围 |
| 远端 PR | exact HEAD 对实时 main，四项必需 CI，发布后独立复核 |
| 定时主线发布与部署 | excluded，由当前主线发布流程负责 |

前后端配对状态由集成候选单独验收。批次 P0-B 使用 P0-A 的已验证基线。

## 候选验证

装配输入继续绑定全部 58 个生产路径。基于实际输入重算后，缓存标识由 v225 提升至 v226，摘要为 `05bb7745aae1e407b9d791472d7df7fe226e96e9f0a6357de9377f42db3fdb40`。本地通过 47 项执行授权、63 项装配相关断言、4 份装配源结果对照与 52 项缓存机制测试。执行授权检查覆盖缺客户端菜单的合法 Scene 重读和目标不一致拒绝。

本地产品门槛与远端验证按新候选 SHA 另存原始证据。前端现有分支由其所有者在集成后同步，P1 资金提示留在原批次。
