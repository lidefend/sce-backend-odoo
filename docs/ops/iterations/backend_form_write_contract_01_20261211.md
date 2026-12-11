# 后端表单写入契约专项

主线基线为 GitHub `bb8d18e36a94fbd037fb798f608ad4b6b68768d6`。交接来自独立前端提交 `6f94d6b5c89d772b3a6b3d5430a6efa6672349ec` 及该提交内的前端专题台账。本候选从主线建立，前端原分支保留。检查开始时尚无 PR。

P0 `smart_core` 负责通用写入协议、记录版本与契约生成。范围为既有表单的写入协议与收藏写入路径对账，前端源码和独立收敛批次不在范围内。P1–P3 产品配置无需调整。风险集中在数据范围、调用方按新协议切换和并发写入。无 XML 数据、表结构或持久数据库迁移，正式发布时加载新代码并使运行时契约缓存随版本更新。回滚为撤销候选提交。

| 层及入口 | 状态 | 责任 |
| --- | --- | --- |
| L0 身份与 diff | required | 精确基线、工作树与提交范围 |
| L1/L2 `make ci.local.iteration`、定向 API、P0 生成端及契约 schema 检查 | required | 平台实现、契约结构和消费 |
| L3 `make verify.product.fact_closure.orm` | required | 只允许 `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`，执行时使用已登记的工作树隔离 local.test 身份 |
| Owning-module ORM、原生机制验证和完整浏览器矩阵 | excluded | 2026-12-10 产品迭代唯一验证门槛 |
| L5 GitHub PR 必需检查 | required | 精确候选 HEAD 对当前目标 Base，检查完成前保持未集成 |
| 定时主线 CI | excluded | 由当前远端 main 的发布资格流程记录 |
| 生产部署与用户验收 | excluded | 当前任务范围为主线修复与集成 |

产品证据必须同时包含 `database_installation` 和 `installed_facts_to_generated_contract`。任一缺失时保持未通过。平台静态和定向检查各自记录原始日志及实际结果。

## 收藏即时写入对账

主线 Web 的 `persistNativeFavoriteField` 通过 `api.data/write` 发送布尔字段、记录 ID 和空请求上下文。该旧请求缺少正式保存所需的业务范围和记录版本。版本化模型统一要求当前用户、有效公司及业务范围对应的令牌，缺少令牌的独立收藏写入明确拒绝。收藏界面由前端收敛分支按契约接入保存动作或按正式协议发起写入。

支持行版本的现有编辑表单发布必需的 `if_match` 与非空 `return_fields`。每次成功回执携带新版本和投影状态，包含可读字段及其当前子表 ID。旧时间戳、别名和缺参请求不再走版本化写入。写入策略、原生记录及字段权限和当前业务范围由后端执行。一次性 ORM 门槛负责安装及事实对账，API 定向检查负责回执和冲突分支。

## 本地检查

- API 定向 45 项、schema 11 项、装配 63 项，均通过。首次 API 定向的测试替身缺少记录集长度，按 PIT-017 修复夹具后通过。装配守卫按 PIT-009 更新缓存版本和输入指纹后通过。
- 过渡实现 `ef2fe0f54` 的产品门槛收集 1 项，通过安装与事实对账两项义务，并完成一次性载体清理。这份结果属于过渡实现，严格协议使用独立候选和验证结果。

## PR #1212 远端验证修正

`88f9704b` 的 GitHub Actions 后端事实对账通过。自有逻辑检查发现权威 JSON schema 与生命周期声明的内容摘要不同步，合并门禁随之阻断。按 PIT-010 使用 `make contract.schema.declaration.sync` 重算发布声明和四份示例，并更新装配缓存的版本与输入指纹。新候选以 `make verify.backend.contract_lifecycle.authority`、装配守卫和唯一产品门槛验证。

发布前按 PIT-113 回读精确 PR 计划，发现自有逻辑车道同时选择了两个额外的 Odoo 测试入口。P4 选测修正将描述符实证正确标注为运行态，产品差异的自有逻辑车道执行离线基线，产品影响车道独占安装与事实对账。计划绑定同一 Base、HEAD 与唯一 selector，意外选入 ORM 目标时阻断。显式审计继续使用原受管运行态入口。

增量检查点推进至后端修正之后，旧 run 的整套基线纳入规则会继续选择额外 ORM 入口。执行器在启动额外 ORM 之前中止该计划。当前 run 明确登记受影响的生命周期和 CI 选测检查，产品门槛仍由已安装模块差异精确触发。
