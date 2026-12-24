# 产品使用验收问题管理

企业实际使用中发现的问题统一登记到 GitHub Issues，选择「产品使用验收反馈」。已登记的问题在原 Issue 补充进展和复验结果。工程缺陷、已批准需求和工程治理继续使用各自的工程模板。[长期任务控制台 #115](https://github.com/lidefend/sce-backend-odoo/issues/115) 继续用于长期任务调度。

## 分诊和标签

表单默认添加 `type:product-acceptance` 和 `status:triage`。技术负责人根据影响补一个问题类型、一个优先级和一个当前状态。表单里的问题类型供分诊使用。

| 类型标签 | 使用场景 |
| --- | --- |
| `product:workflow-blocked` | 正常操作无法完成业务流程 |
| `product:defect` | 现有功能的结果或行为有误 |
| `product:experience` | 可以办理，入口、操作或反馈存在困难 |
| `product:request` | 新能力或业务流程改进建议 |

| 优先级 | 判断依据 |
| --- | --- |
| `priority:P0` | 关键业务无法继续、发现数据错误写入或权限隔离失效，需要立即处理 |
| `priority:P1` | 核心业务明显受影响，或多个用户持续受阻 |
| `priority:P2` | 影响局部流程，有可靠临时办法，可以排入迭代 |
| `priority:P3` | 轻微体验问题或待评估的改进建议 |

| 状态 | 含义 |
| --- | --- |
| `status:triage` | 待确认复现、影响和处理归属 |
| `status:needs-info` | 等待提报人补充可复现信息 |
| `status:ready` | 已确认，等待安排修复 |
| `status:in-progress` | 正在修复或技术验证 |
| `status:awaiting-uat` | 修复已送达可验收环境，等待业务人员复验 |
| `status:uat-passed` | 业务验收人已按约定条件确认结果 |

## 关联交付和关闭

1. **产品验收 Issue** 使用普通引用 `Refs #编号` 或 Issue 链接关联 PR。PR 说明验收环境、版本、使用角色、复验步骤及预期结果。PR、提交说明和 Development 侧栏都应避免设置会在合并时关闭该 Issue 的关联。[GitHub 关联与自动关闭规则](https://docs.github.com/zh/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)
2. 修复进入可用的验收环境后，在原 Issue 记录版本、测试入口和复验条件，状态改为 `status:awaiting-uat`。提报人或指定业务验收人实测通过后，记录验收人、日期、角色、版本和结果，再标记 `status:uat-passed` 并手动关闭。复验失败时记录原因，转回 `status:ready` 或 `status:in-progress`。
3. 重复或明确不做的产品问题，由负责人说明原因并手动关闭。重复项链接到继续跟踪的 Issue。后续复发可重开原 Issue。
4. **普通工程 Issue** 在技术验收和相关检查通过、合并即可结案时，可以用 `Closes #编号`。还需其他交付条件的工程 Issue 使用普通引用，达到条件后手动关闭。
