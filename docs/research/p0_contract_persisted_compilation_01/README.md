# P0-CONTRACT-PERSISTED-COMPILATION-01：契约预编译与持久化研究立项

状态：P0-01～P0-05 研究收口；持久化最终契约实现未获批准
立项日期：2026-12-31
审计基线：`main` / `f9c975a902e39a948e7d0728b0a9d05975cdf7f2`
研究分支：`audit/p0-contract-persisted-compilation-01`
产品层：P0
目标：减少重复契约计算，不增加平行的契约缓存层或第二套资产平台。

## 1. 执行边界

初始只读研究阶段只允许：

- 当前主线源码只读审计。
- 现有缓存和资产数据只读检查。
- 在隔离、身份一致且禁止提交的运行探针中做性能采样。
- 契约语义对比、架构比较和成本分析。

初始只读研究阶段不修改：

- Contract V2 生产者、缓存身份和授权机制。
- `sc.ui.base.contract.asset` 模型或数据库结构。
- 发布、回滚及 Scene 交付机制。
- 为取得性能收益而绕过的任何既有安全验证。

本目录是研究文档，不是持久化实施授权。后续继续执行只对现有 Contract 生产者完成了
ownership 结构拆分：三个顶层入口不再直接写业务 section，阶段顺序、权限来源、业务语义和
缓存身份保持同一目标，并新增静态/动态归属守卫。该拆分不是持久化最终契约实现，也没有新增
表、模型、列、发布激活指针或跳过运行时安全验证。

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
7. 首轮运行态性能探针因开发库与主线代码身份不一致而无法执行；后续已在精确绑定的受管隔离
   库完成采样。该历史失败不再代表当前证据状态。

## 3. 阶段与成果

| 阶段 | 状态 | 成果 |
| --- | --- | --- |
| P0-01 当前生产链审计 | 完成：源码阶段图、真实耗时与 S7 ownership 边界闭合 | [01-contract-production-chain-audit.md](01-contract-production-chain-audit.md) |
| P0-02 四种持久化架构比较 | 完成：真实角色/公司路径分区后裁决不以 C/D 直接实现 | [02-persisted-compilation-architecture-comparison.md](02-persisted-compilation-architecture-comparison.md) |
| P0-03 身份、失效与安全边界 | 完成：配置、撤权、Record Rule、View 反例非零通过 | [03-asset-identity-invalidation-security.md](03-asset-identity-invalidation-security.md) |
| P0-04 真实性能与语义对比 | 完成：五类 record-free 页面、付款记录详情、三角色、A/B 公司及真实第二进程 | [05-p0-04-current-main-contract-probe.md](05-p0-04-current-main-contract-probe.md) |
| P0-05 可执行任务清单 | 完成：G0/G1 与当前实现安全反例通过，G2/G4 不通过 | [04-implementation-task-list.md](04-implementation-task-list.md) |

四份最终成果对应本目录的 01～04 文档。研究完成不等于持久化实现批准；G4 尚未证明端到端收益，
因此不新增最终契约模型、不修改 `runtime_source` 缓存身份、不改变正式交付路径。

## 3.1 当前候选分支续研

在精确主线基线 `4a0b47accc72197921bb2abb37b7d3cb492c27d9` 上补充了三份续研记录：

- [05 P0-04 当前 Contract 交付、语义与载体影子](05-p0-04-current-main-contract-probe.md)
- [06 G1 稳定路径、原生切片和分节边界审计](06-g1-stable-path-classification.md)
- [07 分节生产者归属设计 v1](07-sectionized-producer-ownership-v1.md)

这些记录仍是研究证据，不是持久化产品实现授权；后续实施前仍需完成方案评审和独立任务授权。

## 4. P0-04 首轮环境阻塞及解除

已在注册环境 `sc-local-dev/sc_dev_demo` 执行受管只读探针
`make local.dev.runtime.contract_request.probe`。探针在读取演示用户时失败：

```text
column res_users.sc_tenant_owner_company_authority does not exist
```

失败发生在任何契约请求和缓存操作之前。主线代码与数据库模块版本不一致，属于环境身份缺陷。
本专题没有升级或修补该库。后续改用满足以下条件的受管隔离载体：

- 安装事实与待测源码精确一致。
- 使用既有受管测试 profile，不新建环境底座。
- 事务拒绝提交，采样完成后回滚。
- 同一身份分别采集冷启动、同进程热请求、清理进程缓存后的持久恢复、记录详情、
  多角色和多公司场景。
- 每个响应同时保存 `contractSha256`、结构分区摘要、可见字段、动作、状态和权限边界，
  性能下降不得以语义变化换取。

首轮环境缺陷已经解除：最终 attempt `1798778144715960668` 使用与当前源码绑定的
`sc_test_0b1290501e7a_dd819f59af0e`，`make verify.changed_tests.orm` 1/1 非零通过。采样证明
当前数据库源和进程热复用有效，但新进程/清进程缓存后仍重新组装完整 Contract；当前不能宣称
最终契约持久化收益。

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
