# 正式发布部署架构 v1

状态：正式发布目标基线，等待实现收敛
基线提交：`f60bda8dfea5538797f15a2fbb3fb0ac7b541285`
适用范围：`DEPLOYMENT-ARCHITECTURE-01-20261130` 及后续正式发布实现
英文版本：[deployment_architecture_v1.en.md](deployment_architecture_v1.en.md)

本文定义正式生产环境的目标部署架构，不授权部署、建库、迁移、恢复、容器变更或
生产数据写入。数据库角色与生命周期仍以
[数据库架构治理政策](../governance/database_architecture_policy.md) 为最高专项权威。

机器可读拓扑见 [deployment_topology_v1.json](deployment_topology_v1.json)，正式发布
差距与收敛顺序见 [deployment_gap_matrix_v1.json](deployment_gap_matrix_v1.json)。三份
文件由 `make verify.deployment.architecture.contract` 联合校验。

## 1. 核心决策

```text
DEPLOYMENT_MODEL=PLATFORM_CONTROL_PLANE_PLUS_TENANT_RUNTIME
PLATFORM_CONTROL_DATABASE_INDEPENDENT=true
ONE_FORMAL_CUSTOMER_TENANT_ONE_DATABASE=true
INDUSTRY_TRANSACTION_DATABASE_FORBIDDEN=true
ONE_HUMAN_USER_ONE_DATABASE=false
ONE_ODOO_RUNTIME_ONE_DATABASE=true
CLIENT_DATABASE_SELECTION_FORBIDDEN=true
```

系统不是“平台库、行业库、用户库”三库，也不是机械拆成三个 Odoo 服务。必须分别
管理以下六类边界：

| 边界 | 正式定义 | 禁止混同 |
|---|---|---|
| 代码模块 | 平台、行业、产品组合、客户扩展模块 | 模块不等于数据库或运行实例 |
| 运行实例 | 一个 Odoo 实例绑定一个目标数据库 | 不在生产一个进程内运行不同扩展集合的多库模式 |
| 数据库 | 平台控制库一个；每个正式企业一个业务库 | 不为行业或自然人用户单独建库 |
| 企业数据 | 企业组织、人员、业务事实、权限和审计 | 平台管理员不因控制权自动获得业务数据访问权 |
| 文件存储 | 每个租户数据库独占 filestore、session、tmp、log | 不共享租户恢复范围或附件命名空间 |
| 发布身份 | Odoo digest、前端 digest、行业包、客户包、模块集、租户版次快照 | 不以容器名、裸数据库名或源码挂载代替 |

“客户租户”是企业或受法律、合同、审计约束的独立组织；“自然人用户”是该租户数据库
内的人员账号。集团可在一个租户库中使用多公司，也可按治理决定拆成多个租户库。

## 2. 正式拓扑

```text
DNS / TLS / Public Gateway
├── /platform-admin
│   └── Platform Edge -> Platform Odoo -> sc_platform_control
├── /t/<tenant-alias>
│   └── Tenant Edge -> Tenant Odoo -> Tenant DB + Tenant Filestore
└── unknown / missing namespace -> explicit refusal

Shared release infrastructure:
  immutable frontend artifact
  monitoring and alerting infrastructure
  encrypted backup storage

Per-tenant lifecycle unit:
  Odoo runtime
  database and database role
  Redis instance or isolated namespace
  filestore, sessions, tmp and logs
  backup policy and independent restore scope
  route, product version and release descriptor
```

中央公共入口负责 TLS、命名空间解析和多租户路由。每个租户 Edge 同时连接共享入口网络
和本租户私有网络；Odoo、PostgreSQL、Redis 不直接加入公共入口网络。租户 Edge 是同一
不可变前端 artifact 的路由实例，不是第二套前端代码。

平台控制面和租户运行面使用同一类产品代码是可以接受的；默认模块集、数据边界和运行
职责不同，不等于必须复制代码仓库。

## 3. 平台控制面

平台控制面至少包含：

- 独立 `Platform Odoo` 运行实例；
- 独立 `sc_platform_control` 数据库及数据库角色；
- 独立 Redis、filestore、session、tmp、日志和备份范围；
- 稳定 `tenant_id`、不可变 `namespace_id`、路由别名及运行状态；
- 产品目录、行业包版本、租户产品版本、授权和订阅状态；
- 开通、升级、备份、恢复、暂停、恢复、退役任务元数据和审计索引；
- 当前运行实例、入口、版本和健康状态；
- 跨租户运维证据索引，不保存业务正文。

平台控制库不得保存客户项目、合同、付款、结算、员工档案、审批正文、业务角色明细或
业务附件。

当前 `sc.platform.namespace` 和数据库生命周期模型是可复用底座。正式发布需要把
“登记字段存在”提升为“登记、运行、入口、恢复点四者一致”，并区分以下概念：

