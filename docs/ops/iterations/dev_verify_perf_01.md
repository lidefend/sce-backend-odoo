# DEV-VERIFY-PERF-01 本地验证和共享浏览器

归属 P4-DELIVERY-EFFICIENCY-20261229。开发始于 #1450 合并后的 `d724c24d5`。
R1 用 #1451 合并后的 `e7930939f` 回放，候选基线已同步到 #1453 合并后的 `06bf16ad3`，公共选测修复限定在测试声明与方法同时变化的情形。
#1446 的运行环境、租约、业务代码和 CI 独立保留。

## 早期拦截

将 `6ea9568f0..cfd29a5d5` 的实际路径交给 `native_model_field_scope`，
将输出作为 `SC_NATIVE_FIELD_SCOPE` 传给 `make verify.product.fact_closure.orm`。
本地入口在读取受管环境前拒绝已判定失败的字段映射及声明语法错误。
`addons/smart_construction_core/models/core/general_contract.py` 的 `state`
第 0 个位置参数缺少显式映射。两次回放用时 1.285 秒和 1.436 秒，退出码均为 2，
新增数据库尝试均为 0。单测同时确认未调用受管环境。依赖图未知、动态模型身份、
需要安装结果的声明仍交由原检查裁决。

## 分段计量

保留 `make verify.product.fact_closure.orm` 和原有 `orm_metrics` 总数。
在既有执行日志和回执中补充以下观测。缺失项表示没有观测值。

| 字段 | 口径 |
| --- | --- |
| template_and_clone_seconds、clone_seconds | 准备总耗时及其中实际克隆耗时。是否重建按 template_decision 判断 |
| template_module_loads | 当前尝试库的 Odoo 安装日志按批记录。原样保留 queries 与 extra，二者不可相加 |
| template_and_clone_control_sql、cleanup_control_sql | 入口直接提交的 psql 单语句及建删库命令数，排除工具内部 SQL |
| fact_work | #1451 的 FACT_WORK_BEGIN/END 配对，含 fields、configuration 及实际执行的其他阶段 |
| fact_detail | 以当前游标和单调时钟测量审批、角色和场景契约调用。嵌套调用归入外层。只用于定位耗时，不再从总数扣除 |
| cleanup_and_evidence_seconds | 仍覆盖清理、身份回读和证据整理 |

按尝试数据库回读的历史样本如下。各次范围不同，不能直接推算混合专题节省比例。

| 来源与尝试编号 | 准备决策及耗时 | ORM 主体 | SQL | PDF |
| --- | --- | --- | ---: | ---: |
| #1446 1aa356296 / 1798536826394052512 | 复用 11.173 秒 | 664.31 秒 | 544158 | 7 |
| P4 636d6da05 / 1798537968265308646 | 复用 8.666 秒 | 5.58 秒 | 4831 | 0 |
| P4 3a70269ac / 1798538320217605244 | 身份变化重建 299.332 秒 | 4.73 秒 | 4831 | 0 |

最后一行的业务检查用时 2.378 秒、1497 条 SQL。以上为既有回执回放，
新分支实际安装、复用和总耗时达标情况须以新候选回执为准。

## R1 同一差异的计划与执行

基线 `e7930939f` 已含 #1451。选测器分别保留已识别的方法变化和声明不确定性。
唯一测试载体中随方法新增的普通模块导入可以精确选测。替换导入、未知类声明等
继续选原生分析，并保留已知专项。模型声明仍走原保守判断。
`make verify.contract.mechanism_impact.unit` 用 Git 提交及工作区两种输入验证这一边界。
旧实现丢失权限和打印，8 个子用例失败。R1 的 38 个测试全部通过。

下表由同一输入分别交给旧版 `9e0c9b163` 与 R1。执行列取既有唯一入口的
`CONFIG_FACT_ALIGNMENT`、`FACT_WORK` 和数据库日志。SQL 按固定部分与范围内部分拆开。
准备列包括克隆，独立于 ORM 主体。历史归档与本地环境不同，耗时仅供定位。

| 差异与回执 | 原计划 | 实际执行 | 固定 SQL | 范围内 SQL | 模板准备 / 秒 | ORM / 秒 | 全部 PDF |
| --- | --- | --- | ---: | ---: | --- | ---: | ---: |
| #1451 [旧远端](https://github.com/lidefend/sce-backend-odoo/actions/runs/52499135254/artifacts/18134678354) | 漏付款权限 | 原生分析，186 次契约生成 | 3333 | 26032 | 复用 13.856 | 16.76 | 0 |
| #1451 权限 / 1798540540714351550 | 漏权限，选原生分析 | 付款权限 | 3334 | 1497 | 复用 8.965 | 4.89 | 0 |
| 打印断言 / 1798540581831269273 | 漏权限及打印，选原生分析 | 付款权限及打印 | 3557 | 7393 | 复用 7.852 | 39.1 | 7 |
| 结算受控写入 / 1798540655326174900 | 两项职责 | 合同职责和结算授权 | 3333 | 197944 | 复用 7.584 | 146.25 | 0 |
| #1445 候选域 / 1798540837241626624 | 控件、配置和字段 | 控件、配置和字段 | 3229 | 6323 | 复用 7.411 | 33.96 | 0 |
| #1452 [原候选](https://github.com/lidefend/sce-backend-odoo/actions/runs/52500591574/artifacts/18136876218) | 无业务专项 | 固定部分 | 3333 | 0 | 重建 171.513 | 1.67 | 0 |

