# 发布门禁基线整改

本批从 `ce5b04d0f` 建立独立工作树，处理原生分析 PR #1271 的 R3 在同版 Base 复现的三项失败。

- 一对多金额定向测试明确模拟页面语言，分别验证 `zh-CN` 和 `en-US` 的人民币符号、正负金额、零值及空值。页面仍按会话语言格式化金额。
- 组件能力探针使用夹具中存在的模型和已保存记录。离线夹具补齐相应的读取资格、记录存在性与状态集合，直接请求和场景请求继续验证能力声明的接受和拒绝。
- 通用结算单的合规状态和三个提示以付款读取资格为范围。业务配置编辑和材料读取两项能力本身不授予付款读取资格，因此从四处原生视图声明删除这两项附加权限。付款 ACL、结算办理、企业角色和守卫断言保持原状。

本地检查采用图层实际受影响的定向入口。安装与最终契约对账沿用唯一产品事实选择器。原生分析候选、持久数据、自动合并和部署在本批范围之外。

回退使用本批独立修复提交的反向提交。参考原 [前端发布门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49532426840) 和 [专业质量门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49532426875)。

# Release L3 基线对齐

首版候选的远端 Release L3 退出 1。用同一提交在隔离库复现，两个付款审批测试均在提交时因合成财务经办缺少项目资金读取能力而拒绝读取付款金额。现有企业财务经办和主管已具备该能力。本批同步 #1271 已通过独立复审的合成身份修正，原有四个验证方法和生产权限保持原样。实际错误见 `.runtime/test-baseline/1797337106743328610/odoo.log`。 [远端 Release L3](https://github.com/lidefend/sce-backend-odoo/actions/runs/49536719551)

首版精确候选安装和契约对账通过。隔离库读回四个结算合规字段及 163 个安装组的付款读取资格闭包一致。两条线的精确提交组合后，集合语义、交付守卫、组件能力、图标、分隔符和分析渲染六项定向验证通过。

### 导航初始化探针

首版远端的人民币和结算交付守卫均通过。导航初始化探针在执行从 `AppShell.vue` 抽取的点击函数时未提供函数现用的路由解析器，产生 `ReferenceError`。本批为探针接入实际路由解析、场景路由及契约缺口入口，保留原有启动竞态用例，并验证已授权管理入口可达、页面与声明路由不一致时明确拒绝。 [首版前端门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49536719309)

### 前端发布单测全量回读

本地继续执行主线前端发布单测入口，确认三处基线差异。

- 表单操作组合和溢出菜单的旧断言保留了按位置排序的预期。更新为契约同层级、同优先级时保持声明顺序的现行语义。
- 协作视图依赖的源上下文、表单结构及区域授权选择器移到无加载副作用的契约模块。原 Store 保持既有调用入口和 Vue 响应式表单字段缓存。闭包守卫继续遍历新选择器，严格契约守卫同时扫描两个模块。
- ActionView 的行级动作槽位由已发布的行操作声明提供。守卫纳入这个位置和行身份调用，保留精确计数，并验证移除行级裁决时能够拒绝。

首轮输出见 `.runtime/release-gate-baseline/frontend-release-unit.log`，复跑见 `.runtime/release-gate-baseline/frontend-release-unit-fixed.log`。

### 同一契约加载链守卫

专业质量门禁在入口等价性检查发现，快速路径增加 ETag 复用后，Action 入口经缓存重验证转发到统一加载器。旧守卫只识别入口函数直接调用。守卫现逐段验证 Action 的 ETag 转发和 Model 的完整加载分支，保持单一远程请求及单一解码约束。定向反例覆盖绕开 ETag 转发、转发器失去统一加载器和入口私自发请求。 [专业质量门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49540872658)

### 批量回执公司边界

专业检查分片发现批量失败回执模型已有公司身份但未登记隔离依据。将其登记为私有技术回执，由既有服务按用户、公司、业务模型及完整范围读取。结果接口继续按当前权限核对原始记录。模型直接 ACL 与运行时规则保持原状。公司范围守卫的 38 个用例通过，148 个模型均有明确覆盖决定。

### 场景首屏失败恢复

