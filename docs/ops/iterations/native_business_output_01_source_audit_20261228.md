# 原生业务展示与正式单据输出：NVC-FORM/NVC-PRINT 源码审计

## 身份与边界

- Goal：`NATIVE-BUSINESS-OUTPUT-01`
- Batch：`NVC-FORM-01`、`NVC-PRINT-01` 的首轮源码审计
- Branch：`audit/native-business-output-01-20261228`
- Exact baseline：`874ce6948863bdd8ff8adc40555f600beb1dcfbe`
- Formal Product Layer：跨 P0、P1 与前端事实的只读研究；本批次只交付 P4 治理与文档
- Layer Target：Odoo 17 原生 Form View / QWeb Report、现有 `smart_core` 契约生产与执行、
  现有 `smart_construction_core` 业务视图、现有通用前端消费和文件预览
- Standard vs User-Specific：仅处理可复用的平台与施工产品标准能力，不沉淀客户偏好
- Why Here：同一条业务记录同时需要编辑、只读查阅和正式单据输出，而这条链路跨越原生事实、
  契约、授权、执行和前端显示，必须在同一入口上定位首次丢失位置
- Why Not Elsewhere：不能在 P1 编写专用详情页，不能在 P2/P3 复制页面或动作规则，不能用
  前端硬编码或原生 `/web` URL 掩盖契约与执行缺口
- Blast Radius：文档与 `.agent` 计划记录；运行时、数据库、场景、菜单、权限、报表模板和
  租户数据影响均为零

本批次重建了源码和官方 Odoo 17.0 实现的证据。它不宣称已经完成真实安装库报表盘点、
工作树数据库回读、PDF 渲染或浏览器验收。

## 1. 三种产品形态共享受控业务事实

同一条业务记录不能只有一种页面表达。三种形态共享相同的数据和权限事实，但承担不同职责：

| 形态 | 用户目的 | 原生能力 | 本项目的生产路线 |
| --- | --- | --- | --- |
| 编辑表单 | 录入、修改业务数据 | Form View | 现有 Form View → 场景与 Contract V2 → 通用表单消费 |
| 只读详情 | 查看、审核、查阅 | Form View 只读模式 | 现有 Form View → 场景与 Contract V2 → 同一通用结构渲染与执行 |
| 正式单据 | 打印、签字、归档、对外提交 | QWeb Report | 原生 QWeb / `ir.actions.report` → 受控报表动作与执行 → 受控预览/下载 |

产品结论不是新增三套业务模型或三类业务专用页面。正式方向是让现有契约体系分别承载办理、
查阅和成果输出，并保持数据与授权一致。

## 2. 只读形态的已证实事实

### 2.1 现有契约已经显式区分请求模式与最终模式

- `frontend/apps/web/src/pages/contractForm/contractRenderProfile.ts:1-32` 声明
  `create`、`edit`、`readonly` 三种渲染模式，并允许后端最终模式覆盖请求模式。
- `frontend/packages/schema/src/recordEntryWire.ts:1-17` 声明四种入口意图。当前规则认为
  `open`、`handling` 和 `explicit_edit` 具有写意图，只有写权限成立时进入 `edit`；
  `explicit_readonly` 保持 `readonly`。
- `frontend/apps/web/src/pages/contractForm/contractRenderProfile.ts:9-20` 已能把
  `record` 路由默认解析为只读，把 `model-form`/`page` 的已有记录解析为编辑。

因此无需新建一套只读业务详情页面。需要裁决的是：具体入口应该请求哪一种呈现模式，以及
现有模式投影、通用渲染和动作执行能否在不同入口下保持一致。

### 2.2 入口呈现不能替代权限只读

历史踩坑已经明确：

- `PIT-030`：页面级只读不是独立产品配置，权限只读必须来自 ACL、记录规则、字段权限和
  动作资格。
- `PIT-031`：可写用户进入编辑表单后不应再被额外要求先点击“编辑”。

