# #1494 项目立项的内部审计注记

原真实 Chromium 回执 `ux-local-1230-pm-project-submit-confirm/receipt.json` 中，普通无邮箱项目经理提交立项返回 400，按钮 trace `748168c8-a6c7-48aa-886b-e13b8c61440a`。只读核对该公司没有项目审批规则或审批实例。

Odoo 17 `mail.thread._message_log_batch` 由同一普通用户计算作者，生成 `mail.mt_note` 内部注记，不发送通知。调用点先通过项目业务授权、就绪检查和真实记录写入，安全满足原生私有日志方法的前置权限。已配置审批时由原审批实例继续处理，保留原结果提示。

既有 `make verify.payment.approval_state_machine.unit` 下 `PaymentApprovalStateMachineTests.test_project_approval_does_not_start_lifecycle` 对照直接生效、权限拒绝和审批结果。真实安装态及 Chromium 交项目批次，当前仅离线检查、本地提交。

同一既有验证入口执行 194 项。仅修改定向断言时，立项场景按 `Missing sender email` 失败。修正后该场景通过，整套仍有两处基线安全交底模拟错误，分别缺少 `env.cr` 和 `participant_note`。原始日志保存在 `.runtime/project-initiation-audit-1494/`。
