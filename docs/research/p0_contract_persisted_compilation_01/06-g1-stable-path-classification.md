# G1：稳定契约路径分类与共享边界

日期：2027-01-01
源码基线：`4a0b47accc72197921bb2abb37b7d3cb492c27d9`
样本：项目台账 Contract V2，三个授权角色和同一用户 A/B 公司
状态：路径分类完成；键寻址稳定程序表示已验证，S7 分节归属已实现；端到端收益尚未成立，
不批准直接持久化最终数组或新增最终契约模型。

## 1. 方法

对真实 Contract V2 做以下处理：

1. 调用既有 `contract_semantic_payload`，移除顶层 `meta` 和请求传输身份。
2. 递归展开对象和数组，精确记录路径、值类型和值 SHA-256；不保存原始业务值。
3. 对同一页面三个角色的路径集合求交集。
4. 区分：
   - 所有样本中都存在的共同路径；
   - 改值路径：路径存在但值不同；
   - 部分存在路径：至少一个角色没有该路径。
5. 对同一 owner 的公司 A/B 重复同样比较。

该结果描述实际最终契约，不依赖字段名猜测“哪些应该相同”。

## 2. 三角色结果

样本角色：

- 项目普通成员；
- 项目经理；
- owner。

修正验证夹具缓存污染后，路径并集为 4,185 条，其中：

- 三角色共同存在：4,038 条；
- 仅部分角色存在：147 条，占并集 3.5%；
- 共同路径中类型/结构一致：4,038 条；
- 共同路径中值一致：3,905 条，占共同路径 96.7%；
- 共同路径中仅值变化：133 条，占共同路径 3.3%。

### 2.1 按顶层 section

| Section | 共同路径 | 同结构 | 同值 | 改值 | 部分存在 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `layoutContract` | 1,933 | 1,933 | 1,817 | 116 | 95 |
| `actionContract` | 404 | 404 | 396 | 8 | 41 |
| `statusContract` | 103 | 103 | 98 | 5 | 10 |
| `dataContract` | 147 | 147 | 143 | 4 | 1 |
| `nativeActionContract` | 78 | 78 | 78 | 0 | 0 |
| `searchContract` | 1,330 | 1,330 | 1,330 | 0 | 0 |
| `pageInfo` | 10 | 10 | 10 | 0 | 0 |
| `pageComposition` | 7 | 7 | 7 | 0 | 0 |
| `fieldOwnership` | 1 | 1 | 1 | 0 | 0 |
| `runtimeContract` | 9 | 9 | 9 | 0 | 0 |
| `sceneEnvelope` | 16 | 16 | 16 | 0 | 0 |

## 3. 133 条角色变化路径的归属

角色变化路径集中在：

### 3.1 主体授权与动作可得性

代表性路径：

```text
/actionContract/actionRuleList/0/allowed
/actionContract/actionRuleList/0/authorizationAllowed
/actionContract/actionRuleList/0/enabled
/actionContract/actionRuleList/0/sourceTrace/0/reasonCode
/statusContract/globalStatus/effectiveRecordCapabilities/write
/statusContract/widgetStatus/2/auth
/statusContract/widgetStatus/2/readonly
```

这些是当前主体的授权/状态裁决，不能进入跨用户共享内容。后端必须按当前授权计算或实时复核。

### 3.2 原生 View 和角色配置形成的布局差异

代表性路径：

```text
/layoutContract/listProfile/columns/<index>
/layoutContract/listProfile/fact_columns/<index>
/layoutContract/listProfile/preference_policy/must_request_columns/<index>
/layoutContract/containerTree/0/widgetList/0/fieldCode
/layoutContract/containerTree/0/widgetList/0/fieldDescriptor/label
/layoutContract/containerTree/0/widgetList/0/widgetId
```

三个角色会得到不同的 label/widget，普通成员还少一个金额列。阵列索引会因权限过滤而移动，
因此不能在最终数组上仅按相同 `[index]` 复用；需要先按稳定身份重新寻址。

### 3.3 页面与数据摘要

代表性路径：

```text
/dataContract/dataMeta/fieldCount
/dataContract/dataMeta/sourceContext/formViewId
/dataContract/dataSource/primary/params/fields/1..4
/dataContract/dataSource/primary/params/order
/searchContract/defaults/order
```

其中一部分来自角色可见字段/视图选择，属于主体授权或有效配置结果；不能作为稳定产品值。

## 4. 147 条部分存在路径

这些路径说明三角色最终树并非同一键集合的不同值，而是不同结构：

- 角色看到的 button/action 规则数量不同；
- 部分 widget 的呈现、字典和动态属性不同；
- 状态条目数和 widget identity 不同；
- 部分动作规则、子视图、关系动作和约束 trace 只在部分角色出现。

因此不能采用以下方案：

1. 把一个角色最终 `containerTree` 原样保存后跨用户复用。
2. 只对最终数组做值级 diff 然后按 UID 覆盖少量字段。
3. 以数组索引或列表位置作为长期资产身份。
4. 把权限过滤后的缺项误判为“产品没有声明”。

可研究的稳定程序必须使用稳定身份：

- model/action/view/scene；
- 原生节点出现位置和 occurrence identity；
- field/action/widget 稳定 key；
- 表达式和依赖声明；
- 运行期按当前有效 View、授权、企业和记录事实筛选/叠层后再生成最终数组。

## 5. A/B 公司结果

同一 owner 的路径并集为 4,141 条：

- 两公司共同路径 4,114 条；
- 仅部分公司存在 27 条，全部位于 `layoutContract`；
- 共同路径结构全部一致；
- 4,109 条值一致，只有 5 条值变化。

5 条改值路径均为公司上下文：