- `PLATFORM_CONTROL_DATABASE`：平台控制权威；
- `TENANT_EFFECTIVE_RELEASE_DB`：租户本地生效版次和运行快照载体；
- `TENANT_BUSINESS_DATABASE`：企业业务事实数据库。

现有参数 `smart_core.platform_release_db` 在历史上承担“本地生效版次载体”语义，
不能在正式发布中继续被解释为“平台控制库”。实现阶段必须统一命名、迁移兼容或退役
旧语义，且不得让生产启动条件再次强制平台库与租户业务库同库。

## 4. 企业与行业边界

行业能力包括模型、规则、字段和视图模板、流程、权限模板、基础字典、场景、
前端 Contract、Intent 和组件语义。它是版本化产品资产，不是客户交易数据库。

行业资产通过模块与发布包安装到每个租户数据库。租户可处于不同行业产品版本，但不得
共同写入一个行业业务库，也不得建立跨库 ORM、数据库外键或附件引用。

客户专属扩展遵守相同规则：

- 平台能力归 `smart_core`；
- 建筑行业标准归 `smart_construction_core` 等 P1 模块；
- 客户稳定差异归客户模块或 P2 定制交付；
- 企业运行配置保存在企业数据库；
- 客户模块必须有版本、依赖、哈希、升级计划和回滚依据。

客户模块、行业模块和数据不能因卸载、升级或容器重建而隐式删除。

## 5. 统一入口与身份

入口解析顺序固定为：

```text
public path -> namespace alias -> immutable namespace_id
-> declared duty and upstream -> target Odoo instance
-> exact database -> native Odoo authentication
-> namespace/audience-bound token
```

约束：

- 客户端 `X-Odoo-DB`、`X-DB`、`X-Odoo-DB-Locked` 和 `?db=` 不得选择数据库；
- 别名可改，`namespace_id` 不可改；路径是别名，不是身份；
- 未知、缺失、停用和冲突命名空间必须明确拒绝；
- 平台管理员身份必须同时满足平台控制实例、身份域/受众和有效权限；
- 租户配置管理员只在自己的租户实例有效；
- 两个租户的 token、cookie、缓存、会话和退出状态不得串域；
- 平台控制面故障时必须明确失败，不能回落到默认租户或扫描其他租户。

### 5.1 多租户路由投影

平台控制库中的租户和命名空间是权威事实。公共入口使用的上游 map 是发布投影，不由
Nginx 直接查询数据库生成。路由发布必须：

1. 从控制事实生成版本化路由清单；
2. 校验别名唯一、namespace 唯一、上游存在、目标健康；
3. 生成不可变 `route_version` 和配置哈希；
4. 以原子替换方式更新入口配置并 reload；
5. 使 Nginx 配置哈希与 Odoo 期望的 route version 成对发布；
6. 保留上一路由版本供回滚；
7. 路由清单不得要求修改前端源代码。

当前模板支持一个默认租户上游和一个平台上游，不能作为“任意多租户已支持”的证明。

## 6. 发布身份

正式发布至少区分以下独立身份：

| 对象 | 身份 |
|---|---|
| Odoo 运行镜像 | registry `image@sha256:<digest>` |
| 前端 | registry digest + 构建 SHA-256 |
| 产品发布清单 | manifest SHA-256 |
| 行业包 | 产品键、包版本、模块清单、依赖、包哈希 |
| 客户包 | 客户仓库提交、归档哈希、模块 allowlist |
| 租户模块集 | 模块 set 版本、已安装模块及 `latest_version` |
| 租户版次 | 本地生效快照 ID、策略指纹和页面/导航指纹 |
| 路由 | `route_version` 和配置 SHA-256 |
| 恢复点 | 数据库、filestore、manifest、checksums 和发布身份 |

每个租户生成一份部署期 `tenant release descriptor`，把
`tenant_id + environment_id + namespace_id + runtime_id + database UUID +
image digest + frontend digest + product/industry/customer versions +
module set + route version + backup identity` 绑定在一起。

数据库名不能单独作为目标身份。任何写入、恢复和路由都必须同时绑定环境、职责、租户、
集群/实例、数据库和存储。

## 7. 控制面与业务面通信

禁止平台 Odoo 通过 ORM 跨库读取或写入租户业务记录。控制和执行通过必要控制事实交换：

```text
Control fact:
  tenant_id, environment_id, namespace_id, database identity,
  target release, module set, enabled state, health, backup state

Task envelope:
  task_id, operation, tenant_id, target identity, target release,
  idempotency key, requester, approval, expiry, result destination

Tenant execution:
  validate task against local identity
  -> execute through governed Odoo/Compose entry
  -> write local operation audit
  -> return result receipt and authoritative readback
```

