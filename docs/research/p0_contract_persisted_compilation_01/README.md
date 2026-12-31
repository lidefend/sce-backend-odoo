# P0-CONTRACT-PERSISTED-COMPILATION-01：契约预编译与持久化研究立项

状态：研究中，只读产品审计阶段
立项日期：2026-12-31
审计基线：`main` / `f9c975a902e39a948e7d0728b0a9d05975cdf7f2`
研究分支：`audit/p0-contract-persisted-compilation-01`
产品层：P0
目标：减少重复契约计算，不增加平行的契约缓存层或第二套资产平台。

## 1. 执行边界

本轮只允许：

- 当前主线源码只读审计。
- 现有缓存和资产数据只读检查。
- 在隔离、身份一致且禁止提交的运行探针中做性能采样。
- 契约语义对比、架构比较和成本分析。

本轮不修改：

- Contract V2 生产者、缓存身份和授权机制。
- `sc.ui.base.contract.asset` 模型或数据库结构。
- 发布、回滚及 Scene 交付机制。
- 为取得性能收益而绕过的任何既有安全验证。

本目录是研究文档，不是实施授权。

## 2. 首批事实

当前系统的分层边界已经由源码确认：

1. 进程内缓存可以持久复用 record-free 的最终 Contract V2 装配结果，字段为
   `_assembled_v2.contract`。
2. 数据库资产 `sc.ui.base.contract.asset` 当前只保存 `runtime_source` 原生源投影
   （`ui_data + ui_meta`）和 `ui_base` 页面基础投影，没有保存最终 Contract V2。
3. `runtime_source` 的持久身份包含 `uid + 用户组摘要`。它当前不是跨用户共享结构。
4. `sc_dev_demo` 的只读快照中只有 401 条 `runtime_source`（236 active、165 archived），
   没有 `ui_base` 资产；401 条全部是 `runtime_intent`，不是产品发布预编译。
5. 当前静态守卫明确禁止持久资产仓库出现 `_assembled_v2` 或 `contract_v2`。要改变边界，
   必须先用本专题证明正确性、失效和性能，再显式修改该既有不变量。
6. 现有产品发布版本机制冻结的是产品策略、导航、Scene 交付组合和发布前检查结果；
   它尚未成为全套 Contract V2 编译资产的依赖清单、内容存储和运行指针。
7. 当前运行态性能探针因开发库与主线代码身份不一致而无法执行。该失败只证明环境缺陷，
   不提供任何性能结论；当前基线的 P50/P95/SQL 采样仍是待办。

## 3. 阶段与成果

| 阶段 | 状态 | 成果 |
| --- | --- | --- |
| P0-01 当前生产链审计 | 首版完成，运行态计时待补 | [01-contract-production-chain-audit.md](01-contract-production-chain-audit.md) |
| P0-02 四种持久化架构比较 | 首版完成，尚待真实结构频次和性能验证 | [02-persisted-compilation-architecture-comparison.md](02-persisted-compilation-architecture-comparison.md) |
| P0-03 身份、失效与安全边界 | 首版完成，需对真实数据变化做反例验证 | [03-asset-identity-invalidation-security.md](03-asset-identity-invalidation-security.md) |
| P0-04 真实性能与语义对比 | 未完成，登记为 `not_run + environment_defect` | 见 01 与本文件第 4 节 |
| P0-05 可执行任务清单 | 初版完成 | [04-implementation-task-list.md](04-implementation-task-list.md) |

四份最终成果对应本目录的 01～04 文档。现阶段它们都是研究首版，不能被解释为已批准实施设计。

## 4. P0-04 当前环境阻塞

已在注册环境 `sc-local-dev/sc_dev_demo` 执行受管只读探针
`make local.dev.runtime.contract_request.probe`。探针在读取演示用户时失败：

```text
column res_users.sc_tenant_owner_company_authority does not exist
```

失败发生在任何契约请求和缓存操作之前。主线代码与数据库模块版本不一致，属于环境身份缺陷。
本专题不会升级或修补该库。P0-04 必须另选满足以下条件的隔离载体：

- 安装事实与待测源码精确一致。
- 使用既有受管测试 profile，不新建环境底座。
- 事务拒绝提交，采样完成后回滚。
- 同一身份分别采集冷启动、同进程热请求、清理进程缓存后的持久恢复、记录详情、
  多角色和多公司场景。
- 每个响应同时保存 `contractSha256`、结构分区摘要、可见字段、动作、状态和权限边界，
  性能下降不得以语义变化换取。

在满足上述条件前，本专题不提出可量化的“已实现收益”，只提出实施后的验收目标。

## 5. 当前建议

现有证据支持先研究“产品发布时编译稳定的契约程序或结构资产”，运行时再绑定当前企业、
身份、权限和记录事实。它不等于把每份面向用户的最终扁平 Contract V2 原样存进数据库。

是否可以直接保存某类 record-free 最终契约，必须由结构分区、共享度、权限隔离和失效成本
共同决定。现有 `sc.ui.base.contract.asset` 有潜力作为物理载体，但以当前字段、唯一约束、
仓库方法和发布耦合程度，不能直接宣称可承载最终契约。

下一决策点不是“是否新增表”，而是先回答：

1. 哪一部分 Contract V2 在真实页面中能跨用户、跨公司或跨角色共享？
2. 保存该部分后能安全跳过哪些计算？
3. 每个被跳过的计算由什么当前事实和运行时门禁证明仍然有效？
4. 持久化和恢复成本是否低于省掉的计算，而不是把成本转移到序列化、反序列化和身份查询？
5. 现有 assets 与 release snapshots 能否在身份和生命周期上闭环；若不能，缺口是否足以证明
   需要新的数据结构。
