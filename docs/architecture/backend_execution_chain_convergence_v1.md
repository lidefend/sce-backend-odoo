# Backend Execution Chain Convergence v1

Status: architecture convergence active. Earlier phase experiments are superseded as
the target design; section 8 defines the whole-chain findings and final acceptance.
Existing implementation is subject to that acceptance, not presumed complete.

## 1. Objective

The backend must expose one normative execution chain for authenticated product
operations:

```text
HTTP transport
  -> request identity and tenant namespace
  -> intent resolution
  -> native permission gate
  -> handler-family gate
  -> model-owned command or projection
  -> transaction and response envelope
```

The purpose is not to minimize handler count. The purpose is to give every
execution one transport, one intent identity, one authority owner, one fact
owner and one transaction boundary.

## 2. Execution families

| Family | Allowed entry | Authority | Permitted implementation |
| --- | --- | --- | --- |
| Projection read | Intent transport | Published contract, native ACL/record rules, projection service | Registered query/projection handler |
| Native CRUD | Closed generic intents | `NativeOperationProxy`, native ACL/record rules and model guards | No model-specific public CRUD intent |
| Native business command | `execute_button` with a Contract V2 action identity | Native action permission, fresh record/company scope, model method and business guard | Model-owned object/method execution |
| Configuration lifecycle | Explicit configuration intent | Configuration role plus scope and lifecycle guards | Service-backed configuration command; no generic proxy |
| Collaboration command | Explicit collaboration intent | Native mail/attachment ACL and record rules plus collaboration policy | Service-backed command |
| File transport | Registered upload/download intent or transport | Native attachment/target permissions and file policy | No generic ORM mutation |
| Authentication | Authentication-only public protocol | Credential/session authority | Explicitly excluded from business intent execution |
| Platform operations | Separate control-plane protocol | Platform control authority | Never mixed with tenant business operations |

The closed generic execution surface remains:

```text
api.data
api.data.create
api.data.write
api.data.unlink
api.data.batch
api.data.import
api.onchange
execute_button
```

`api.data.import` is a specialized collection command because it uses Odoo's
import kernel; it is not a reason to add model-bound public CRUD intents.

## 3. Non-negotiable rules

1. Authenticated business/product operations enter through one intent
   transport. A second HTTP business API is not a compatibility convenience.
2. Controllers decode, authenticate, select the tenant namespace, call the
   intent pipeline and encode the response. They do not own business decisions.
3. Every executable handler declares one execution family, its authority
   sources, mutation/read behavior and result contract.
4. Intent and alias ownership is unique. Registration conflicts fail closed;
   they are not overwritten with a warning.
5. Generic CRUD intent names do not contain an Odoo model name. A model is
   request and contract data, never public intent identity.
6. User-facing document transitions use `execute_button` over native model
   methods. Dedicated command intents remain only where the operation is not
   native document execution, such as collaboration, configuration lifecycle,
   authentication or separately governed platform operations.
7. `BaseIntentHandler.run()` remains the only handler authorization entry.
   Handlers implement `handle()` and cannot override `run()`.
8. Native ACLs and record rules are always enforced in the actor environment.
   A superuser environment may support explicitly read-only metadata/projection
   work, but cannot authorize a mutation.
9. Odoo's request transaction runner owns successful request commit and retry,
   including response serialization. The intent adapter normalizes results and
   rolls back failure responses before returning, independent of intent names.
   An explicitly opened cursor owns its commit/rollback/close and uses the same
   result interpretation. Direct business endpoints cannot create a parallel
   transaction or error contract.
10. Configuration, collaboration and file commands retain their semantic
    command identity; they must not be flattened into `api.data.write`.

## 4. Static discovery baseline

The initial scan was performed on
`main@363154ec7f4dfcfbefa8744e08ea5f2230433981`.