平台控制库只保存任务元数据、结果索引和审计引用。详细日志、备份文件和敏感证据保留在
受控运维存储。企业业务事实只留在企业数据库。

## 8. 持久化与恢复

权威数据分类：

| 数据 | 权威位置 | 生命周期 |
|---|---|---|
| 产品代码 | Git / OCI registry / signed module pack | 随发布版本 |
| 平台控制数据 | 平台控制数据库 | 随平台生命周期 |
| 企业业务数据 | 每个租户独立数据库 | 随企业租户生命周期 |
| 企业附件 | 租户独立 filestore 或租户对象存储命名空间 | 与数据库成对 |
| 运维证据 | 独立受控备份/证据存储 | 按审计和保留策略 |

Redis 只允许保存缓存、队列、临时状态和可重建辅助数据，不能成为唯一业务事实。

完整恢复点必须是：

```text
Recovery Point =
    PostgreSQL backup
  + matching filestore
  + manifest
  + SHA256 checksums
  + release identity
  + tenant/environment identity
```

恢复演练必须验证数据库可启动、附件摘要一致、引用完整、版本一致、租户不串库。
只存在数据库 dump 的目录不是完整恢复点。

## 9. 部署形态

| 形态 | 用途 | 身份要求 |
|---|---|---|
| Dev Compose | 开发源码和本地验证 | `sc-local-dev` / `sc_dev_demo`；不用于发布证明 |
| Acceptance Compose | 隔离验收 | 固定项目、数据库、fixture 和入口 |
| Platform Compose | 平台控制面 | 独立控制库、存储、路由和发布身份 |
| Tenant Compose | 每个企业业务面 | 每租户独立数据库、角色、存储和版本描述 |
| Production Release | 正式不可变发布 | digest、manifest、租户清单、备份和恢复点 |

五种形态共享组件设计，但不能共享不受控的环境变量、数据库、卷、凭据或运行身份。

第一阶段每个平台/租户运行单元拥有自己的 PostgreSQL。达到明确容量或运维阈值后，
可切换到共享 PostgreSQL 集群，但必须保留：

- 每租户独立数据库；
- 每租户独立数据库角色；
- 精确数据库过滤；
- 独立 filestore；
- 独立备份和恢复范围。

当前不引入 Kubernetes，不建设行业数据库，不为自然用户创建数据库。

## 10. 生命周期

每个租户的生命周期固定为：

```text
declare -> provision -> activate -> active operation
        -> suspend / resume -> retire -> archive/purge
```

关键操作：

1. 平台登记稳定 `tenant_id`、`environment_id` 和 `namespace_id`；
2. 创建独立数据库、角色、Odoo、Redis、存储和入口；
3. 安装平台内核、行业包和客户包；
4. 导入或初始化企业数据；
5. 发布路由并完成认证和跨租户负例；
6. 建立成对恢复点并完成隔离恢复演练；
7. 激活生命周期状态和健康监测；
8. 按版本发布行业包和客户包；
9. 退役时停止入口、保留审计、按合同归档或清除。

代码回滚只适用于无数据库结构或数据变更的场景。涉及 schema、迁移或业务数据变更时，
必须恢复匹配的数据库与 filestore 恢复点。

## 11. 首个正式发布门槛

以下任一未满足，不得宣称“正式发布架构就绪”：

- [ ] 生产契约不再强制平台控制库与租户业务库同库。
- [ ] 生产目标不再硬编码单一 `sc_production`，能由租户部署清单解析身份。
- [ ] 公共入口能由声明生成多租户路由，每个正式租户均有命名空间。
- [ ] 关闭通过直连 Odoo 端口绕过统一入口的可用路径。
- [ ] 数据库登记的 `provisioned/active` 状态与真实运行态一致。
- [ ] 平台控制库具备产品目录、租户版本和授权控制事实。
- [ ] 每个租户有独立 `tenant release descriptor`。
- [ ] 缺少有效发布快照时，生产导航、动作和默认落点整体 fail closed。
- [ ] 正式运行使用不可变镜像和模块制品，不使用源码挂载。
- [ ] 每个租户已有成对恢复点及隔离恢复演练证据。
- [ ] 平台管理员无默认企业业务数据访问权。
- [ ] 企业租户之间认证、会话、API 和数据访问负例全部通过。

## 12. 实施顺序

1. 冻结本架构和目标身份模型。
2. 将生产数据库/Compose 契约通用化为租户身份驱动。
3. 实现路由清单生成、多租户上游 map 和成对版本切换。
4. 完成平台控制面、首个租户运行面和恢复演练。
5. 用一个正式租户完成首次发布，再开放第二租户。
6. 规模增长后决定 PostgreSQL 集群化、对象存储、高可用和灰度能力。

本文件不是 Docker Compose 教程，也不替代逐操作 Runbook。它是后续合同、部署清单、
Make 入口、运行面板和运维验收的共同架构基准。