```text
/dataContract/dataMeta/sourceContext/context/allowed_company_ids/0
/dataContract/dataSource/primary/params/context/allowed_company_ids/0
/nativeActionContract/actionScope/context/allowed_company_ids/0
/sceneEnvelope/context/allowedCompanyIds/0
/sceneEnvelope/context/companyId
```

这说明“产品结构可以在公司之间高度同形”具备真实数据基础。但本轮合成公司没有差异化企业页面
配置，因此该结果只证明公司是强制隔离维度，不证明公司专属业务配置能够共享；后续必须加入
差异化配置。

## 6. G1 分类结论

| 类别 | 当前判断 | 处理原则 |
| --- | --- | --- |
| 页面/模型/视窗身份 | 三角色一致，结构稳定 | 可进入产品发布资产 |
| 页面组合、字段所有权、运行机制声明 | 三角色一致 | 可进入稳定程序，但仍按产品版本绑定 |
| 原生动作目标/输入 schema | 身份部分稳定 | 决策结果另算；目标可编译，授权/可得性实时 |
| 活动布局骨架 | 受角色有效 View、字段策略和授权影响 | 以稳定 key 和表达式编译，不存最终数组 |
| 字段 label/列顺序/偏好策略 | 可随语言、企业和角色变化 | 企业配置/交付绑定，不作为产品值 |
| 动作授权、可得性、reasonCode | 随主体变化 | 严禁跨用户共享 |
| status 的 auth/readonly/required/capability | 随主体、企业和记录变化 | 运行期求值 |
| search defaults/order、saved filters | 随视图、语言和用户变化 | 运行期绑定 |
| data source fields/order/formViewId | 随有效 View 与权限变化 | 运行期按 View/授权绑定 |
| record data/domain/context | 随记录变化 | 不得持久化为稳定资产 |
| request/trace/integrity/meta | 每请求不同 | 最终交付阶段生成 |

## 7. 对目标架构的约束

研究结果进一步支持 D+B，但要求协议改造：

1. 产品发布资产保存“键寻址契约程序”，不能保存角色最终数组。
2. 程序中的每个节点有稳定身份和依赖声明，数组位置不作为身份。
3. 主体授权、企业配置、有效 View、记录事实和交付变换都在运行期按各自权威绑定。
4. 最终 Contract V2 仍是完整、自述和可校验的交付结果，不要求浏览器理解新程序内部细节。
5. 若某类授权闭包确实能共享最终子树，必须按安全签名单独证明；当前三角色证据不支持直接
   共享最终子树。

## 8. 键寻址阴影程序验证

为验证“能否先按稳定 key 抽取程序”，探针对各角色最终契约执行了只读 shadow extraction：

- 容器以 `containerId` 为 key；
- widget 以 `widgetId` 为 key；
- 动作优先以 `backendIdentity/sourceActionKey/actionKey` 为 key；
- 状态分别以 `widgetId/btnId` 为 key；
- 只抽取显式稳定白名单，动态属性和数组顺序不进入稳定声明；
- 缺失身份、同 key 声明冲突和角色专属成员全部显式报告。

### 8.1 身份覆盖率

项目页真实最终契约中：

- 容器、widget、动作均没有缺失身份；
- 页面稳定身份在三角色完全相同；
- 容器 key 为 1 个，三角色共有且声明无冲突；
- widget key 并集 15 个，其中三角色共有 14 个、角色专属 1 个；
- 动作 key 并集 3 个，三角色全部共有；
- 状态 key 并集 18 个，其中三角色共有 16 个、角色专属 2 个；
- 稳定白名单内没有声明冲突。

这说明大部分身份可以跨角色寻址，但同一身份下的完整最终声明仍含主体安全、状态和交付绑定，
不能把完整角色树直接当共同资产。

### 8.2 同 key 不等于完整最终声明

清理夹具后的三角色样本中，稳定白名单没有同 key 冲突；运行期绑定字段仍随角色变化，例如：

```text
/actionId
/actionKey
/sourceActionKey
```

`backendIdentity` 可以保持同一动作含义，但运行期分配的 `actionId/actionKey/sourceActionKey`
仍应作为本次绑定/交付映射。此前记录的 `window_action:469` 冲突来自被脏夹具污染的 PM
四列契约，不是干净原生契约的稳定声明冲突。

因此稳定程序不能只采用“key → 整份节点对象”。至少需要：

1. 稳定身份；
2. 稳定不变量字段；
3. 条件/上下文声明；
4. 运行期绑定字段；
5. 兼容性/冲突检查。

### 8.3 A/B 公司阴影结果

同一 owner 的公司 A/B：

- 页面身份、1 个容器、15 个 widget、3 个动作和 18 个状态 key 全部一致；
- 共同稳定声明无冲突；
- 公司差仅存在于已识别的上下文值，不在实体身份。

公司维度比角色维度更适合共享稳定程序结构，但真实企业差异化配置仍未进入本轮样本，不能据此宣称
所有公司配置都可共享。

### 8.4 干净样本的扩展程序无损重建

扩展程序覆盖 page、container、widget、action，以及 `nativeActionContract`、动作 target/schema、
`searchContract`、非记录型 `dataContract`、`runtimeContract`、`fieldOwnership` 和
`pageComposition` 的稳定骨架。清理验证夹具后，完整重建结果为：

| 指标 | 干净三角色结果 |
| --- | ---: |
| 稳定声明叶值 | **1,619** |
| Page 声明 | 1 key / 1 variant |
| Container 声明 | 1 key / 1 variant |
| Widget 声明 | 15 keys / 15 variants |
| Action 声明 | 3 keys / 3 variants |
| Section 声明 | 6 keys / 6 variants |
| Owner overlay 叶值 | 2,554 |
| 项目经理 overlay 叶值 | 2,600 |
| 项目普通成员 overlay 叶值 | 2,489 |
| 三角色 roundtrip | 全部相同 |

三角色原始与重建 SHA-256：

