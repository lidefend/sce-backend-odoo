# 原生报表动作供给：NVC-PRINT-01 第一批实现

## 身份与边界

- Goal：`NATIVE-BUSINESS-OUTPUT-01`
- Batch：`NVC-PRINT-01`
- Branch：`feature/native-report-projection-01`
- Exact baseline：`874ce6948863bdd8ff8adc40555f600beb1dcfbe`
- Formal Product Layer：P0 平台原生视图与动作供给
- Layer Target：`smart_core` 原生视图读取、工具栏投影和 Contract V2 缓存身份
- Module：`addons/smart_core`
- Standard vs User-Specific：通用 Odoo 17 兼容能力，不含客户或付款申请特例
- Why Here：`get_views`、工具栏动作和装配缓存属于 P0 契约供给，不能在 P1 或前端重做
- Why Not Elsewhere：P1 只声明业务 QWeb 模板；前端不得推导 `toolbar.print`，也不得把
  报表动作伪装成普通窗口导航
- Blast Radius：原生视图读取和 toolbar 投影；不含报表执行、前端打印菜单或 PDF 生成

本批次不新增报表协议键、handler、route 或前端动作。它只修复 Odoo 17 原生事实进入契约
供给前被丢失的问题，并确保尚未被 Contract V2 消费的报表动作不会被错误归类。

## 1. 实现结果

### 1.1 Odoo 17 原生视图读取

在 `view_Parser/base.py` 增加唯一的原生视图读取函数
`fetch_native_view_data(model, view_type, view_id=...)`：

1. 首选 `model.get_views([(view_id or False, view_type)], options={"toolbar": True})`；
2. 从 `views[view_type]` 取得合并后的当前用户视图与 `toolbar`；
3. 把顶层 `models` 的当前模型字段元数据恢复到视图 `fields`，避免 Odoo 17
   `get_views` 的返回形状改变现有字段投影；
4. 仅在没有 `get_views` 时兼容 `get_view`，最后兼容旧版
   `fields_view_get(toolbar=True)`。

`app.view.config._safe_get_view_data()` 和旧 `view_Parser` 都调用该函数，形成单一读取
路径。`SOURCE_AUTHORITIES` 同时声明 `odoo.get_views` 和兼容的 `odoo.get_view`。

### 1.2 原生工具栏语义

`_normalize_toolbar()` 不再把 `toolbar.action` 与 `toolbar.print` 合并成同一种
`kind=open`：

- `action` 来源保持 `kind=open`、`source_group=action`；
- `print` 来源及 `type=ir.actions.report` 使用 `kind=report`、
  `source_group=print`；
- 保留 `binding_view_types`、原生 `groups`/`groups_id`、可选报表字段、sequence 与
  原始动作身份；
- `intent` 暂不发明新协议值，仍为 `open`；真正的受控执行语义留到执行器与 V2 一起交付。

### 1.3 已装配契约缓存

修改原生视图供给会改变已装配契约输出。按 PIT-009/守卫要求：

- `ASSEMBLED_CONTRACT_CACHE_VERSION` 与守卫版本由 `v332` 提升到 `v333`；
- `ASSEMBLED_CACHE_INPUTS_SHA256` 重钉为
  `fbdd817265d9dd156ffa0f9fb54112c0c29381b58a47c84ac3c9de2d8e81a989`。

## 2. 验证

### 2.1 代码与纯测试

- `make verify.native_advisory.unit`：通过，原生 advisory 17 项、视图解析器 66 项。
- 新增测试锁定：
  - `print` 动作必须投影为 `kind=report`，并保留来源、视图范围和组；
  - Odoo 17 必须调用 `get_views(..., toolbar=True)`，不能回退到无工具栏的 `get_view`；
  - 顶层 `models` 必须恢复为视图字段元数据。
- `make verify.unified_page_contract.v2.assembler`：通过，7 + 8 + 50 + 4 项；
  守卫确认缓存摘要与 `v333` 一致，`sources=4`。
- 所有修改文件的 `python3 -m py_compile` 通过。

### 2.2 当前主线安装态只读回读

