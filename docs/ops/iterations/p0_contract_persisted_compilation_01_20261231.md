# P0-CONTRACT-PERSISTED-COMPILATION-01 research launch

日期：2026-12-31
分支：`audit/p0-contract-persisted-compilation-01`
主线基线：`f9c975a902e39a948e7d0728b0a9d05975cdf7f2`
状态：研究首版已整理，等待文档验证、PR 评审和 P0-04 隔离环境采样。

## 目的

建立 Contract V2 从原生源投影、V2 组装、权限与企业配置、动作与状态、完整性计算到
最终交付的完整成本图，并重新评估最终契约是否必须按用户生产、哪些结构可以共享、
现有资产表及发布机制能否承担生命周期。

## 范围

- 只提交 `docs/research/p0_contract_persisted_compilation_01/` 研究文档。
- 只登记当前审计分支的 goal/run。
- 不修改 `smart_core` 产品代码、模型、数据库结构、缓存身份、授权或发布机制。

## 已取得的研究事实

- 进程内缓存可以复用 record-free 最终 Contract V2。
- 数据库当前只持久化 `runtime_source/ui_base` 源投影，没有最终 Contract V2。
- `sc_dev_demo` 只读快照包含 401 条 `runtime_source`，全部为 `runtime_intent`，
  没有 `ui_base`；没有数据支持“当前产品发布已预编译契约资产”。
- 持久 source 身份包含 UID、组摘要、公司和 source token，当前没有跨用户共享。
- 既有静态门禁明确禁止持久资产仓库承载最终 `_assembled_v2/contract_v2`。
- 既有发布快照冻结产品策略、导航和 Scene 组合，但尚非 Contract V2 资产存储与完整依赖清单。

## 当前限制

当前 HEAD 的实际性能采样未完成。注册开发库与主线模块模式不一致，受管探针在读取演示用户时因
缺少 `res_users.sc_tenant_owner_company_authority` 列而失败，尚未产生契约请求。该结果只登记为
`environment_defect`，不用于推导性能收益。

## 提交前置治理修正

仓库全局 pre-commit 门禁在日期跨过 2026-12-31 后，发现 35 个现有按需验证登记到了复核日期。
这些条目均已有 owners、处置类型和具体依据，目标当前仍存在，主要包括受管本地开发入口、Demo
走查、浏览器按需探针和运维诊断入口；它们不应由自动 CI 消费，但也不应在没有退役证据时删除。
本次逐项复核后把其显式复核日期续到 2027-03-31，不新增验证目标、不改变车道选择、不提高覆盖声明。
该治理修正是文档提交的前置，不改变研究结论。

## 验证

- L0：本轮只研究文档与治理条目；无产品、数据库或执行机构改动。
- L1：`make verify.docs.links`，6 项测试通过。
- L1：`make verify.verification.lane_coverage`，检查通过且 77 项测试通过。
- L2/L3/L4：不适用；本 PR 不修改产品或运行态。
- 远端：PR open 后由精确 HEAD 的必需检查承担集成门禁。

`make ci.local.iteration` 曾因 `.agent` 治理路径被风险选择器扩大到 Contract V2、权限及产品来源
守卫，已主动中断。该宽范围结果不作为研究文档的验收证据；本 PR 只接受 `verify.docs.links`
等文档/governance 适用检查，不声称验证了任何 Contract V2 生产语义。

## 下一步

评审四份研究文档，确认是否接受“发布期稳定结构/契约程序 + 运行期事实绑定”的研究方向；
之后在精确匹配当前 HEAD 的受管隔离载体上执行 P0-04，再决定现有资产表和发布快照的复用边界。

## 回滚

回滚研究文档、复核日期和对应 goal/run 条目即可；不涉及数据库、部署或业务数据。