本专题因此不直接冻结“所有拥有写权限的普通打开都改为只读”。入口可以用已有呈现意图
表达“从台账进入先查阅”或“明确请求编辑”，但该事实不得修改写权限、动作资格或后端执行
授权。只增加查看入口时，编辑入口、审批动作和字段可写性必须仍由原权威决定。

### 2.3 原生差异展示尚未证明完整消费

在当前仓库的 Python、TypeScript、Vue 和业务 XML 中，未检索到 `oe_read_only` 或
`oe_edit_only` 的显式消费者；`oe_inline` 已出现在付款申请原生视图中，但出现该 class
只能证明声明存在，不能证明最终布局等价。`oe_stat_button` 有明确的解析与呈现路径。

这些结论只冻结为待验收缺口，不先判定为缺失能力：

- `NVC-FORM-01` 必须用真实浏览器证明 `oe_read_only`、`oe_edit_only`、`oe_inline` 的
  编辑/只读差异和同行布局；
- `group col`、`colspan`、`nolabel`、`newline`、`label` 必须检查最终页面位置，不只检查
  解析器是否保存属性；
- 相同字段多次出现时，每个 occurrence 的只读、隐藏和布局必须独立；
- 只读状态下，关系明细、附件、审批按钮和关联业务动作必须仍按契约执行。

## 3. 原生打印链路的已证实断点

### 3.1 原生绑定事实存在，但当前视图读取路径没有请求它