首轮进入真实浏览器审计时，付款详情的外层场景加载在网络故障注入后走了独立的错误展示。远端截图显示通用报错与重新加载按钮，页面未投影已发布的错误状态。场景加载入口已复用 `StatusPanel`，携带传输错误状态和原因，使用后端声明的提示及恢复操作，重试始终重读同一场景。真实 Vue 组件定向验证注入网络异常，观察契约提示、点击恢复并验证场景页面重新载入。类型检查与页面边界守卫沿用既有入口。 [失败的浏览器验收](https://github.com/lidefend/sce-backend-odoo/actions/runs/49540872605)

### 表单与列表验证基线及公司切换

专业门禁中的表单状态守卫已跟进实际的三种参数失败分支，并检查这三种失败通过 `runAction` 的统一状态事件进入表单。列表契约探针按现行公共签名调用，保留列、行操作、批量动作及导入授权的正反验证。两项失败对应的生产代码与主线一致。[旧候选门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49547976484)

公司切换移除 `system.init` 前的同步会话快照写入。测试使用延迟回执，确认服务端返回前保留上次持久公司，返回后只写一次权威快照，并清理旧公司工作页。真实浏览器端到端耗时以新候选门禁为准。

旧候选的五次付款新建契约请求全部返回 304，响应中位数仍为 919 ms，随后串行的 `api.onchange` 为 1,399 ms。待定位的 P0 性能缺口是场景创建页已命中 ETag 后仍完成运行时组装，以及联动调用可能再次进入相同表单授权投影。需补两段服务端分段计时并核对作用域及权限失效语义。前端继续执行现有 ETag 重验证和联动。[同环境对照](https://github.com/lidefend/sce-backend-odoo/actions/runs/49547976637)

### 新主线的完整候选回读

主线加入标准采购经理后，完整专业门禁暴露了两份旧的角色顺序期望。P4 使用一个完整顺序断言，测试验证正式角色顺序能够通过，遗漏采购经理或交换采购经办与主管位置时均会拒绝。生产角色与授权未改动。[专业门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49615399848)

基于 `2828c2409` 的同环境对照中，公司切换从 1,960 ms 降至 1,814 ms，通过预算。付款新建从 4,284 ms 升至 4,722 ms，超过相对预算，并超过 1,600 ms 的绝对中位数目标。候选五次表单契约请求均返回 304，中位耗时 1,258 ms；默认值请求中位数 47 ms；联动请求中位数 2,302 ms。每次从契约请求到联动返回的窗口中位数为 3,860 ms。完整浏览器恢复用例 J09 仍被性能门禁拦在前置阶段。[候选性能门禁](https://github.com/lidefend/sce-backend-odoo/actions/runs/49615399786)

### 联动授权投影与 304 耗时

P0 在单次联动请求内复用已按字段和表单权限接受的草稿投影。原生 ORM 执行继续使用经裁决的值，单独复制关系命令以隔离原生方法对嵌套输入的修改。只在有原生回执事实时重新计算 UI 状态。离线用例验证依赖链、不可见及只读字段、不能自解锁、关系命令隔离，以及根据已验证回执更新状态。

性能探针在付款新建的三次请求记录既有 `Server-Timing` 的数值阶段。304 保持空响应体并携带同样的阶段计时，从而可区分服务端处理与浏览器端观察到的总等待。性能阈值及计时范围保留原值。整体耗时以同环境完整候选为准。

### 同环境对照的 Odoo 进程身份

`592fd8761` 的远端安装态验证和 Release L3 均通过。完整性能门禁在主线对照阶段提前终止，项目立项的 `api.onchange` 返回 500，候选尚未测量。远端日志确认切换主线工作树后测量仍复用同一 Odoo 进程，而 Compose 将工作树源码挂载进该进程。身份风险沿用 PIT-130。[失败回执](https://github.com/lidefend/sce-backend-odoo/actions/runs/49621853648)

受管工作流在切换源码前停止并移除本轮 Odoo 容器，从对应工作树构建并启动新进程，用容器内的源码版本环境变量验证当前测量阶段。两轮使用原有的隔离数据库、Redis 和测量预算。对照失败提前退出时保留其非敏感测量回执。定向测试覆盖切换顺序、两个源码身份、不匹配时拒绝启动以及证据上传条件。

### Browser recovery and My Work scene target

The full frontend run [49625381905](https://github.com/lidefend/sce-backend-odoo/actions/runs/49625381905) completed its same-environment comparison. The relative gate passed. Payment create measured 2,559 ms on the control and 2,566 ms on the candidate, above the 1,600 ms absolute budget. Company switching improved from 1,293 ms to 1,171 ms. J09 passed real network retry, conflict refresh, and expired-session recovery. This closes the original control-run failure and the J09 recovery blocker.

J10 timed out after keyboard activation of the payment card's detail button. The card payload supplied a native record route without the scene identity consumed by the workspace. The payment work projection now reuses the principal's published read routes for both the list shortcut and the record target. A detail route requires the exact payment menu/action pair, an authorized form view, and a unique scene identity. The browser consumes that scene and record ID and presents an unavailable message when either is absent. The existing native execution metadata retains its separate action admission. The candidate still needs exact-head J10 and J11 browser evidence.

The existing My Work currency presentation unit also reproduced a locale-dependent expectation on the same source as main, using Node 22.17.0 and ICU 77.1. The test now exercises the documented browser-language input for both zh-CN and en-US, whose CNY displays differ. The money formatter is unchanged.

Open contract gap found in the same audit. Assigned tier reviews can carry record-specific authority even when the reviewer has no menu. The generic review work-item producer currently exposes that authority through a native record URL. It still needs a published scene target carrying the review origin, with service-side reassignment, record, company, and project checks. The payment-card fix does not reinterpret that raw URL as a scene.