| 角色 | 原始 SHA-256 | 重建 |
| --- | --- | --- |
| owner | `3818d2514021fcec…` | 相同 |
| 项目经理 | `6aa295be18544601…` | 相同 |
| 项目普通成员 | `6ae6f9d9733e7c41…` | 相同 |

这证明“键寻址程序 + 角色 overlay”可以无损表达真实 Contract V2。它也说明即使加入声明的
稳定骨架，仍有 2,489～2,600 个 overlay 叶值；当前收益仍是表示能力，不是运行期性能收益。

### 8.5 对旧污染结果的撤销

初轮曾得到“最小 119 叶、扩展 1,631 叶、项目经理 overlay 966 叶”以及仅 2 个共同 widget
等结果。后续追踪证明，当时项目经理契约受验证夹具脏 ORM cache 影响，被降级成四列，占用了
大量稳定的虚假差异预算。上述数字不得继续用于共享边界或收益估算。

当前应以本节 8.4 和原始日志
`.runtime/test-baseline/1798759643004242829/odoo.log` 中的干净三角色结果为准。该修正也说明：

- 项目经理正常使用 15 个 widget，不能作为角色专属节点；
- 14/15 个 widget 身份和全部 3 个动作身份可以跨三角色寻址；
- 最终动态声明仍广泛存在，不能因此把身份可共享等同于整份节点可共享；
- 反演 overlay 仍只用于证明表示无损，不能返回生产作为预编译实现。

### 8.6 Overlay 权威归属与首个独立绑定

对三个角色每个 overlay 叶值进行显式权威分类，三角色 `unknown` 均为 **0**。owner / 项目经理 /
项目普通成员的分类数量如下：

| 权威类别 | owner | 项目经理 | 项目普通成员 |
| --- | ---: | ---: | ---: |
| 有效 View | 1,100 | 1,111 | 1,082 |
| 有效 View 或企业呈现配置 | 737 | 737 | 702 |
| 主体安全/授权 | 221 | 222 | 213 |
| 运行期动作状态 | 166 | 164 | 163 |
| 动作声明/策略 | 233 | 269 | 233 |
| 数据源或主体上下文 | 66 | 66 | 65 |
| 发布/请求交付上下文 | 19 | 19 | 19 |
| 搜索 View 或用户偏好 | 3 | 3 | 3 |
| 程序引用元数据 | 9 | 9 | 9 |
| 未归属 | **0** | **0** | **0** |

这说明每个剩余 overlay 语义 slot 都可以回指一个现有事实所有者，不存在“只为填满最终契约”的无主
字段。大多数 overlay 成本集中在有效 View/企业呈现、主体安全和运行期动作状态，仍必须运行期绑定。

第一项独立生成已闭环：`sceneEnvelope` 不再从最终契约取值，而是直接由：

- 当前 actor 的已发布 route authority；
- 原始请求 params，包括原始 `view_type` 是否显式给出；
- 当前公司/context；
- 现有 `UiContractV2Handler._resolve_scene_delivery_envelope`；

独立生成。三角色以及 A/B 公司的生成值均与最终 Contract V2 中的 `sceneEnvelope` 逐值相同，
没有差异路径。A 公司 SHA-256 为 `68b2069c69b9acea…`，B 公司为
`707e1c8e0f49ae43…`。

该证据的作用边界：

- 它证明现有权威可独立生成 `sceneEnvelope`，不需要稳定程序或最终契约提供业务值；
- 它不证明有效 View、动作、状态、数据或搜索 overlay 已经可独立生成；
- 权威分类标签只证明归属明确，不等于跳过计算的性能收益。

### 8.7 有效 View 的首轮独立绑定

独立绑定从当前 Action 的首个有效 View 类型出发，重新调用现有原生源投影和 assembler 的
纯字段/Widget 投影函数，生成 list widget；最终契约只参与逐 Widget 对照。

结果：

| 样本 | 独立生成数 | 最终数 | ID/顺序一致 | 共同稳定字段一致 | 差异 |
| --- | ---: | ---: | --- | --- | --- |
| Owner / A 公司 | 15 | 15 | 是 | 是 | 完整 widget 对象动态字段不同 |
| 项目普通成员 / A 公司 | 14 | 14 | 是 | 是 | 完整 widget 对象动态字段不同 |
| Owner / B 公司 | 15 | 15 | 是 | 是 | 完整 widget 对象动态字段不同 |
| 项目经理 / A 公司 | 15 | 15 | 是 | 是 | 完整 widget 对象动态字段不同 |

结论：

1. `widgetId/fieldCode/widgetType/semanticType/capabilities` 可由当前有效 View 独立生成。
2. owner、普通成员和 A/B 公司可精确得到最终 widget 身份和顺序。
3. 项目经理在干净夹具下同样精确得到 15 个原生 widget 身份和顺序；四列属于读取失败后的通用
   回退，不是企业配置或角色结构。
4. 所有共同 widget 的完整对象仍因呈现/状态动态字段不同，不能把 `widgetId` 相同等同于完整声明相同。
5. 本轮仍调用了现有原生源投影和 Widget 投影函数，因此只证明独立绑定与权威分层，尚未证明已经
   跳过这些计算，不能登记性能收益。

### 8.8 原生读取失败后的降级 source

干净夹具修复后，项目经理首次请求与同身份 bypass 都是 15 列，语义同为
`6aa295be18544601…`；正常 persisted/fresh 等价已经成立。

但初轮异常暴露的缓存写入边界仍需保留为独立结论。受控探针只让项目经理 tree view 1518 的
第一次原生读取失败一次，结果如下：

- 首次请求降级为四列并以正常 `runtime_source` 写入；
- 同身份第二次请求命中该 source，继续交付四列；
- 同身份健康 bypass 得到十五列，但无法越过已有持久化 source；
- 三段 identity 均为 `5b2fa1db24ea…`，source token 均为 `039df66d3861…`。