| Fact | Count | Interpretation |
| --- | ---: | --- |
| Controller routes in `smart_core` and `smart_construction_core` | 51 | One declared intent transport plus 50 other routes; each needs classification |
| Routes with `auth=public` | 40 | Includes authentication, activation and operational entries; `public` alone is not an exception |
| Routes with `auth=user` | 11 | Some are business/read surfaces that must be reconciled with the intent transport |
| Static `INTENT_TYPE` class declarations | 172 | 122 in `smart_core`, 50 in `smart_construction_core`; includes computed constants and non-registered classes |
| Handler files containing direct `create`/`write`/`unlink` calls | 27 | 112 call sites; classify ownership before retaining or moving them |
| Duplicate static intent declarations | 3 | `app.catalog`, `app.nav`, `app.open` exist in core and construction; construction copies are not in the active contribution map |

These are static facts, not a complete runtime registry audit. A governed
runtime scan is required after taxonomy confirmation because 45 `INTENT_TYPE`
declarations are computed from constants and extension loading is
database-configurable.

## 5. Confirmed structural gaps

### G-01 Parallel business HTTP routes

`/api/v1/intent` is the declared business transport, but direct user-auth routes
still perform capability, metadata, menu, preference and button operations.
They bypass the intent controller's common authentication, permission,
transaction and response path unless they explicitly reproduce it.

Highest-priority examples:

- `/api/portal/execute_button`
- `/api/contract/portal_execute_button`
- `/api/scenes/my`
- `/api/scenes/export`
- `/api/scenes/import`
- `/api/menu/navigation`

Some may be legitimate compatibility or portal transport. They remain gaps
until each has an explicit owner and successor.

### G-02 Duplicate handler declarations

`app.catalog`, `app.nav` and `app.open` have core implementations and additional
construction-module classes. The latter are not currently registered by the
construction contribution map, so the platform handler is the runtime owner.
The duplicate source objects still create false ownership.

### G-03 Handler registry does not define responsibility

The registry tracks intent names and aliases, but handlers do not expose a
required execution-family declaration. Reviewers therefore cannot
mechanically answer whether a handler is projection, native CRUD, command,
configuration, collaboration, file or infrastructure.

### G-04 Direct ORM mutation remains broad

The generic CRUD surface correctly routes through `NativeOperationProxy`.
Outside that surface, 27 handler files contain 112 direct mutation calls. Many
are valid configuration or domain-command implementations, but the system
does not distinguish:

- service-owned configuration lifecycle;
- domain command with its own model guard;
- duplicated CRUD wrapper;
- unauthorized or superuser mutation path.

Every call site must be classified before any mechanical rewrite.

### G-05 Superuser environment is available to every handler

`BaseIntentHandler` constructs `su_env` for every handler. Read-only projection
and metadata parsing have legitimate uses, but mutation handlers must be
mechanically prevented from using it as an authorization bypass.

### G-06 Alias ownership is split

Canonical aliases exist in both the HTTP dispatcher and handler `ALIASES`
metadata. The layers can drift and do not share one duplicate-detection
contract.

### G-07 Transport exceptions are undocumented

Authentication activation, password recovery, runtime version and platform
operations can legitimately use separate protocols. The exception set is
currently discovered from decorators rather than declared for review.

## 6. Required convergence sequence

### Phase 0: Fact baseline and taxonomy confirmation

- inventory controllers, runtime handlers, aliases, execution families and
  direct mutation sites;
- review the actual registry in a governed runtime;
- confirm exception classes and command ownership.

No product behavior changes in this phase.

### Phase 1: One transport and one identity registry

- canonical transport registry;
- duplicate intent/alias registration fails closed and publishes canonical and
  alias ownership atomically;
- handler-family declaration is required;
- every other route is retired, delegated or infrastructure-only;
- direct mutation use declares its owner and reason.

The identity half of Phase 1 is implemented: both platform auto-registration and
extension loading now reject duplicate canonical names, alias/canonical
collisions, duplicate aliases within one declaration, and extension entries that
were not declared by the handler. The atomic registration boundary prevents a
failed alias from leaving a partial canonical entry.

The execution-family half is also implemented. Every concrete handler resolves
one of the eight families through a declarative P0 contract before the unified
`run()` authorization entry. Generic intents, configuration intents, native
source authority, authentication, collaboration, files and platform operations
are classified before the generic write fallback. Each resolved contract records
whether the family is mutation-capable, which transport owns it, its source
kind and authorities, its result envelope and the mandatory native permission
boundary. Explicit handler declarations are validated; unknown values fail
closed.

