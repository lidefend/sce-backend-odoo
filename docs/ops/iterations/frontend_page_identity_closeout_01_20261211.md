# Web 页面身份收口 01

P0 Web Contract V2 消费和活动页运行时。表单操作目标由已生效页面契约确定。当前 Scene 的集合、草稿和记录拥有独立活动身份。

| 验证责任 | 状态 | 入口或依据 |
| --- | --- | --- |
| 基线候选身份 | required | Git 分支、完整 HEAD、完整工作区状态 |
| 后端模块和产品事实闭包 | excluded | 本批修改 Web 消费机制 |
| 契约与行为回归 | required | contract basis、stable projection、record form return、create record user journey、state dashboard |
| Web 静态与构建 | required | lint、strict typecheck、build |
| 浏览器业务旅程 | required | 受管前端验收入口 |
| 远端集成 | required | 精确 PR HEAD 官方门禁 |
| 主线发布 | excluded | 主线独立发布验证 |

## 变更

- 页面 URL 清理历史模型、动作、菜单和视图身份。正式表单使用同一份 Scene 契约的模型和动作目标，缺失或冲突显式报错。
- 新建活动实例在路由提前放行前生成，实例 ID 随活动路由保留。集合、草稿和已保存记录各自有活动键，创建成功按已捕获的草稿键退役来源活动。
- 页面契约请求只在对应活动和上下文代次内生效。切换预览或请求身份时，前一个契约不会用于新目标。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 路由、契约依据与稳定投影守卫 | passed |
| 新建返回、跨模型导航、创建旅程、活动页状态、保存失败恢复 | passed。本批新建返回 17 例，活动缓存身份 14 例 |
| Web lint、严格类型检查及开发构建 | passed。构建指纹为 `99b7131016d13826bc1bab1b2cb774a55e036f29b776005df996eb1bf73df128` |
| 冻结准备与生成证据校验 | passed |
| `make ci.local.iteration` | interrupted。到达 `verify.nav.pro01r.route_authority.unit` 后在 Node 向 Python 管道写入输入处挂起。Node 22.17.0 复查和最小管道探针均超时 |
| 候选浏览器旅程 | not_run + environment_defect。本地 Docker 套接字拒绝访问 |
| 远端 PR 集成 | not_run + environment_defect。本地 Git 传输无法解析 GitHub 主机 |

原始日志保存在 `.runtime/agent-runs/FRONTEND-PAGE-IDENTITY-CLOSEOUT-01-20261211/`。本批回滚方式为回退专题提交。