完整证据见 `05-p0-04-current-main-contract-probe.md` 第 9.2 节及
`.runtime/test-baseline/1798759643004242829/odoo.log`。

后续影子录取门槛已经验证：故障 source 因 degraded、view fallback、列/schema/occurrence
缺失被拒绝；健康 source 因 15 列、15 个 schema、15 个 occurrence 一致被接受。该门槛只在
研究探针中执行，尚未修改正式缓存写入器。

这项结果改变的是预编译写入门槛，不是正常路径稳定性：

- 正常原生投影可重复，项目经理四列不得登记为企业配置、角色模板或稳定产品结构；
- 任一瞬时原生读取失败都可能被 PageAssembler 降级，而当前持久化边界未拒绝降级 source；
- 后续原型必须先验证原生视图成功、结构完整且未降级，再允许 source 或稳定程序落库；
- identity/source token 只能回答“来自哪份输入”，不能单独证明“这份输出足以成为权威基线”；
- 仅增加 TTL、扩大哈希或延长缓存寿命，不能阻止降级快照遮蔽之后恢复的健康投影。

### 8.9 原生 Odoo 是唯一参照，Contract V2 是统一承载

Shadow extraction 和产品投影函数重放都不能代替事实裁决。完整 widget 的独立重放曾调用
`_inject_business_operation_contract`、`_upgrade_contract_v2_field_descriptors` 和
`build_status_contract_v2`；这只能证明现有生产函数可被单独调用，若函数本身偏离原生事实，
会形成循环证明。因此后续以当前用户环境中的 Odoo 原生结果为参照：

- `ir.actions.act_window` 的有效 View 绑定；
- `Model.get_views` 返回的合成、继承并按当前用户组处理的 View arch；
- Odoo 模型字段元数据中的类型、标签、关系和选择项；
- View 上显式的 label、widget、optional 和 modifier 声明；
- 运行时 ACL、Record Rule、公司上下文和记录事实。

项目台账三角色的原生对账结果：

| 角色 | 原生 `get_views` | Contract 载体 | 列与顺序 | 显式声明 |
| --- | --- | --- | --- | --- |
| owner | 15 列 / 17.03 ms / 20 SQL | 15 列 | 完全一致 | 0 差异 |
| 项目经理 | 15 列 / 18.74 ms / 20 SQL | 15 列 | 完全一致 | 0 差异 |
| 项目普通成员 | 14 列 / 15.79 ms / 20 SQL | 14 列 | 完全一致 | 0 差异 |

“显式声明”核对标签、字段类型、原生 widget、optional、`column_invisible`、`invisible`、
`readonly` 和 `required`；三方样本均无差异。A/B 公司样本也保持一致。

同一 attempt 的完整 Contract 冷载体为 1,159～1,500 ms、914～1,010 SQL。该成本同时包含动作、
权限、搜索、状态、数据源和其他原生事实的读取与统一承载，不能把相对单次 `get_views` 的差值
全部归为契约整理成本。它说明下一步必须按原生事实切片测量，不能把不同职责混成一个“缓存
收益”。

由此确定本轮纠正后的定位：

1. Contract V2 只是 Odoo 原生事实的统一承载、校验与交付结构，不拥有第二套业务裁决。
2. 现有业务操作、字段描述和状态函数都是待验证的载体投影实现，不是独立权威。
3. 可预编译的是原生事实中稳定的载体部分；用户、角色、公司、授权、记录和业务状态仍由 Odoo
   原生机制在当前请求中裁决。
4. 性能收益应相对于每次重新读取原生事实、整理载体和组装 Contract 测量，不能用重新实现一套
   原生处理规则替代。

### 8.10 原生事实切片成本与共享分区

项目台账按动作、模型、View、ACL 和 Record Rule 分开清 Registry 缓存后采样。每个切片直接
调用 Odoo 自身 API，不在探针中重演规则：

| 原生切片 | 调用 | 单次耗时范围 | SQL |
| --- | --- | ---: | ---: |
| Action 声明 | `ir.actions.act_window.read(...)` | 6.5～8.4 ms | 11 |
| 模型字段元数据 | `project.project.fields_get()` | 18.0～23.1 ms | 21 |
| 用户有效 View | `project.project.get_views(...)` | 16.3～19.8 ms | 20 |
| ACL | `check_access_rights(...)` | 3.3～4.0 ms | 4 |
| Record Rule | `ir.rule._compute_domain(..., "read")` | 11.7～16.9 ms | 21～22 |

这些数字来自分开的清缓存切片，不能直接相加为一个冷请求成本；它们用于定位共享边界。
当前用户的有效结果哈希分区如下：

### 8.10.1 跨角色

| 切片 | 唯一哈希数 | 样本内可共享 | 结论 |
| --- | ---: | --- | --- |
| Action 声明 | 1 | 是 | 属于稳定载体候选 |
| 模型字段元数据 | 2 | 否 | owner/PM 相同，普通成员只取得 202 个字段；其余为 239 |
| 用户有效 View | 3 | 否 | 三角色 arch 分别不同 |
| ACL | 2 | 否 | owner/普通成员与 PM 的有效权限不同 |
| Record Rule | 3 | 否 | 三角色原生 rule domain 分别不同 |

“模型字段元数据”和“用户有效 View”不能只因为来自产品源码就跨用户共享。Odoo 会在
`fields_get` 和 `get_views` 中应用当前用户可见性；这些结果已经是用户作用域事实。

### 8.10.2 同一用户跨公司

同一 owner 在 A/B 公司中：

| 切片 | 唯一哈希数 | 公司间相同 |
| --- | ---: | --- |
| Action 声明 | 1 | 是 |
| 模型字段元数据 | 1 | 是 |
| 用户有效 View | 1 | 是 |
| ACL | 1 | 是 |
| Record Rule | 2 | 否 |