The transport registry now requires every controller class to declare one
execution transport. The current 39 routes resolve as one business intent entry,
10 authentication routes, 20 platform-control routes, three public product
catalog routes, one runtime reference and four explicitly frozen direct-business
compatibility routes. New direct-business routes fail the guard; retiring one
requires removing its exact baseline entry. The compatibility routes are
migration debt, not an alternate supported execution model.

The four compatibility entries are `/api/portal/execute_button`,
`/api/scenes/my`, `/api/scenes/export` and `/api/scenes/import`.

The direct `/api/execute_button`, `/api/menu/tree`, `/api/user_menus`,
`/api/meta/describe_model` and `/api/ui/contract` construction-module routes
have been retired. Their successors are the existing `execute_button`,
`app.init`/`system.init`, `meta.describe_model` and `system.init` intent
surfaces. `/api/ui/contract` had already been a permanent 410 response and had
no remaining product consumer.

The portal and lifecycle clients now consume `capability.matrix`,
`project.capabilities`, `project.insight`, `portal.dashboard` and
`portal.action.contract` through the same intent transport. User scene
preferences consume `scene.preference.get` and `scene.preference.set` through
that same boundary. Their direct construction-controller routes are retired.
These are thin P1 projections over the existing capability, lifecycle, insight,
portal and preference services; the intent boundary owns identity,
authorization and transaction/error handling.

Mutation authority is now enforced by the execution-family contract. The
ordinary `su_env` property raises for every mutation-capable family. A
mutation-capable handler may opt into `metadata_env` only for explicitly
read-only projection and route-authority work; `execute_button` is the sole
current declaration and uses that environment only to load the action contract.
The final object/button execution still uses the actor `env`, native ACLs and
record rules.

### Phase 2: Retire duplicate business routes

- migrate or reject direct business endpoints;
- retained compatibility transports delegate through the intent pipeline;
- preserve only authentication, file transport and platform-control exceptions.

### Phase 3: Converge execution handlers

- native CRUD remains in the closed generic intents;
- document transitions use `execute_button` and model methods;
- projection reads converge on the generic contract/projection path;
- configuration, collaboration and file commands retain command identity and
  move business logic behind explicit services.

### Phase 4: Enforce the final boundary

- no unclassified handler;
- no duplicate intent or alias;
- no second authenticated business HTTP entry;
- no mutation through `su_env`;
- no new model-bound public CRUD intent;
- static and runtime registry inventories agree.

## 7. Decisions required before implementation

1. Authentication activation/password recovery, runtime version, file
   transport and platform operations are the only non-business-intent HTTP
   exceptions.
2. P1 domain commands representing genuine model-owned methods execute through
   `execute_button`; configuration, collaboration and file commands retain
   dedicated intent identities.
3. Compatibility routes may temporarily delegate to the intent pipeline, but
   cannot retain independent business logic.
4. `su_env` is unavailable to mutation handlers and allowed only for explicitly
   classified read-only metadata/projection work.

The earlier phase narrative above is historical implementation context. The owner
now requires one stable architecture, with earlier experimental approaches superseded.
Section 8 governs final convergence and identifies gaps in the existing implementation.


## 8. 整体复核：以目标执行链验收，不以已实现范围验收

本节记录所有者要求的整体判断，覆盖全部自有模块的后端入口、Handler、模型服务和治理例外。
当前结论：**基础机制部分实现，整体规范尚未闭合；不能把剩余工作等同于删除四条旧路由。**
下述目标规范是收敛要求，不代表相应机制已经实施。

### 8.1 当前证据和覆盖边界