升级后的 `sc-local-dev / sc_dev_demo` 和主线 `874ce6948` 源码中：

- `app.view.config._safe_get_view_data("account.move", "form")` 返回主视图 `797`；
- 归一化工具栏包含原生打印动作 `id:266`（发票）和 `id:268`（未付发票），二者均为
  `kind=report`、`source_group=print`、`binding_view_types=["list","form"]`；
- 报表动作不再因 `_normalize_toolbar` 被降级成普通 `open` 动作。

同环境的只读 Contract V2 返回 `ok=true`，当前尚无 `发票`/`未付发票` 的
`actionRuleList` 条目。这是本阶段要求的 fail-closed 状态：在执行器未交付前，报表动作
没有被错误暴露为普通 `ui.contract` 导航。

原始日志：

- `.runtime/native-report-projection-01/native-advisory-unit.log`
- `.runtime/native-report-projection-01/unified-page-contract-v2-assembler-v333.log`
- `.runtime/native-report-projection-01/installed-app-view-report-toolbar-readback.log`
- `.runtime/native-report-projection-01/v2-report-action-readback.log`

## 3. 验证责任

| 层 | 状态 | 说明 |
| --- | --- | --- |
| exact base/head identity | required | 主线 `874ce6948`，最终候选另绑定提交身份 |
| documentation links | passed | `verify.docs.links`，6 项 |
| agent ledger | passed | `verify.agent.ledger.unit`，18 项 |
| 原生 parser 纯测试 | passed | `verify.native_advisory.unit` |
| Contract V2 装配与缓存 | passed | `verify.unified_page_contract.v2.assembler` |
| 语法检查 | passed | 全部 owned Python 文件 |
| smart_core owning-module ORM | deferred_remote | 由精确 PR HEAD 的远端集成检查覆盖；本地完整产品模板成本高且存在既有无关 P0 测试失败 |
| 前端/浏览器 | excluded | 本阶段没有用户可见打印菜单或执行路径 |

## 4. 第二批增量 · P0 受控下载

复用 file.download 与 FileDownloadRequest/Response。报表元数据按动作 ID 读取，
当前用户的原生 get_bindings 决定打印绑定和组可见性。校验模型、视图及逐条记录范围后，
由当前用户执行 QWeb。渲染异常详情仅记入服务端日志。未增加业务模板、打印入口或路由。

原 ORM 回执 `.runtime/test-baseline/1798424313662923937/receipt.json` 有两项夹具错误
（PIT-081）。模板需遍历 docs，模型不匹配用例需使用基础库存在的 res.company。
保留 403 与错误消息断言，补充渲染用户、无打印绑定及跨公司批量拒绝验证。

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| verify.smart_core.file_download.unit | 25 项通过 | `.runtime/native-report-projection-01/download-unit-1798424566.log` |
| verify.smart_core.file_download.orm | 隔离库 9 项通过 | `.runtime/test-baseline/1798424580746458993/receipt.json` |
| schema 类型 | tsc --noEmit 通过 | 命令见 run.json |
| parser 与 V2 | 复用 83 + 69 项 | 原始日志见 run 回执索引 |

本次只验证 QWeb HTML。临时数据库回执仅证明该次执行。仍需核实场景与动作身份、
输出字段权限及真实业务模板，之后再开放 V2 打印动作。尚未验证 PDF、浏览器或部署。
回退时一并撤回下载处理、对应测试和 schema 变化。

## 5. 第三批增量 · 场景、动作与输出授权

复用当前用户发布结果、原生动作视图集合和 get_views。请求必须携带 scene_key、
action_id 和 report_action_id。若携带 menu_id，必须与发布入口一致。
只提权读取窗口和报表元数据。记录搜索、工具栏读取及渲染使用当前用户。
动作域、公司和项目范围限制整批记录。拒绝未解析的上下文要求及 attachment_use 报表。

隔离 ORM 回执 `.runtime/test-baseline/1798425175364706752/receipt.json` 记录了列表正例失败。
Odoo 17 在 list 键下挂载工具栏，内部架构仍为 tree。共享加载器已转换请求键，
同步更新装配缓存至 v334。未放宽工具栏缺失时的拒绝条件。