本轮合成公司尚未加入差异化企业页面配置；因此该结果只证明公司仍是 Runtime 事实输入，
不能据此认定企业配置可以共享。

分区结论直接约束预编译资产：

1. 可独立承载的稳定项必须有一个明确的原生切片和身份；Action 声明是当前已验证的跨角色候选。
2. 用户有效 View、模型元数据和 ACL 若是 Odoo 按当前用户计算的结果，必须保留用户作用域身份，
   不能改写成“产品结构”后跨角色共享。
3. Record Rule 同时依赖角色、公司和记录，不能进入可共享载体；运行时继续由 Odoo 计算。
4. 预编译后的载体读取仍必须调用 Odoo 当前的授权和记录规则；载体不得替代安全裁决。

### 8.11 最终 section 承载关系与载体读取影子

对最终语义 Contract 的所有顶层 section 重算哈希后，三角色分区为：

| Section | 角色唯一哈希数 | 跨角色相同 | 公司间相同 | 当前归类 |
| --- | ---: | --- | --- | --- |
| `pageInfo` | 1 | 是 | 是 | 原生 Action/模型身份 + 载体身份 |
| `layoutContract` | 3 | 否 | 是 | 用户有效 View + 载体布局 |
| `statusContract` | 3 | 否 | 是 | 运行时 ACL/Rule 与 modifier |
| `actionContract` | 2 | 否 | 是 | Action 声明 + 运行时授权 |
| `dataContract` | 2 | 否 | 否 | 原生字段声明 + 运行时数据 |
| `nativeActionContract` | 1 | 是 | 否 | Action/View 载体 + 公司交付上下文 |
| `searchContract` | 1 | 是 | 是 | 当前样本搜索声明；尚未覆盖用户过滤器 |
| `runtimeContract` | 1 | 是 | 是 | 载体传输机制 |
| `fieldOwnership` | 1 | 是 | 是 | 载体所有权索引 |
| `pageComposition` | 1 | 是 | 是 | 载体页面组合身份 |
| `sceneEnvelope` | 1 | 是 | 否 | 平台路由/公司交付信封 |

“跨角色相同”只表示当前样本中的整体载荷相同，不代替逐字段的权威绑定。例如
`nativeActionContract` 跨角色同哈希，但跨公司不同，仍包含交付上下文。

影子载体读取选取：

- `pageInfo`；
- 用户作用域 `layoutContract`；
- `nativeActionContract`；
- `runtimeContract`、`fieldOwnership`、`pageComposition`。

载体序列化为 57,241～59,105 bytes，随后内存读回，并继续调用 Odoo 当前：

- 用户组；
- Action ACL；
- 模型 read/write/create/unlink ACL；
- 当前公司和上下文；
- Record Rule domain。

结果：

| 角色 | 载体读回 + 当前权限/规则 | 完整重建 | 潜在差值 |
| --- | ---: | ---: | ---: |
| owner | 18.95 ms / 26 SQL | 1,150.73 ms / 1,010 SQL | 约 1.13 s / 984 SQL |
| 项目经理 | 18.06 ms / 26 SQL | 1,144.11 ms / 914 SQL | 约 1.13 s / 888 SQL |
| 项目普通成员 | 26.17 ms / 26 SQL | 1,430.63 ms / 957 SQL | 约 1.40 s / 931 SQL |

当前用户、公司和用户组作用域均与载体元数据相同，ACL 和 Rule 仍由 Odoo 计算。

该结果是下界潜力，不是可交付结论：

1. 影子路径只读回载体并执行运行权限/规则，没有重新组装最终的 status、action、data、search
   等运行时 section。
2. 影子路径没有调用 `get_views`，但尚未证明 View、继承、字段、Action 或代码版本变化时能
   立即失效载体。
3. 用户作用域 `layoutContract` 只能绑定到当前用户组身份；不能改写成跨用户共享产品结构。
4. 记录访问仍必须由 Odoo 对真实记录执行 ACL 和 Record Rule，本轮 record-free 数据不能外推。

### 8.12 完整最终 Contract 影子交付

为验证 section 边界能否合成完整最终响应，探针先序列化并读回以下载体 section：

- `pageInfo`
- `layoutContract`
- `nativeActionContract`
- `runtimeContract`
- `fieldOwnership`
- `pageComposition`

随后由当前完整生产器提供运行时 section：

- `statusContract`
- `actionContract`
- `dataContract`
- `searchContract`
- `sceneEnvelope`

最终结果按规范 JSON 逐路径对账：

| 角色 | 语义哈希相同 | 共同路径 | 改值/增删 | 结果 |
| --- | --- | ---: | ---: | --- |
| owner | 是 | 4,132 | 0 / 0 | 完全一致 |
| 项目经理 | 是 | 4,169 | 0 / 0 | 完全一致 |
| 项目普通成员 | 是 | 4,063 | 0 / 0 | 完全一致 |

这证明载体 section、运行时 section 和完整 Contract V2 的边界可以无损合并。首次对照出现 27 条 tuple/list
差异，统一做 API JSON 规范化后归零，说明差异属于 Python 容器形态而不是契约语义。

当前完整影子还不能计算实际收益：现有生产器仍同时重新计算了六个已经承载的 section。

报告明确标记了：

```text
runtime_provider_overproduced_carried_sections =
  fieldOwnership, layoutContract, nativeActionContract,
  pageComposition, pageInfo, runtimeContract
```

完整影子耗时：

| 角色 | 载体读回 | 当前完整生产器 | SQL |
| --- | ---: | ---: | ---: |
| owner | 约 0.5 ms | 1,230.68 ms | 998 |
| 项目经理 | 约 0.8 ms | 1,805.41 ms | 1,241 |
| 项目普通成员 | 约 0.4 ms | 1,235.31 ms | 944 |

