# AUTO-SCENE-ORCHESTRATION-01

## 1. 目标

本专题把“逐个场景维护映射”改为“从 Odoo 已安装事实自动发现、建立关系并编译场景”。

正式链路保持：

```text
Odoo installed facts
  -> atomic capability discovery
  -> relation graph
  -> atomic scene identification
  -> composite inference
  -> Contract V2 compilation
  -> frontend consumption
```

`SceneShellCompiler` 保留原生入口包装职责；`product_menu_source` 继续作为产品入口事实来源之一；
`scene_provider_registry` 只负责显式 scene content provider；Contract V2 仍是唯一正式交付契约。

## 2. 当前代码事实

当前静态映射集中在：

- `CAPABILITY_ENTRY_SCENE_MAP`：52 项 capability 到 scene 映射；
- `CAPABILITY_ENTRY_NATIVE_TARGETS`：41 项 capability 到原生 menu/action 映射；
- `EXECUTION_SOURCE_SCENE_MAP`：3 项 model 到 scene 映射，并对未知 model 静默回退
  `projects.list`。

这三张表不能继续作为长期能力发现机制。尤其 `EXECUTION_SOURCE_SCENE_MAP` 的默认回退会把
“没有证据”误判成一个有效场景，必须改为 fail-closed。

现有可复用事实源：

1. Odoo 已安装模型、字段、关系、Action、View、Menu、ACL 和 Record Rule；
2. `product_menu_source` 的 Odoo XML 产品入口事实，当前解析为 11 个中心和 97 个二级入口；
3. `scene_identity` 提供的稳定原生 Scene 身份；
4. Contract V2 的原生 Action/View/字段投影；
5. `scene_provider_registry` 的显式内容 provider 定位能力。

历史 `navigation_capability_inventory_v1` 仍可作为背景证据，但其源 revision 不是当前 main，
不能冒充当前运行态结论。

## 3. A01：原子能力发现

### 3.1 单一能力封套

每个原子能力至少包含：

```text
capability identity
+ native family
+ module/model/action/menu/view/field references
+ permission summary
+ execution contract
+ presentation contract
+ readback contract
+ evidence references
+ maturity and reason codes
```

不能用一个“Action 类型判断”覆盖所有能力。Window Action、对象按钮、Server Action、
Client Action、Report、URL、Wizard、Search、导入导出、附件协作和投影读取分别属于不同能力族。

### 3.2 身份优先级

1. 精确 Action XMLID；
2. 精确 Menu XMLID + Action XMLID；
3. `product_menu_source` 已声明的精确 scene-entry target；
4. 同一次请求中可唯一反解的 runtime menu/action ID；
5. 唯一 model + view mode claim；
6. 无法唯一证明时 fail closed。

禁止依据中文标签、模型名前缀、前端路由名或任意数据库 ID 猜测能力身份。

### 3.3 发现结果

A01 不创建场景，只产出：

- 原子能力清单；
- 缺失/歧义/不支持原因码；
- 稳定证据引用；
- 可被 A02 消费的 model/action/view/menu 节点。

## 4. A02：业务关系图

### 4.1 图节点

`module`、`model`、`field`、`action`、`view`、`menu`、`scene`。

### 4.2 图边

- `model_has_field`
- `field_targets_model`
- `field_has_inverse`
- `action_targets_model`
- `action_uses_view`
- `menu_opens_action`
- `scene_claims_native_target`
- `scene_uses_model`

每条边必须携带来源路径、稳定身份和证明方法。

### 4.3 关系强度

强关系：

- `many2one`
- 有唯一 `inverse_name` 的 `one2many`
- 显式 `_inherits`

中等关系：

- 有声明 relation 的 `many2many`

弱关系：

- `reference`
- `many2one_reference`
- 只能靠标签或命名推断的关系

首轮只允许强关系和中等关系参与 Composite 候选；弱关系只进入诊断，不能生成页面。

### 4.4 编排约束

- 两个原子场景共享模型，不等于可以组合；
- scene target claim 必须唯一，别名不得声明身份；
- 组合后的每个成员仍保留真实原生 Action/View/权限语义；
- 权限、Record Rule、公司范围和业务状态由原有业务层裁决，关系图不重新计算；
- 初始关系深度最多两层，更宽闭包需要额外证据；
- 任何歧义都返回原因码，不自动选择。

## 5. A03-A06 后续边界

### A03 原子场景识别

从具有完整原生身份的能力生成 Atomic Scene。只有 `MATURE` 能力可以进入交付；缺失能力保留
诊断身份，不通过静态表补齐。

### A04 Composite 推断

只在强/中等关系图和唯一 scene claim 下形成候选。不得恢复 SC-CLOSE-02 删除的 Composite
页面生产机制，也不得把工作台聚合重新定义成持久业务页面。

### A05 Contract V2 编译

自动生成的 Scene 描述继续交给 Contract V2 单一编译器。原生 Action 仍走原生 delegate，
Report/Client/URL/Server Action 等需要各自执行封套和消费能力，不能被统一伪装成 Window Action。

### A06 增量失效

事实指纹至少覆盖：

- 已安装模块及版本；
- model/field 关系；
- Action/Menu/View 身份与目标；
- ACL/Rule 摘要；
- product-menu 绑定；
- canonical scene target claims；
- Contract 编译器版本。

模块升级或任一事实变化只失效受影响节点及其邻接场景；无法证明影响范围时扩大所属闭包，不能
沿用旧场景发布快照。

## 6. 首批验收域

只使用现有产品事实，不新增业务标签：

| 产品中心 | 当前产品入口数 | 验证重点 |
| --- | ---: | --- |
| `construction.center.project` | 13 | 项目、任务、生命周期和原生执行入口 |
| `construction.center.contract` | 8 | 合同模型、审批按钮、履约与项目关系 |
| `construction.center.cost` | 4 | 成本、计量、结算与导入/批量命令族 |
| `construction.center.finance` | 14 | 付款、财务动作和跨模型关系 |
| `construction.center.administration` | 8 | 公司、部门、岗位、角色和权限入口 |

入口数量来自当前 `product_menu_source` 解析结果，只是发现输入规模，不是场景完成数量。

## 7. 第一阶段验收

A01/A02 完成条件：

1. 当前事实来源和静态映射负债有机器可读清单；
2. 身份优先级、原因码和关系强度明确；
3. 弱关系和歧义不能生成场景；
4. 不新增逐场景静态映射；
5. 可用合成事实快照测试纯发现/关系算法，不连接数据库；
6. 首批五个业务域能列出可发现输入和未解决缺口；
7. 不生成、不发布、不部署任何新场景。

## 8. 实施进度与顺序

已完成：

1. 纯数据事实标准化；
2. 原子能力发现器及稳定身份/原因码；
3. 带证明路径和关系强度的关系图；
4. 唯一 canonical scene claim 校验；
5. 合成事实非零单测与 fail-closed 负例。

下一阶段：

6. 增加 installed-registry collector adapter，只读生成同一标准化快照；
7. 将当前 Registry 输出与历史原生清单对账；
8. 在项目中心跑通一个 Atomic Scene；
9. 再验证合同/成本/付款的关系链；
10. 接入 Contract V2 和增量失效。

当前阶段不发布、不执行任何新场景。