| 本轮验证 | 结果 |
| --- | --- |
| 下载单测 | 25 项通过 |
| 下载 ORM | 14 项通过，含批量正例、动作域拒绝、工具栏缺失、字段拒绝 |
| 原生视图与 V2 | 84 + 69 项通过，装配守卫 sources=4 |
| schema | tsc --noEmit 通过 |

原始日志见 run.json 的 scene_authorization。ORM 仅在发布策略返回处提供场景夹具，
使用真实窗口、菜单、原生视图和 QWeb HTML。受限字段通过临时设置字段组验证。
尚未覆盖真实发布链、施工项目正例、V2 打印动作、PDF 或浏览器。

## 6. 第四批增量 · 当前表单与正式单据

当前用户可见的 Form View 是页面打印内容的来源。Contract V2 通过现有动作和按钮状态声明
本地 window.print，前端复用通用表单动作栏。打印样式保留当前页实际渲染的字段和明细，
隐藏操作区、协作区和页面导航。新建及未保存内容标为草稿。未加载的分页、折叠区域及其他
页签不保证包含在内。页面打印无需声明报表，也不发起下载或保存。

正式单据按当前发布场景、原生窗口视图、打印绑定和有效 QWeb 模板交付 file.download。
动作只携带报表 ID，前端从当前场景契约与选中记录生成请求。服务端重新验证范围。
PDF 使用浏览器预览，弹窗受阻时下载。HTML 和文本只下载。未保存修改阻止正式输出。
缓存版本 v335，交付时在结构缓存之外刷新打印动作。

关联入口复用已取得的窗口元数据，继续按当前用户可见菜单、用户组和记录权限判定。
普通账号不再直接读取受限的窗口配置。前两次 ORM 失败和最终通过回执见 run.json 的
print_actions_v335。

| 检查 | 结果 |
| --- | --- |
| 文件下载 ORM | 16 项通过，含真实场景契约生成、无有效模板、受限字段、原生 PDF 与 HTML 回退拒绝 |
| 下载单测、装配、节点及缓存 | 25、69、290 项通过 |
| 前端 | 严格类型、表单页头动作、列表动作、关系入口守卫通过 |
| Chromium 组件验证 | 后端生成动作经解码和实际页头触发打印，样例 100 行输出 3 页，隐藏内容不出现 |
| Chromium 文件预览 | 模拟传输验证请求身份、PDF 预览与响应不匹配拒绝 |

本轮在隔离库用测试发布快照和联系人模板验证，未将模板写入产品。尚未完成施工单据真实发布、
中文分页、实际浏览器全链路或打印机验收。持久环境保持原基线。

## NVC-PRINT-02 付款申请单

P1 的 `smart_construction_core` 17.0.0.200 新增原生 QWeb PDF 动作，复用 A4 纸型、
申请单账户快照、有效明细及现有金额字段组。付款与收款共用模型，绑定配置只能区分视图类型，
因此按窗口已有的 `default_type` 过滤本动作，并在渲染时核对记录类型与读取权限。
P0 和前端沿用通用动作，不增加付款专用路由、金额计算或独立权限。
持久化检查按保存身份及语义识别，防止本地打印被计作第二个保存动作。

`make verify.product.fact_closure.orm` 的唯一用例通过，回执位于
`.runtime/test-baseline/1798428394955335346/receipt.json`。隔离库安装及安装事实到最终契约
对账通过。无金额权限时保留当前表单打印，隐藏正式动作，下载返回 403。授权后表单投影
`file.download`，收款工具栏不含付款模板。申请金额与合计均为 756，QWeb 输出核对大写、
两处金额和 64 个新增来源单号的顺序。65 条有效明细生成 3 页 PDF，每页有 CJK 字体资源。
测试仅在渲染边界取消 Odoo 测试模式的 HTML 替代。回滚后清理测试组缓存并复查金额读取及脱敏。
未在持久环境部署，未验收真实浏览器到打印机的全流程。回退时一起撤销模板、清单注册、
付款模型扩展及对应测试修改。

### 本地验证耗时