#1451 使用 `1a7d1508d..0f336468e` 全部 17 个路径，#1445 使用
`a21a952e0..c868dfb3b` 全部 8 个路径。另两例在临时 Git 仓库以当前源码为终点，
分别恢复 `perf_counter` 导入和打印入口唯一性断言，以及 `write` 的
`"state" in vals and not service_call` 条件。本地将选测输出原样交给
`make verify.product.fact_closure.orm`，只在 #1452 的隔离库串行回放。
尝试编号对应 `.runtime/test-baseline/<编号>/receipt.json` 和 `odoo.log`。
候选域执行控件 3700 条 SQL、配置 2623 条、字段 0 条，无业务回归。结算写入执行两项职责，业务用时 137.501 秒。
打印正例的 7 份 PDF 包括 4 份 `payment.request` 和 3 份 `res.company`，其余案例均为零。
这些数据用于验证路由，最终候选由精确 HEAD 独立验收。

## 浏览器调度

用 `make verify.acceptance.disposable.status` 查看持有人、工作区、运行时间和等待顺序。
使用原受管浏览器目标申请资源。默认等待 1800 秒，可通过 `SC_DISPOSABLE_WAIT_SECONDS`
指定秒数，0 表示只尝试一次。等待期间可在独立终端运行离线检查，保持候选内容不变。
在原工作区运行 `make verify.acceptance.disposable.cancel SC_DISPOSABLE_TICKET=<票号>`
仅撤回自己的等待申请。已取得资源的任务拒绝撤回。

同一仓库各工作区共享 Git 公共目录下的队列，实际写入仍须取得原文件锁。
旧版持有者只能显示进程运行时间，旧版申请者不参与 FIFO。
进程退出由内核释放文件锁，下次访问时回收失效票据。保留的环境仍按原归属核验，
不能跨工作区回收。采购样本 `03d5dc73d` 退出码为 1、清理列表为空，锁释放后仍保留项目。
状态中的 `retained` 显示保留者。受影响的申请继续等待，允许原工作区先恢复自己的项目。
取得锁后复核源码、工作区、运行配置和现存资源。
回滚时先等活跃持有人及等待队列清空，再恢复旧入口，无需清理其他工作区。

## 给公共选测维护者的混合验收样本

使用 #1451 的 `3a70269ac` 分类器和 #1446 的 `2da9bc0fa..f4ef7f52b` 差异，
按路径子集回放。下表列出计划数量，浏览器办理和安装态成功另行验收。

| 输入 | 后端离线 / 8 | 前端离线 / 6 | ORM |
| --- | ---: | ---: | --- |
| ApprovalView.vue 或 approval_workspace_browser.mjs 单独变更 | 1 | 6 | 无 |
| test_approval_contract_closure.py | 8 | 1 | 有 |
| general_contract_views.xml | 8 | 1 | 有 |
| approval_reviewer_guard.py | 8 | 1 | 有，未选中审批专项 |
| approval_policy.py | 8 | 1 | 有，含 approval、payment_reject |
| review_work_item_service.py 与 myWork.ts | 8 | 6 | 有 |
| 未知后端服务路径 | 8 | 1 | 有 |
| 完整 127 个路径 | 8 | 6 | 有，7 项业务回归，无 payment_print |

#1451 合并后的单文件复核确认，`approval_reviewer_guard.py`、
`review_work_item_service.py` 和 `test_approval_contract_closure.py`
均选中 `approval` 与 `payment_reject`。完整样本仍为七项，无打印。
此处只核对计划，实际浏览器办理由审批专题验收。

## 下一轮后端离线选测对照样本

#1453 的 `e7930939f..cfd48067b` 有 9 个路径。两份配置分别是
`contract_execution_component_profile_data.xml` 与 `contract_views.xml`。
`construction.contract` 回读范围含 `amount_untaxed`、`cumulative_paid_amount`、
`historical_amount_pending_confirmation`、`historical_confirmed_paid_amount` 和
`new_system_flow_paid_amount`。该任务登记的工作表契约及金额权限专项 6/6 对应
`00d3d33bb`，六个相关产品及测试文件与 `cfd48067b` 相同，不能计作后者重跑。

`_affected_targets` 中六个产品和测试路径分别使 `backend_runtime_changed` 成立。
无机制变化，`select_targets` 和 `tool_checks` 与后端八项的交集为空。检查 Make
依赖及直接读取的文件后，应区分以下情况。

- `navigation.publication_consumers` 依赖 `nav01.native_authority`。
  其 `fact_layer_authority_guard.py` 扫描全模块 XML，包含这两份配置。
  本次差异没有修改菜单、动作或视图的角色组绑定。
- `unified_page_contract.v2.schema` 是现有跨通道保底项，输入为协议及示例。
- 契约生命周期、节点组件、场景提供者注册、场景壳编译、统一页面组装及工作流动作语义
  六项由整组选中，目前未找到直接输入命中。间接依赖仍需验证。

本轮保留八项。后续用该样本和真实依赖变更的正例核对选测，不据单一样本删项。