Odoo 17.0 官方
[`ir_ui_view.py`](https://github.com/odoo/odoo/blob/17.0/odoo/addons/base/models/ir_ui_view.py#L2446-L2510)
的 `get_views(..., options)` 只有在 `options["toolbar"]` 为真时才把 `print` 和 `action`
绑定加入各视图的 `toolbar`；报表绑定由 `ir.actions.actions.get_bindings` 按
`binding_view_types` 限定视图类型。

本项目的
`addons/smart_core/app_config_engine/services/view_Parser/base.py:56-89` 优先调用
`model.get_view(...)`，没有请求 `toolbar=True`；只有旧版本回退路径
`fields_view_get(..., toolbar=True)` 请求了工具栏。因此 Odoo 17 主路径不能据此宣称已
读取原生报表绑定。

### 3.2 即使取得 `toolbar.print`，语义也会被降级

`addons/smart_core/app_config_engine/services/view_Parser/base.py:201-233` 将
`toolbar.action` 与 `toolbar.print` 都交给同一 `_coerce()`，再统一写入：

```python
"kind": "open",
"intent": "open",
```

`print` 来源、报表类型和受控执行方式在这一层不可区分。其结果不能作为“打印入口已经
进入契约”的证据。

### 3.3 项目已经生成报表目录，但目录没有进入 V2 动作闭环

现有 P0 能力包括：

- `app.report.config` 可扫描 `ir.actions.report`，输出 `kind="report"`、模板、报表类型、
  纸张、输出、多记录、分组和附件策略；见
  `addons/smart_core/app_config_engine/models/app_report_config.py:155-249`。
- 旧页面装配器把扫描结果写入 `data["reports"]`；见
  `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:984-993`。
- 动作分发器存在直接处理 `ir.actions.report` 的路径，且旧
  `ClientUrlReportAssembler` 能构造报表页面；见
  `addons/smart_core/app_config_engine/services/dispatchers/action_dispatcher.py:157-158`。

但当前 `unified_page_contract_v2_assembler.py` 不读取顶层 `reports`，前端合同表单动作计划
也不存在报表执行分支。`frontend/apps/web/src/pages/contractForm/actionExecutionPlan.ts:5-44,79-131`
只定义禁用、本地模式、保存、取消、导航、URL、场景变更、记录按钮和不支持；没有已交付的
报表预览/下载路径。

因此：

- 旧 `reports` 目录和直接报表页面是已有基础，不是 Contract V2 已消费的打印入口；
- `ClientUrlReportAssembler` 存在不等于自定义前端可以执行报表；
- 经营分析 Pivot/Graph 或统计报表不是正式业务单据 QWeb 打印模板；
- 当前 `smart_construction_core` XML 中未发现 `ir.actions.report` 业务单据声明。

### 3.4 现有 PDF 预览能力尚未执行报表

`frontend/apps/web/src/utils/filePreview.ts` 和
`frontend/apps/web/src/components/attachment/AttachmentViewer.vue` 已能通过
`file.download` 取得 PDF 并进行浏览器预览，但现有文件下载处理器主要解析
`ir.attachment`。它尚未证明可以在当前用户上下文内安全执行 `ir.actions.report`。

### 3.5 当前主线精确安装态的报表盘点

持久本地环境 `sc-local-dev / sc_dev_demo` 已按用户要求升级到主线
`874ce6948863bdd8ff8adc40555f600beb1dcfbe`：

- Odoo 容器挂载为当前主线工作树的 `addons`；
- `smart_core=17.0.1.1.19`、`smart_construction_core=17.0.0.199`、
  `smart_construction_portal=17.0.1.1`、`smart_construction_seed=17.0.0.2.3`、
  `smart_construction_bootstrap=17.0.0.1.0`，均与主线源码一致；
- 前端构建信息记录 `sha=874ce6948863bdd8ff8adc40555f600beb1dcfbe`，构建指纹为
  `d076df5e63e02d546f74fb3e2319587eb63d600db2c82bc89bc1357f32c90717`。

在该安装态执行只读 ORM 盘点，得到：

| 项目 | 结果 |
| --- | ---: |
| `ir.actions.report` 总数 | 40 |
| 归档报表 | 0 |
| `qweb-pdf` | 34 |
| `qweb-text` | 5 |
| `qweb-html` | 1 |
| `binding_view_types=list,form` | 39 |
| `binding_view_types=list` | 1 |
| `smart_*` 项目自有报表 | 0 |

按 XMLID 所有者分布为：`stock=18`、`product=7`、`account=6`、`web=3`、
`base=2`、`purchase=2`、`hr=1`、`hr_skills=1`。

按用途可区分出两类：

- 35 个业务经营、单据、标签或员工输出报表。例如发票、付款收据、采购订单、采购询价、
  交货条、拣货作业、退货单、库存接收、对账单、价格表、员工徽标和员工简历；
- 5 个系统技术或布局预览报表：`base` 的模型概览、技术指南和 `web` 的 3 个报告布局/
  内外部文档预览。

13 个报表没有绑定到模型工具栏，但不等于技术报表；其中仍有价格表、产品标签、员工简历、
对账单、库存接收等业务输出，需通过自定义动作或业务菜单调用。因此正式打印能力必须按
原生动作行为和场景适用范围判定，不能仅按 `binding_model_id` 是否为空判定。

本项目业务模型的原生 `get_bindings()` 对账为：

| 模型 | `report` 绑定 |
| --- | ---: |
| `project.project` | 0 |
| `project.task` | 0 |
| `payment.request` | 0 |
| `construction.contract` | 0 |
| `construction.contract.income` | 0 |
| `construction.contract.expense` | 0 |
| `sc.general.contract` | 0 |
| `sc.contract.change` | 0 |
| `sc.subcontract.settlement` | 0 |

同一环境的原生标准业务模型对照为：`account.move=3`、`purchase.order=2`、
`stock.picking=4`。这证明安装库具备可供借鉴的原生业务单据结构，而施工产品的大部分核心
业务模型尚未声明正式 QWeb Report。

结构化原始结果保存在
`.runtime/native-business-output-01/report-inventory-current-main.json`，完整命令日志为
`.runtime/native-business-output-01/report-inventory-current-main.log`。

## 4. 后续实现必须保持的契约和授权边界

后续运行时候选必须满足以下约束；本批次不实现其中任何一项：

1. `ir.actions.report`、QWeb 模板、字段格式化、纸张和 PDF 渲染继续归 Odoo 原生。
2. 行业模块只声明业务单据模板和业务适用条件；不把 QWeb/Python 表达式传给前端。
3. 场景确定当前办理场景可用报表；Contract V2 交付稳定动作身份。前端只消费动作，不按
   模型名、模板名或标签推导报表。
4. 报表目录不是执行授权。实际执行必须同时成立：当前用户拥有业务记录读权限、公司/项目
   数据范围、Report `groups_id`、模型与视图绑定范围、当前场景授权及字段级敏感内容权限。
5. 前端不得拼接 `auth="user"` 原生 `/report/...` URL，也不得提交任意模型或模板名称要求
   服务端执行。报表身份必须来自受控契约并绑定当前记录集合。
6. 预览、下载和打印必须走同一授权边界；缓存或附件复用不得使用另一用户的特权上下文
   绕过当前用户。
7. `NVC-PRINT-01` 必须核对 `binding_view_types`。当前 `app.report.config` 仅按 `model`
   和 `binding_model_id` 扫描，未在源码中携带 `binding_view_types`；在补齐前不能把模型
   报表目录视为该表单/列表场景的正式适用集合。
8. PDF 是否可用不能只由“生成字节成功”判定。中文字体、A4 纵横、页边距、多页表头、
   分页和同一数据导出必须在真实安装库验收。

## 5. NVC 子批次

### NVC-FORM-01｜只读详情原生能力审计

- [x] 核对契约的 `create/edit/readonly` 模式载体。
- [x] 核对 `open`、`handling`、`explicit_edit`、`explicit_readonly` 当前模式规则。
- [x] 确认仓库尚无 `oe_read_only`/`oe_edit_only` 的显式消费者证据。
- [x] 确认 `oe_inline` 的源码声明存在，但语义消费尚未证明。
- [x] 确认只读呈现意图不能替代 ACL、记录规则、字段权限和动作资格。
- [ ] 用实际浏览器核对全部正式表单入口的初始呈现和编辑切换。
- [ ] 逐项验收 `oe_read_only`、`oe_edit_only`、`oe_inline`。
- [ ] 验收 `col`、`colspan`、`nolabel`、`newline`、`label` 的最终位置和布局。
- [ ] 验收同字段多次出现和只读关系、附件、审批及关联动作。

### NVC-FORM-02｜业务单据展示试点

优先只改原生声明与既有契约能力，不新增 `PaymentRequestDetail.vue` 一类页面：

| 页面 | 验证重点 |
| --- | --- |
| 项目立项 | 标题、摘要、基本信息和关联数据 |
| 合同管理 | 金额摘要、合同明细和长期查阅 |
| 付款申请 | 金额、账户、审批、明细和附件 |

### NVC-PRINT-01｜原生打印能力完整审计

- [x] 确认 Odoo `get_views` 只有显式请求 `toolbar` 才返回 `print` 绑定。
- [x] 确认现有 Odoo 17 主路径未请求该工具栏，旧回退路径才会请求。
- [x] 确认 `toolbar.print` 被统一降级为 `kind=open`、`intent=open`。
- [x] 确认现有报表扫描、旧 `reports` 装配和直接报表分发路径存在。
- [x] 确认 Contract V2 没有消费顶层 `reports`。
- [x] 确认前端动作执行器和 PDF 预览链路尚无报表执行实现。
- [x] 确认施工行业模块当前没有正式 `ir.actions.report` 业务单据模板。
- [x] 在真实安装库盘点全部 `ir.actions.report` 并区分业务单据与技术报表。
- [x] 核对安装态 `binding_model_id`、`binding_view_types` 和关键模型 `get_bindings()`。
- [ ] 将已核对的安装态报表绑定补入 Contract V2，并按当前场景入参验证。
- [ ] 核对 Report、记录、公司、项目和字段授权在预览、下载和打印间一致。
- [ ] 核对中文字体、wkhtmltopdf、纸张、附件复用和多页渲染运行环境。

### NVC-PRINT-02｜付款申请打印闭环试点

首批只完成一份正式业务单据：

- [ ] 原生付款申请 QWeb 模板和 `ir.actions.report` 声明。
- [ ] 场景化打印入口与 Contract V2 动作。
- [ ] 受控服务端执行及 PDF 文件交付。
- [ ] 自定义前端选择、预览、下载和浏览器打印。
- [ ] 多页中文明细、纸张、分页和打印数据一致性。
- [ ] 无记录权限、错误公司、无报表组、越界记录和敏感字段反例。

## 6. 本批次验证与未执行项

本候选的受管离线检查如下：

- `make verify.docs.links`：通过，6 项测试，原始日志
  `.runtime/native-business-output-01/docs-links-governed.log`。
- `make verify.agent.ledger.unit`：通过，18 项测试，ledger guard 也通过；原始日志
  `.runtime/native-business-output-01/agent-ledger-governed.log`。
- `make ci.local.iteration`：基线执行策略 23 项和增量选测 31 项通过；随后在前端工具链阶段
  以 `required frontend toolchain dependencies are missing` 停止。该失败归类为
  `environment_defect`，不是产品、文档或断言失败。已在同一 run 的两个专项检查通过后保留
  原始日志 `.runtime/native-business-output-01/ci-local-iteration.log`；同一环境中不重复
  执行该确定性阻塞。

用户要求先把持久本地环境升级到最新主线后，执行了以下受管操作：

- `make local.dev.snapshot`：升级前已备份数据库和 filestore 到
  `artifacts/local-dev/snapshots/20261228T012919Z/`。
- `make local.dev.up`：将 `sc-local-dev` 的 Odoo、Nginx 和数据库容器重建到当前主线
  工作树的挂载与配置；服务健康。
- `make local.dev.upgrade`：五个已安装项目模块升级完成，Odoo 加载 72 个模块并正常
  启动；命令最终退出 2，是因为附加 `local.dev.verify_authority` 强制要求
  `smart_construction_demo` 已安装，而该数据库明确为 `uninstalled`。这是环境/验证工具
  假设与模块集不一致，不是升级失败。模块版本、服务健康和升级后模型读取均已独立回读。
- `make fe.install.cached`：643 个前端依赖全部从本机缓存恢复，0 下载。
- 第一次 `make local.dev.frontend` 因旧的 `root:root` 占有 `dist-dev` 目录而在写入
  `runtime-config.js` 时失败；只修正本工作树内的空构建输出目录所有权后重跑成功，
  原始失败日志保留。
- 第二次 `make local.dev.frontend`：通过，构建 5712 个模块，生成上述主线构建信息和指纹；
  Nginx 已返回新构建资产。

前端工具链恢复后再次执行 `make ci.local.iteration`：基线策略 23 项、增量规划 31 项和
13 个受影响目标通过，最终在
`verify.p0_contract_producer.p0a.descriptor_conformance` 失败。首因是
`TestP0ContractDescriptorConformanceEvidence.test_scene_record_open_derives_form_view_from_record_identity`
中 uid 7 的 `Descriptor conformance actor` 被 `project.project` 记录规则拒绝读取，测试
因而产生 1 个 error、0 个 failed。该测试和产品源码均来自主线 `874ce6948`，本候选只改
文档与 `.agent`，未改任何产品源码，故归类为与当前专题无关的既有主线测试/授权夹具失败，
应由独立主线问题处理，不在本批次修改权限或测试。原始日志为
`.runtime/native-business-output-01/ci-local-iteration-after-installed-audit.log`。

安装态报表盘点已完成。wkhtmltopdf 二进制存在于受管 Odoo 容器，但真实 PDF 渲染、
中文分页、浏览器预览、下载、打印和权限反例仍为 `not_run`；Contract V2 报表动作与前端
执行能力也尚未实现。

## 7. 回退

删除本审计记录、新增 goal/run、当前分支绑定和两个 NVC 计划文件中的 `6.1` 扩展章节，
可回退文档与治理交付。持久本地环境已按用户要求升级到主线；如需恢复升级前状态，使用
`artifacts/local-dev/snapshots/20261228T012919Z/` 中的数据库与 filestore 备份。