末轮模板准备及克隆 284.4 秒，测试 221.7 秒。内存回放仅切换付款测试文件时，模板键前缀
从 `a4ff3bb6927f` 变为 `cacc0506e4ac`，与两次实际回执对应的日志吻合。
仅在回放中去掉该文件，两版均为 `a35add9e5b94`。安装指纹与测例指纹可分开处理，
复用前须确认该文件未被安装阶段导入，保留真实安装输入和测试源码变动检测。
本批未修改测试运行器、共享归档或选测范围。

### 安装模板增量验证与浏览器复核

后续已修改本地运行器及 CI 归档身份预生成入口。两者按同一目录清单计算安装输入。
安装容器对 `addons/<模块>/tests` 中符合模块命名的非链接目录挂载只读空目录，
将挂载布局纳入模板键，保留其余源码、数据文件和工具输入。测试容器使用完整源码，
每次克隆独立数据库并校验源码和测试指纹。新旧键首次切换时需要重建。

`make verify.changed.odoo.tests.unit` 通过 63 项，覆盖安装输入失效、测试输入变化及 CI 归档身份一致性。
两次 `make verify.product.fact_closure.orm` 的正式回执均经原校验器复核，
覆盖 database_installation 与 installed_facts_to_generated_contract。
测试指纹不同，镜像、配置、结构指纹、选测和模板键相同。两次均生成 221 份契约。

| 隔离回执目录（.runtime/test-baseline 下） | 模板与克隆 | 运行器各阶段合计 |
| --- | ---: | ---: |
| 1798429088568434123 重建 | 275.144 秒 | 556.934 秒 |
| 1798429923254096767 复用 | 3.667 秒 | 222.442 秒 |

模板阶段减少 271.477 秒。总时长也受测试耗时和环境负载影响。
中间一次 1798429680501642483 宿主进程收到 SIGTERM，未产生回执，已排除。
临时采集代码已移除。首次隔离运行采集的测试动作、状态和 PDF 在 Chromium 实际表单页头回放，
本地打印、请求范围、预览与弹窗拦截后的下载通过，文件与原生输出 32,108 字节逐字节相同。
PDF 文本中 64 个新增来源单号次序完整。离线 PDF.js 画布部分文字缺失，Chromium 原生预览与
MuPDF 复核可见三页连续明细和末页合计。样例与截图保存在工作树的
`.runtime/native-report-projection-01/payment.pdf` 和 `payment-preview.png`。
回放替代了 HTTP 传输，尚未覆盖真实浏览器登录会话、物理打印和远端 CI 归档命中。
回退优化时一并撤销本地运行器、CI 身份入口与对应工具测试修改。

### 付款表单真实登录和打印联调

当前前端使用 `/p/<scene_key>?view_mode=form&record_id=<id>`，旧验收脚本的
`/f/<model>/<id>` 地址不再适用。本轮从真实登录页进入，复用隔离库合成付款账号和
已发布的测试场景，经过 HTTP 登录、系统初始化、契约读取和文件下载。使用现有唯一
产品事实用例，在测试事务中临时开放浏览器验证窗口。测试容器内的静态服务只提供
Odoo 生成的两份 CSS，以避免 wkhtmltopdf 回读资源时争用测试游标。最终两份样式均为 200。
一次性联调代码已撤下，原产品测试文件恢复到联调前的内容。

自定义表单原先保留屏幕列宽及网格分页行为，导致右侧截列、总计重叠和空白尾页。
通用表单在打印媒体下重新分配列宽，允许长文本换行并显示记录副标题和明细页码。
打印前只处理当前表单内可见文本框的显示值，结束后移除临时属性。未改变正式 QWeb 布局。
分页表格仍使用原有合集总计，当前表单只打印当前呈现的明细页。

- Chromium 按钮触发浏览器打印调用，使用打印媒体输出 A4。明细第 1 页和第 2 页各输出
  5 个非空页，第 2 页只含结算编号 019 至 038，未请求报表。44 个控件的临时值全部清除。
- 正式打印两次调用 `file.download` 均成功。预览和弹窗被阻止时的下载均逐字节匹配
  各自响应。65 行共 3 页，与直接渲染的样例逐页像素一致，金额合计均为 756 元。