因此当前结论只到“完整语义闭合”，没有到“性能收益”。下一步必须先定位运行时 section 的最小生产依赖，
避免调用已经由载体提供的六个 section 的生产函数，再重新测量完整路径。

### 8.13 生产者调用追踪与分节边界

对一次项目经理冷请求追踪五个生产者模块，共观察到 221 个不同函数。该样本启用
`sys.setprofile`，耗时被工具放大，不能用于性能比较；它只用于识别依赖边界。

关键分类：

| 类别 | 观察到的函数 |
| --- | --- |
| 混合单体入口 | `_assemble_unified_page_contract_v2`、`_assemble_ui_contract` |
| 已承载布局候选 | `_field_widget` ×15、`bind_layout_nodes` ×4、`bind_owners` ×2、`_finalize_layout_dsl`、`_upgrade_contract_v2_field_descriptors`、`_page_composition_contract` |
| 运行时 status | `_field_status` ×15、最后 modifier status hydration、字段策略状态、列表状态同步 |
| 运行时 action | 行/按钮动作、surface policy、Action View scope、action execution target、Action Window 与 entitlement |
| 运行时 data/search | `_ui_contract_data_source`、`_record_data_fields`、`_ui_contract_permission_rights`、`_ui_search_contract` |
| 跨 section 完整性 | `_assert_no_frontend_implementation_identity`，递归调用 4,450 次 |

`_field_widget` 与 `_field_status` 已分开，说明布局 widget 与运行时状态不是同一生产者；
但 `_field_rows` 同时服务二者，因此不能在尚未拆清依赖时简单跳过整段字段逻辑。

当前结构不能安全实现真正的 section-split 影子：

1. `_assemble_ui_contract` 一次调用同时生成 page、layout、status、action、data 和 search。
2. 若在测试中 monkeypatch 屏蔽布局逻辑，会连带破坏 status/data/search 的输入。
3. `bind_layout_nodes`、layout DSL 和 action binding 会在运行时 action 与布局身份之间建立引用，
   不能仅凭函数名判定全部可跳过。
4. 最终完整性校验跨越全部 section；载体 section 即使已预编译，仍需要证明运行时 section
   与之组合后没有重复 widget、悬空动作或错误 owner。

因此研究结论是：需要设计产品层的 sectionized producer 边界，而不是在探针里模拟一套接口。
候选边界至少分为：

- C1：已承载 core 的读取、解码和版本校验；
- R1：运行时 status；
- R2：运行时 action；
- R3：运行时 data/search/scene delivery；
- V1：组合后的最终完整性校验。

这些边界目前只是研究方案，不修改产品生产者。每个候选函数都必须先证明“只修改目标 section”
或明确产出跨 section 引用，才能从完整生产器拆出。

### 8.14 分节边界静态审计

在 221 个动态观测名称中，142 个是可静态定位的顶层命名函数。审计器解析 AST，直接提取每个函数
对 Contract section 的读取和写入，并把读取其他函数但无法仅靠直接访问证明边界的函数标为
unresolved，不做乐观归类。

结果：

| 分类 | 数量 |
| --- | ---: |
| 直接混合边界写入 | 3 |
| 有直接写入但存在间接依赖 | 15 |
| 间接调用或只读，边界未解析 | 121 |
| 没有直接 section 访问 | 3 |
| 已证明的清晰单边界函数 | 0 |

直接混合边界写入：

| 函数 | 直接读取 | 直接写入 | 涉及边界 |
| --- | --- | --- | --- |
| `project_v2_source_policies` | action、layout、status | action、layout | C1 / R2 |
| `_ensure_native_surface_policies` | action、layout、page、status | action、layout | C1 / R2 |
| `_assemble_ui_contract` | action、data、layout、page、runtime、status | nativeAction、runtime、search | C1 / R3 |

审计器自身的正反例覆盖：

- 正例：只读 `layoutContract`、只写 `statusContract`，能识别为 R1。
- 负例一：函数没有显式 section 访问但调用 `helper(contract)`，必须标为 unresolved。
- 负例二：同一函数直接写 `statusContract` 与 `actionContract`，必须识别为 mixed。

当前结论：

1. 不能根据函数名称把现有生产器直接截成 C1/R1/R2/R3/V1。
2. 三个直接 mixed writer 必须拆分，或显式返回跨 section reference/变更声明。
3. 15 个间接 writer 必须递归解析调用链，证明最终写入集合后才能分配边界。
4. 121 个只读或间接函数不能自动归为“无副作用”；仍需调用图证明。
5. 在任一函数边界未闭合前，不进入 section-split 实现，也不登记性能收益。

### 8.15 同模块递归调用闭包

在直接访问审计上增加同模块调用闭包，沿入口函数递归合并被调用函数的传递读写集合。
跨模块或无法在 AST 中解析的调用继续保留为 unresolved。

传递分类结果：

| 分类 | 数量 |
| --- | ---: |
| 清晰 C1 边界 | 4 |
| 清晰 R1 边界 | 1 |
| 传递后跨多个边界 | 6 |
| 只写一个边界，但外部调用未解析 | 13 |
| 间接调用或只读，无法证明写入集合 | 107 |
| 无直接 Contract section 访问 | 11 |

已证明的清晰写入候选：

| 函数 | 写入 section | 边界 |
| --- | --- | --- |
| `normalize_component_registry_entries` | `layoutContract` | C1 |
| `normalize_layout_hints_entries` | `layoutContract` | C1 |
| `set_v2_container_tree` | `layoutContract` | C1 |
| `_inject_collaboration_runtime_contract` | `runtimeContract` | C1 |
| `set_v2_widget_status` | `statusContract` | R1 |

这五个函数没有观察到未解析外部调用，可作为分节接口的首批纯写入操作单元；但调用方仍可能
把不同边界的函数串在同一个入口中，因此还需要约束入口组合。

