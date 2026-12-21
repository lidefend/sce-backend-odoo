# 旧工作流契约接口

工作流独立契约已退役。Contract V2 通过 ActionContract 交付原生动作身份、执行参数及办理提示，由 StatusContract 交付当前可见性和执行状态。有效视图交付状态栏和字段只读条件，业务模型裁决状态转换及前置条件，审批资格读取企业审批策略及实际审批实例。

动作输入和提交资料使用 [Contract V2 Schema](unified_page_contract_v2.schema.json) 中的 `actionRule` 和 `actionPresentation`。
