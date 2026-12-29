# DEV-VERIFY-PERF-01 本地验证和共享浏览器

归属 P4-DELIVERY-EFFICIENCY-20261229。开发基线为 #1450 合并后的 `d724c24d5`。
公共选测、模板身份、远端 CI 和唯一 ORM 的检查集合由 #1451 维护。本专题消费其输出。
#1446 的运行环境、租约、业务代码和 CI 独立保留。待 #1451 合入后核对统一回执。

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

需由公共选测维护者核对单改 `approval_reviewer_guard.py` 的审批专项映射，
以及浏览器脚本变更对应的实际办理路径。完整混合样本同时改动了策略文件，
会掩盖单文件漏选。未知影响范围继续按所属范围保守执行。