传递后确认的 mixed writer：

- `normalize_final_layout_contract`：layout + status。
- `project_v2_source_policies`：action + layout + status。
- `_assemble_ui_contract`：action + layout + nativeAction + runtime + search。
- `_assemble_unified_page_contract_v2`：覆盖 8 个 section。
- `_ensure_native_surface_policies`：action + layout。
- 标准入口 `assemble_unified_page_contract_v2`：覆盖 8 个 section。

其余 13 个单边界写入函数需要解析外部调用，例如 status policy apply、layout normalization、
descriptor upgrade、action merge、page composition 和 modifier hydration。当前只能确认直接
写入集合，不能认定没有间接副作用。

合成调用链验证：

- `entry -> helper`，helper 写 status/action 时，入口被正确判为 mixed。
- `entry -> external` 无本地定义时，入口保留 unresolved external，不乐观归类。

### 8.16 imported helper 契约闭合

递归闭包中剩余的 6 个“单边界写入但外部调用未解析”函数，已逐项审查 imported helper：

| 函数 | 外部 helper 事实 | 修正结果 |
| --- | --- | --- |
| `normalize_post_projected_container_tree` | `declare_container_columns(node)` 写入 layout node | 升级为 layout + status mixed |
| `_merge_action_rules_by_backend_identity` | `intersection` 是只读集合操作 | 清晰 R2 |
| `_upgrade_contract_v2_field_descriptors` | Odoo model browse/metadata 与 `selection_display_values` 均只读 | 清晰 C1 |
| `hydrate_final_action_modifier_status` | `native_modifier_values(contract)` 只复制 `dataContract` | 清晰 R1 |
| `hydrate_final_layout_modifier_status` | 同上 | 清晰 R1 |
| `project_runtime_business_actions` | `normalize_runtime_business_actions` 返回新 row copies | 清晰 R2 |

只有函数漏出的全部 unresolved 名称都出现在显式 helper 契约中时才重新归类，否则保持
unresolved。

更新后的传递分类：

| 分类 | 数量 |
| --- | ---: |
| 清晰 C1 | 8 |
| 清晰 R1 | 6 |
| 清晰 R2 | 3 |
| 已确认跨边界写入 | 7 |
| 只写单边界但外部调用未解析 | 0 |
| 间接调用或只读，尚未证明 | 99 |
| 直接只读 | 1 |
| 无直接 section 访问 | 18 |

当前 7 个 mixed writer：

1. `normalize_final_layout_contract`：layout + status。
2. `normalize_post_projected_container_tree`：layout + status。
3. `project_v2_source_policies`：action + layout + status。
4. `_ensure_native_surface_policies`：action + layout。
5. `_assemble_ui_contract`：多 section 单体。
6. `_assemble_unified_page_contract_v2`：多 section 单体。
7. `assemble_unified_page_contract_v2`：多 section 标准入口。

后三者可以作为显式 O1 “组合编排器”保留跨边界，但必须只能调用分节 producer，不能自己写
section。前四个需要拆分：

- layout/status 两个 normalize；
- action/layout surface policies；
- action/layout/status source policies。

下一步优先解决这 7 个 mixed collector；随后对 99 个只读/间接函数按“是否收到 Contract 或
section 对象”继续闭合，未收到 Contract 的纯辅助函数不得自动提升为分节接口。

### 8.17 alias-aware 写入分析与 path 边界

前两轮的 section 级分析只能识别 `contract["statusContract"]` 这类直接顶层访问，漏掉了：

```python
status = contract.get("statusContract")
rows = status.get("widgetStatus")
rows.append(...)
```

加入 section alias 传播和可变方法识别后，合成 `alias -> rows.append` 用例被正确识别为
`statusContract` 写入。实际函数分类随之变化：

| 分类 | 数量 |
| --- | ---: |
| 清晰 C1 | 10 |
| 清晰 R1 | 6 |
| 清晰 R2 | 2 |
| mixed | 20 |
| 单边界写入但外部调用未解析 | 1 |
| Contract-passing 间接入口 | 2 |
| 非 Contract helper 未解析 | 42 |
| 本地间接/只读链 | 40 |
| 无直接 section 访问 | 18 |

20 个 mixed 并非都是坏边界。大量运行时动作函数会同时写：

- `actionContract`
- `statusContract.buttonStatus`

例如 `_append_actions`、各 `_append_*_action`、`_merge_action_rules_by_backend_identity`、
`hydrate_final_action_modifier_status` 和 `project_runtime_business_actions`。
这说明 section 级边界太粗，应改为 path 级：

- R2：`actionContract` + `statusContract.buttonStatus`
- R1：`statusContract.widgetStatus/globalStatus/containerStatus/selectorStatus`
- C1：layout/nativeAction/runtime/ownership/composition
- R3：data/search/scene

按此设计，上述动作函数可直接归入 R2，不再需要人为拆掉 action 与 buttonStatus 的原子更新。

剩余外部依赖：

1. `_enforce_single_effective_primary_action` 调用 `native_modifier_values(contract)`；该 helper
   已证明只读取 `dataContract`。闭合后它是清晰 R2。
2. `_published_version_ref` 调用 `resolve_published_version_ref`，需按版本发布权威继续解析。
3. `seal_runtime_contract` 调用打印动作、保存搜索刷新、版本解析、最终 seal 与交付要求验证；
   它是 contract-wide 的 V1 最终封存入口，不应冒充单 section producer。

因此下一阶段不再维持 section 级 mixed 数，而是建立 path 级边界和组装顺序。

### 8.18 path 级边界审计结果

规范化为 `section.path` 后，结果从 section 级 20 个 mixed 收敛为：