- 严格类型、页头动作测试和 Vite 构建通过。临时联调的唯一 ORM 选择器通过，
  正式回执为 `.runtime/test-baseline/1798431396855162071/receipt.json`。
  工作树 `.runtime/native-report-projection-01/` 下保留 full.log、page2.log、
  live-form.pdf、live-page2.pdf、live-payment.pdf、live-form.png 和 live-preview.png。
  未验证物理打印机、持久部署或远端 CI。

## #1403 R1 复验范围

基于主线 82e6df8f0，保留采购入口和付款打印断言。报表入口与执行共享原生绑定、视图、
模板有效性判定。在现有平台下载测试中对表单、列表旧请求分别验证停用时拒绝、恢复后允许。
付款产品事实用例核对模板缺失时保留本地打印、下载拒绝且不调用 PDF 渲染器。

当前表单打印以 ScInput 的密码语义排除显示态和掩码态的密码，并排除凭据自动填充控件。
打印样式只在应用内的可打印表单生效，打印时忽略屏幕固定列宽。预览加载阶段只写状态文案，
已生成的文件沿用附件预览。应用文档声明简体中文，原生打印对话框使用浏览器自己的语言。

复验使用隔离测试事务中的合成付款样例。仅在一次性 test 容器中显式准备权限 0700 的
/tmp/payment-print-replay 目录时，产品事实用例才导出供 Chromium 本地回放的契约与输出。
不发布原始业务载荷。核对完成后随测试容器清理。最终提交、回执摘要及集成检查以 PR 为准。

## #1403 R2 企业打印样式

R1 验收基线为 632813ff0470d66b05ebf2d8b830a0d8ad12a603。公司字段、原生布局向导
base.document.layout、web.external_layout 与报表动作分别持有配置、布局预览、外部版式和
输出格式。原生系统配置向导受系统组限制，直接将它作为企业设置的通用可写模型会扩大权限，
普通表单按钮还可能在样张下载前保存关联字段。原付款单自行提供 article，且报表动作固定 A4，
无法读取企业外部版式和默认纸张。

本轮使用企业设置原生对象按钮声明所需的 document_layout 参数，通过 V2 actionRuleList、
execute_button 和已有表单执行器加载向导字段、选择项、变更预览及操作。业务配置管理员的
授权由 P1 校验当前企业、组、写权限和记录规则。P0 使用原生向导内存记录投影配置，
只在明确保存时更新受限字段。没有新增配置表、业务页面、路由或打印引擎。
企业样张使用 web.action_report_layout_preview，仅反映保存后的配置。付款申请通过
web.external_layout 消费当前单据公司外部布局，不再固定 report.paperformat。

用户在企业设置选择打印样式。布局预览不反映纸张和实际分页，修改后先保存再下载 PDF 样张。
预览使用空权限 sandbox，禁用脚本、外部资源和父页访问。取消只清理本地编辑状态。
当前表单打印保留可见页及未保存输入，正式单据仍读取已保存数据。

验证范围沿用唯一产品事实选择器，覆盖原生配置保存重读、取消与跨企业隔离、授权用户的
样张和另一名付款用户的正式 PDF 尺寸。前端通过隔离环境真实登录验收，不操作实体打印机。
回退时恢复 R1 前后端并按受管流程升级模块，保留企业已保存的原生配置。

## #1403 R3-01 保存一致性

原生向导将未配置的企业信息和页脚表示为 False，主动清空后保存为空字符串。
打开和预览仍只创建内存草稿。首次明确保存时，未配置且本次未编辑的这两项
采用向导生成的非空默认值。此后保留已保存的富文本及主动清空的内容。
已保存的默认内容随企业布局保留，企业联系方式变更后需要在打印样式中确认修改。

已有自定义 QWeb 视图缺少对应的 report.layout 行时，原生向导可能回退到首个候选。
此时保留当前企业视图进行预览，只有明确选择另一种原生布局才切换。
验收沿用安装态产品事实用例，覆盖仅选择布局、清空页脚、单独修改字体及纸张，
核对真实样张、付款 PDF 和未编辑的企业字段。
