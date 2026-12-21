# 原生动作与工作流契约收口

#1315 已并入主线 `0a95c3ec5`，#1317 沿用原 Draft 并以该主线为基线。普通动作直接使用 Odoo 有效视图、ActionContract 和 StatusContract。执行器核对按钮出现位置、最终状态、显式拒绝和窗口动作目标。

工作台事项完成后锁定状态。已完成表单依据现有的锁定事实移除写入保存动作、对应状态和动作依赖。现有产品事实 ORM 验证持久化记录及表单契约，回滚夹具后继续核对安装态配置。

## 现有 WorkflowContract 的实际消费

| 当前事实 | 实际消费者 | 退出 WorkflowContract 的条件 |
|---|---|---|
| 状态字段、状态值、状态栏标签 | `useRecordFormLayout.ts` 优先读取工作流状态栏，具备有效 Odoo 状态栏回退 | 验证原生出现位置、顺序、只读和无状态栏视图的等价性 |
| 动作目录、状态动作矩阵、当前动作资格 | `workflowActionAvailability.ts` 仍按目录和当前行裁决。组装器也收紧显式禁止及确认提示 | 将专有前置条件交给业务模型，将最终可见性、资格、阻塞原因及确认提示交付到现有 ActionContract、StatusContract |
| 业务阶段、可编辑性 | 平台工作流服务用阶段和审批状态计算可编辑性，注入器将裁决交付到 StatusContract | 将实际编辑限制迁回业务模型或有效视图，验证保存动作、字段及在途审批的裁决一致 |
| 审批状态、审批资格 | 平台工作流服务结合 OCA `validation_status` 和 `can_review` 判断，保留部分业务状态兼容推导 | 从审批实例交付实际资格，明确旧状态兼容范围后移除推导 |
| 提交、驳回等语义，参数及确认 | `project_workflow_action_semantics` 将语义和参数交付到 ActionContract，请求前端按原有协议展示交互 | 参数、语义和确认要求由所属模型或现有业务操作声明一次，直接投影到 ActionContract |
| 证据与提交要求 | `_available_actions` 合并证据限制并给出阻塞原因，`ContractFormPage.vue` 使用 `submissionRequirements` 校验提交资料 | 证据由业务检查提供，现有动作和表单校验契约直接消费。复核提示、待上传附件及执行前模型校验 |
| 表单保存含义 | `reconcile_form_persistence_action` 读取 `form_governance` 声明保存及保存草稿语义 | 沿用原有表单治理入口，由平台的持久化动作直接消费 |

普通按钮的身份、名称、条件和执行目标已经由原生事实交付。表中仍有消费者的业务约束按归属迁移后再取消剩余 Profile。工作台事项可作为首个等价性样本，审批、特殊输入和证据齐全的业务单据用于验证迁移边界。

P4 后续事项为失败的产品事实 ORM 保留 Odoo 日志与回执。