候选基于 `1d0105f3e69668ddbf4d736ed1004805a91a2f61` 加当前 run 登记的未提交迁移。
接管静态清单位于本 run 的 `takeover-whole-chain-static.json`。扫描 `addons` 及存在的
`customer_addons` 下 controller/handler Python 类，得到 45 个 route 装饰器声明、
193 个本地 INTENT_TYPE 声明（45 个为动态表达式），分布在 smart_core、
smart_construction_core、smart_construction_scene 和 smart_owner_core。
其中 Handler 类方法内显式 create/write/unlink 调用为 28 个文件、110 个站点。
这些是源码语法事实：不等于 45 个运行时独立路由、不等于 193 个已安装注册 Handler，
也不包括赋值写入、SQL、服务内部副作用或外部调用。不能以数量证明授权安全或收敛完成。

已具备的基础：注册冲突和别名冲突检查、闭合的通用原生执行入口、统一 run 授权入口、
部分控制器分类、mutation family 的 su_env 访问约束，以及若干真实 ORM 回归。
现有 TestExecutionFamilyCatalog 导入源码类并验证分类字段，不是安装态
handlers_for_env 的完整注册、别名、启用模块、实际权限和行为对账。

### 8.2 必须收口的机制缺口

| 编号 | 已核实事实 | 影响与收敛要求 |
| --- | --- | --- |
| H01 身份仍有两处权威 | 接管时 HTTP 与注册表对 bootstrap 指向不同；现已统一到安装态注册表，并拆开 create/write 操作身份 | HTTP 规范化和注册表直接解析可能选择不同目标。canonical/alias 由一份声明产生，所有入口、鉴权、事务、日志使用同一解析结果；冲突必须阻断注册。 |
| H02 职责分类存在隐式兜底 | execution_family._infer_family 最终返回 projection_read；SOURCE_KIND 含 projection 在写 intent 判定之前生效 | 未声明并不等于只读。诊断已验证 unknown 和 example.save + example_projection 均得到 mutation_capable=false。未分类、空事实来源和矛盾声明应拒绝注册。 |
| H03 职责类别混同副作用 | configuration_lifecycle 的读取操作同样 mutation_capable=true；http_result_policy 仍按 intent 名词和 params.op 判断事务 | family 表达职责，operation/effect 表达本次操作的实际读写。权限、预览限制、事务和重试必须消费同一已验证操作声明，不能各自猜测。 |
| H04 su_env 属性约束不足以约束提权写入 | risk_action_execute 已移除业务 sudo 并通过真实读角色/跨项目拒绝验证；其他配置、文件和导出 Handler 的 sudo 仍需逐项审查 | 不能宣称所有变更已在 actor 环境执行。逐站点区分授权元数据读取、业务写入、基础设施副作用；业务写入回归 actor ACL/record rules，必要例外须有范围、理由、实际拒绝验证。不是机械删除全部 sudo。 |
| H05 Handler 被当作内部服务 | project_dashboard_open 直接 delegate.handle；form_field_configuration、business_config_change_set 等存在跨 Handler handle 调用 | 被调用 Handler 的 run 授权入口被绕开。真正别名归注册表；共享逻辑下沉模型/领域服务；需要独立命令授权的组合通过受管命令分发，不能靠手动实例化补环境。普通 super().handle 继承调用须单独区分。 |
| H06 入口清单不完整 | controller_execution_transport_guard 只扫描 smart_core 与 smart_construction_core；门户模块五个 route 声明未纳入，含 /api/portal/contract | 已登记四条兼容路由不是全量债务。门户认证桥、页面载体和业务契约入口分别定责；业务契约走唯一 intent，页面载体不承担业务执行。 |
| H07 例外按路径命名而非实际职责判定 | /api/packs/* 被归 platform_control，但其安装路径调用 _apply_pack 改动租户场景/能力 | 必须按数据库职责、授权主体、目标事实和实际副作用判断是否控制面；前缀或分类标签本身不能授予例外。 |
| H08 重复声明与占位成功仍存在 | 未注册的 P1 app.catalog/app.nav/app.open 重复实现已删除，身份/来源测试迁到实际 P0 app_shell，并以退役守卫禁止回流；本阶段验证进行中。业主预留入口已返回明确不可用，能力目录标为尚未开放 | 区分未注册死代码、兼容入口和真实业务能力。重复声明追踪消费者后退役；占位 Handler 不得当作业务成功。业主本轮仅验域边界与明确不可用，不要求补建业务功能；发布形态另行分析。 |
| H09 事务与结果契约仍分散 | 请求成功提交已归 Odoo retrying；HTTP 失败按响应事实回滚，额外 cursor 消费同一结果归一化。JSON/Response/304/序列化失败与独立游标失败已获本地验证（5f682b395；66 目标、1650 测试），远端尚待验证 | 事务所有者、特殊流式响应、跨库认证路径和结果成功语义须统一定义并有失败证明。现有 HTTP 数据库 hint 拒绝不等于内部 router 路径已全部验证，也不据此宣称可从 HTTP 任意跨库。 |
| H10 声明与实际业务行为未完整绑定 | SOURCE_KIND、SOURCE_AUTHORITY、SOURCE_AUTHORITIES、类方法 source_authority_contract 多形态并存；基类响应已改为消费执行描述的来源；多形态声明与实际效果的全量一致性仍待闭合 | 统一解析成同一个执行描述，注册、响应、审计均消费；事实来源、写入目标、权限断言和实际回读对应，不能只检验非空字符串。 |

上表区分已确认的结构问题与尚待运行时证明的影响。sudo 存在、Handler 数量或 HTTP
公开认证标记本身不自动等于漏洞；必须追踪具体授权、目标范围和实际执行链。

### 8.3 Handler 的目标职责标准

Handler 数量减少不是独立完成指标；有独立业务/协议契约的 Handler 可以保留。
Handler 是公开协议适配与执行编排边界：校验输入、取得已绑定执行上下文、调用唯一
事实所有者、输出统一结果。模型约束、状态流转、计算规则和领域不变量归模型/领域服务。
聚合投影可调用多个事实源，但不能产生第二套模型、权限或状态语义。

| 操作类型 | 目标执行路径 | Handler 处置 |
| --- | --- | --- |
| 普通对象查增改删 | 已闭合 generic intents → NativeOperationProxy → ORM | 模型身份作为参数/契约数据；核实仅包装 CRUD 的专用 Handler 后收敛，不新增模型名单。 |
| 单据业务动作 | 新鲜原生动作身份 → execute_button → 模型方法 | 提交、审批、作废等由模型拥有；避免每个模型每个按钮再造公开 Handler。 |
| 聚合查询/页面投影 | 明确的查询 intent → 投影服务 → 授权事实源 | 有独立返回契约才保留；同一数据的 open/enter/fetch 别名和重复投影先对账再合并。 |
| 配置生命周期 | 明确配置 intent → 配置模型/服务 | 保留发布、回滚、校验等语义；分离读取与写入效果，验证配置角色和目标作用域。 |
| 协作与文件 | 明确协作/文件协议 → 原生 mail/attachment 或受管服务 | 保留其专用权限、流式数据和配额约束；文件读取中的派生附件写入要显式声明。 |
| 认证与平台运维 | 受管专用协议及真实控制面职责 | 与租户业务操作分开；身份边界和例外须可验证。 |
| 别名、旧入口、未实现占位 | canonical alias 或显式退役/不可用 | 别名不另建 Handler；不以 accepted=true 冒充完成模型业务动作。 |

统一执行描述至少应包含：canonical intent、aliases、所属模块和产品层、family、
输入/输出契约、事实来源、执行目标、operation/effect、授权策略、公司/项目/租户上下文
绑定、事务与幂等策略、生命周期状态及替代入口。它应从所属代码/配置声明生成并由
现有注册表发布；不再维护一份手工同步的平行 Handler 名单。

职责与副作用是两条维度。例如配置查询仍是 configuration_lifecycle，但 effect=read；
配置发布 effect=write。多操作协议必须根据已经校验的 operation 解析效果，未知操作
拒绝执行；不可把任意请求 params.op 当作降级写权限或跳过回滚的依据。
业务事实写入与缓存、审计、派生文件等技术副作用也要区分，后者须声明唯一所有者和
权限/事务边界；不能通过标为只读来隐去实际写入。

### 8.4 创建与编辑的统一维护标准（所有者确认）

创建与编辑共用模型、字段声明、表单布局、约束和执行框架；仅在确有差异时按明确的
创建/编辑模式声明字段默认值、可编辑性和展示规则，不建立两份独立维护的模型或表单。
权限决定当前操作是否允许，不能推导、替换用户请求的操作身份。

- 创建使用 `api.data.create`，检查创建权限并调用 ORM create。
- 编辑使用 `api.data.write`，必须绑定有效记录 ID，检查写权限、记录规则及模型状态约束后调用 ORM write。
- 两个操作可以共享内部实现，但不能互为 alias；注册、鉴权、事务、幂等和审计保留各自 canonical identity。
- 已选定 Handler 后，`INTENT_TYPE` 是执行身份权威；载荷 `intent` 只可与正式身份或已声明别名匹配。基类在权限和业务执行前拒绝不匹配身份，将合法别名规范化；普通创建/编辑共享实现也必须拒绝跨操作载荷，不能让直接调用改变操作。
- 页面按当前模式消费后端权限与字段契约；隐藏按钮不代替后端授权。配置不得放宽模型约束。
- 缺少编辑权限、记录不存在或 ID 缺失必须明确拒绝，不得自动创建；创建权限也不能替代编辑权限。
- 统一入口如承载多个操作，必须显式验证 operation；任意请求参数不能把写操作降为只读。

上述是配置与实现标准；实际生效需同时验证后端契约生产、前端消费和模型执行/拒绝，
仅声明配置项或增加 Handler 元数据不算完成。

### 8.5 业主业务域及产品发布边界（所有者裁定）

业主不能简单归为施工企业内部角色。它是高于具体企业定制的业务域，可以按独立行业
扩展组织；但独立业务域不等于已经决定拆成独立产品发布，也不增加 P0-P4 之外的新层级。
P0 提供共同机制，行业业务域拥有各自事实与流程，P2 承载具体企业差异，P3 承载配置。
业务域、企业租户、用户角色三个维度必须分离；产品层级不授予跨企业数据访问权限。

本轮保留业主独立模块、注册及启用边界，只验证域隔离与准确的不可用语义。
业主具体业务功能尚未完善，不要求本轮补建付款、审批、项目经营闭环，也不以其缺失
阻断公共执行链路收敛。注册的预留入口不得返回虚假的 accepted=true 或业务成功；
能力目录应明确尚未开放，并在实际业务实现及授权验证完成后再标为可执行。

产品组织方式另行分析：同一产品按不同行业角色组织、共享平台按能力包组合发布、
独立产品分别发布。依据核心事实与业务闭环、模型流程差异、数据协作、采购交付和
发布节奏决策；当前架构保留选择空间，不提前绑定其中一种方案。

### 8.6 执行顺序与退出条件

1. **全量对账与身份统一**：建立源声明、安装态注册表、aliases、已发布调用方、执行目标
   的对应关系；先解决 bootstrap 冲突，区分死代码、真实别名、占位和已发布能力。
2. **执行描述收敛**：明确 family 与 operation/effect，去掉未知即只读；统一权限、预览、
   事务和响应对该描述的消费。迁移已有声明并补负例，再启用严格门禁。
3. **按事实所有者整理 Handler**：逐项决定保留、合并、下沉或退役；优先处理原生动作
   的重复封装、直接 ORM/提权写入、跨 Handler handle 调用和占位成功。
4. **完成入口与例外收口**：迁移已登记四路由，加上门户遗漏入口及 pack 例外重新定责；
   调用方、权限、事务、返回契约及回归一起迁移。
5. **验证同一条真实链**：实际角色经真实入口运行，证明允许/拒绝、公司/项目/租户范围、
   成功提交与失败回滚、重复请求语义、动态模块启停和缓存失效、旧入口失效与新入口可用。

完成标准是安装态所有公开操作都有唯一身份、事实所有者、权限链、效果和事务边界；
分类矛盾、未经授权写入、旁路执行、无实际执行的成功响应及声明未被消费均为阻断项。
静态守卫通过、Handler 全部分到类别、单元测试通过、四条路由清零均不能单独代替这一结论。
本地精准验证、精确 HEAD PR 集成与精确 main 发布资格仍分层记录；不授权部署或持久数据迁移。


### 门户运输层归属（2026-12-02）

门户行业契约由 P1 `portal.lifecycle.contract` Handler 调用唯一生命周期投影服务，经 P0 intent 的身份、权限、响应边界返回。可选门户模块负责页面呈现与认证桥接，不再拥有独立 `/api/portal/contract` 业务 API 或另一份行业投影服务。`page_carrier` 仅标识 `/portal/` 页面载体；认证桥接仍为 authentication，API 不可冒充页面载体。运输守卫扫描 `addons/*/controllers` 和 `customer_addons/*/controllers`，新增模块不能绕过声明检查。分类不授予权限，不替代运行态认证、ACL 或实际副作用检查。


### Handler 职责声明的生效标准（2026-12-02）

每个可注册 Handler 必须在自身或同职责的基类显式声明 `EXECUTION_FAMILY`，取值仅限已有八种正式职责。注册器调用声明校验；缺失、非法值、普通 generic operation 与其固定职责冲突、显式非投影权威却声明 projection_read，均拒绝注册。不得按 intent 名、SOURCE_KIND 字符串或 NON_IDEMPOTENT_ALLOWED 推断缺省职责，也不得将未知操作静默归为只读。闭合的 generic CRUD/button 协议仍有自身固定职责约束。

此字段回答执行器负责什么，不授予角色权限、不证明纯读，也不替代实际动作效果和事务策略。配置读写可以共用配置职责；协作读写可以共用协作职责；文件导出即使不修改业务事实也可能生成附件。`NON_IDEMPOTENT_ALLOWED` 的重放含义不能替代效果声明。安装态校验遍历每个公开名称及其 canonical/alias 所有者，源码目录盘点仅作为补充，不能替代安装与启用事实。


## 9. 验证职责与证据执行边界

本轮验证核心是声明事实、统一执行、权限/事务边界和实际回读；不能用检查数量或日志长度替代这些保证。

| 边界 | 声明与执行责任 | 有效证据 | 不承担的责任 |
| --- | --- | --- | --- |
| P0/P1 源码正确性 | 所属模块声明与隔离定向测试；完整模块集成由 PR 车道执行 | 当前源码、非零结果、原始日志与输入身份 | 持久业务库数据完整性 |
| P4 同轮执行 | 按真实 Make 直接依赖复用已成功离线子目标 | 子目标结果/日志摘要、父目标实际命令、全源码冻结摘要 | 跨运行态检查复用或掩盖失败 |
| 跨轮复用 | 使用既有 clean 提交和受影响目标机制 | 原始回执保持不变；提交身份及相关输入可验证 | 把旧 dirty 回执改成 clean 或继承旧 SHA 的远端通过 |
| PR 集成 | 精确 HEAD/Base 的远端检查 | 所属模块、依赖集成、必需门禁终态 | 主线发布资格 |
| 主线完整验证 | 当前 main 六车道 | 同一 SHA/tree 的正式完整矩阵 | 产品部署和用户验收 |
| 数据验收 | 显式目标数据库、模块与数据责任 | 指定环境的只读审计或授权回读 | 普通源码选测的默认前提 |

同轮消重只作用于当前 run 的 checks 中明确声明 kind=offline、本执行已通过、直接声明且无不同目标变量上下文的 Make 前置目标。target 必须绑定真实 Make 入口，inputs 声明完整依赖；未声明 offline 默认不参与，不能根据 .unit 等名称推断。该配置经 execute_worktree 传入执行器才能生效，单独增加标签没有通过效力。父目标仍实际执行；每份前置证据关联原日志，不增加测试计数。递归 Make 不继承该抑制，运行态检查不进入消重集合。任何源文件（含治理与文档）在复用前变化即要求重新冻结。

已有证据索引保持一个 run。摘要说明核心保证、当前身份、实际执行/复用、未覆盖项；原始日志用于定位，不另建并行通过台账。退役执行源的守卫必须迁到实际所有者，不能将当前源改成可选以获得通过。行业全量守卫已发现的跨主题差异仍保留失败事实，不能借本节宣称全量审计完成。
