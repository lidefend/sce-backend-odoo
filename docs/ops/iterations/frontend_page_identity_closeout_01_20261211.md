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

## 付款提交通路补充

同一 P0 Web 契约收口范围增加实际用户路径发现的执行入口缺口。P0 `smart_core` 负责按 Scene 原样重读执行契约并核对原生目标。P1 `smart_construction_core` 负责生成付款资金提示和处理步骤。变更影响从菜单和原生 Action Scene 进入的按钮以及付款办理前检查、提交和审批提示。

先验证 P0 执行授权与 P1 风险投影的定向用例，再按仓库规定执行唯一产品事实闭包 ORM 入口。真实 Practice 复验以菜单导航及当前版本回读为准。

- 原始 Practice 菜单证据位于 `.runtime/practice-user-acceptance-20261211/admin-payment-submit-r3.json`。请求有 Action ID 和菜单 Scene 键，缺少菜单 ID，原执行重读因此按 Action Scene 解释。
- P0 通过同一 Scene 投影重读实时按钮契约，对照解析得到的 Scene、Action、菜单、模型和视图，再由现有动作规则授权。P1 为可确认风险投影具体原因和处理步骤，强制阻断仍沿现有策略返回拒绝。
- `verify.execute_button.authority.unit` 47 例通过，`verify.native_view.workflow_action_coverage` 71 例通过，均已写入本 run 的可复用回执。
- `verify.product.fact_closure.orm` 在 `local.test.test` 准备阶段受环境阻断。真实付款提交、审批和状态回读待候选上线后验证。

## 原生视图切换收口

P0 Web 页面入口按当前 Scene 请求选择的视图，屏幕实际模式来自当前生效契约。视图实现缺口与契约矛盾各自显式暴露。P4 路由权威检查保留真实 Python 投影，改用进程参数承载现有小型合成输入。

- 切换视图重新请求同一个 Scene 的目标视图。页面按返回契约生效的视图渲染。记录页清理沿用的集合视图偏好。未就绪的契约投影与终端不支持的视图使用各自的诊断。
- 路由权威与原生修饰器对照恢复了真实 Python 执行，分别通过 8 组用例和 3,739 组差分。原生动作契约消费 9 例，表单返回 17 例，均通过。Web lint、严格类型检查、构建、架构严格扫描及冻结准备通过。当前构建指纹为 `f14515340cd8de594a2aa0063fe6f06f73ae2bb851dc39da74070181613872a5`。
- 本轮规划器可复用两份付款检查、原生动作契约消费和路由权威检查，共四份回执。依赖 Docker 的产品事实闭包与真实浏览器旅程仍待受管执行载体。

## 原生视图可用性呈现

独立工作树以 `80b07f75bf546520e5e1489358d7380dff88207a` 建立，保留原专题分支及只读复用回执。集合视图选择器按原生 Action View Set 的声明顺序呈现。当前端不可呈现、投影未就绪或声明不可切换时，保留条目并禁用切换；明确标示可读列表降级。记录详情仍由记录入口承载。

视图消费 10 例、集合工具栏测试与守卫、视图覆盖、lint、严格类型检查及独立工作树构建通过。渲染器注册表补充终端实际降级状态，契约禁用项仍由声明决定。

## 集合契约请求收敛

P0 Web 客户端沿用服务端声明的缓存策略。Scene 和 Action 共用同一个条件请求实现，缓存按各自完整请求及会话上下文隔离。表单与预览不进入集合缓存，服务端保留每次复验的权限和版本判断。

Scene 与 Action 现在共用集合条件读取和缓存失效逻辑。原生 Scene 身份由返回契约核对，拒绝不同 Scene 的快照。12 个具名用例覆盖同 Scene 的 304、不同 Scene 与 Action 缓存隔离、预览、上下文变更及失败后清理。测试夹具首次完整响应为 4,790 字节，未修改复验响应体为 0 字节。严格类型检查、lint、构建与冻结准备通过。