| path 分类 | 数量 |
| --- | ---: |
| 清晰 C1 写入 | 8 |
| 清晰 R1 写入 | 3 |
| 清晰 R2 写入 | 9 |
| 清晰 R3 写入 | 1 |
| path mixed | 4 |
| Contract-passing 顶层入口 | 4 |
| 单边界写入但 unresolved | 0 |
| V1 待提取 | 1 |
| 本地间接/只读链 | 50 |
| 非 Contract helper | 44 |
| 无 section 访问 | 18 |

清晰 R2 已包含多个关键动作生产者，例如 `_append_actions`、
`_append_standard_form_save_action`、`_merge_action_rules_by_backend_identity`、
`project_print_actions` 和 `reconcile_form_persistence_action`。它们同时写
`actionContract` 与 `statusContract/buttonStatus`，现在被识别为同一 R2 边界。

剩余 4 个 path mixed：

1. `normalize_post_projected_container_tree`：layout + status。
2. `project_v2_source_policies`：layout + action。
3. `_ensure_native_surface_policies`：layout/listProfile + action surface policies。
4. `hydrate_final_action_modifier_status`：完整 status + buttonStatus 路径混合，需要进一步
   把 status 写入收窄到 `statusContract/buttonStatus`，或显式声明 R1/R2 顺序。

剩余 4 个 Contract-passing 入口：

- `_assemble_ui_contract`
- `_assemble_unified_page_contract_v2`
- `assemble_unified_page_contract_v2`

这三者是 O1 组合编排器候选，必须只组合 C1/R1/R2/R3/V1，不应自己写 section。

- `_project_native_view_widget_payloads`：通过 `call_extension_hook_first` 接收扩展响应，
  需要定义 extension contract，明确允许写的 widget/layout/status 路径。

`seal_runtime_contract` 已标为 `v1_contract_wide_requires_extraction`。它会调用打印动作、
保存搜索刷新、版本解析、最终 seal 和交付要求验证，不能继续作为一个“单边界函数”使用。

至此，单边界写入但外部调用未解析的函数为 0。下一步工作应从广谱审计转入明确的架构拆分：

- 定义 O1 组合编排器；
- 拆 4 个 path mixed；
- 定义 widget payload extension contract；
- 从 `seal_runtime_contract` 提取纯 V1 验证/封存与运行时动作 side effect。

## 9. 下一阶段清单（后续执行记录）

在 G1 结果上建立最小键寻址样本：

1. 只选项目台账。
2. 影子门槛已证明能拒绝一次性读取失败 source、接受健康 15 列 source；后续若进入实现阶段，
   必须保持当前研究边界，在产品写入器接入前再取得明确授权。
3. 已建立 section 级原生事实映射；下一步把映射细化到字段级，区分直接搬运、载体整理、运行时
   原生事实和无原生依据的二次计算。
4. Action 等样本内同哈希切片可进入稳定载体候选；用户有效 View、模型元数据、ACL 和 Rule
   必须保留其原生作用域，不把自定义状态求值、角色过滤、企业覆盖或记录判断复制成第二套事实。
5. 调用追踪已完成：生产器是跨 section 单体，`_field_rows`、layout binding 等函数存在共享依赖，
   无法在当前接口上安全构造纯测试侧 section-split 影子。
6. 已证明现有函数中没有清晰单边界。先为 3 个 mixed writer 与 15 个 indirect writer 定义显式
   section 输入、输出、cross-section reference 和失败条件；再递归闭包 121 个未解析函数。
7. 只有所有追踪函数的读写集合可证明后，才能进入独立的分节生产者实现任务。
8. 只有新的分节生产器实现并证明运行时原生授权、失效身份和完整语义后，才允许把当前约
   1.1～1.4 s 下界转成实际收益。
6. 任一 section 若仍需要运行完整 Contract 生产器才能获得，标记为“尚未载体化”，不得宣称
   预编译收益。
7. 在降级拒绝门槛、原生事实逐项对账和语义闭包完成前，不接正式交付、不新增表、不修改缓存
   身份。

## 10. S8/S9 最终收口

上述后续工作已连续执行到 S7/S8/S9：

- S0～S7 已为真实分节函数建立可递归演算的写入归属，并把三个顶部入口改为只做组合编排；
- S8 的真实 final attempt `1798783694701521734` 对五个 record-free 页面、付款记录详情、
  三角色、A/B 公司、第二 Odoo 进程、企业配置、撤权、Record Rule 和原生 View 修改完成非零
  对账；
- 最终语义摘要、原生显式字段声明与列顺序均无未解释差异；
- 撤权、拒绝性 Record Rule 和 View 修改均在保留热缓存时立即阻止旧结果，说明当前运行时权威
  没有被最终的进程内缓存绕过。

但 S9 仍给出负向收益裁决。当前完整运行时生产器虽然已拆分 ownership，却仍对三个角色全部重复
生产 6 个 carried section：

| 角色 | 完整运行时生产 | 载体解码 | 重复 carried section |
| --- | ---: | ---: | ---: |
| owner | 1,553.9 ms / 1,041 SQL | 0.6 ms | 6/6 |
| 项目经理 | 2,290.5 ms / 1,285 SQL | 0.9 ms | 6/6 |
| 项目普通成员 | 1,609.1 ms / 988 SQL | 0.4 ms | 6/6 |

完整影子合并后的所有语义路径相等，但当前路径没有省掉 carried-core 计算，因此没有已实现 CPU 或
SQL 收益。G2（现有资产承载）和 G4（收益）仍未通过，不能把 57～59 KB 载体的理论解码成本写成
持久化收益，也不能据此切换正式交付或新增最终契约表。

下一项唯一可执行任务是测试侧 S9-R1：只对项目台账构造独立运行时装配路径，从载体读取六个 carried
section，实时执行当前 Odoo 身份/ACL/Rule/公司验证和 R1/R2/R3/V1；只有逐路径零差异且达到
端到端 P95 下降 40%、SQL 下降 50% 后，才允许继续数据库持久化设计。
