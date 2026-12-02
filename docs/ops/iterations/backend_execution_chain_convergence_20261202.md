# 后端执行链收敛交付记录

状态：本地收敛实施，远端集成待完成。唯一结果索引为
[当前 run](../../../.agent/runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/run.json)，
设计与后续配置要求见[执行链声明标准](../../architecture/backend_execution_chain_convergence_v1.md)。

## 范围与结果

P0 `smart_core` 统一身份解析、执行策略、主体授权、预览和事务结果；P1 建筑行业、
门户及场景模块使用同一执行入口。P4 验证声明、消费和实际行为，不承载产品权限。
业主仅建立独立产品域身份及显式不可用边界；客户数据、持久数据库、部署不在范围内。
分支为 `refactor/backend-execution-chain-governance-20261202`，起始合并基线为
`58c69ef83baa84522adfb602efb6280d5cf5c06c`。当前主线基线为 `517385a9`，
已通过受管保留历史合并接入（合并提交 `d225e623`），继续已有 PR #1095。
同步工具 59 项回归通过，日志 `published-main-merge-unit-v2.log`；
恢复 bundle 和精确父提交保存在受管同步记录中。

- Handler 自行声明封闭执行策略；family、来源和角色均不推断或授予读写权限。
- HTTP 与内部组合使用安装态注册表和同一 `run`；跨 Handler 直接 `handle` 旁路退役。
  子命令保持 actor、cursor、principal 和预览边界，失败撤销子写入。
- 原生业务动作先校验新鲜动作契约与 actor 权限；附件先授权主体再物化。
  Odoo 请求框架拥有最终提交，失败响应和独立 cursor 共用结果判定。
- P1 重复 app 实现、门户 ping 执行服务、直接模型执行工具路径及业务 HTTP 兼容路由退役。
  场景、pack 和原生侧栏已迁移到 canonical intent，侧栏不再写死角色入口和默认场景。
- 场景和 pack 的 Handler、10 项配置模型 ACL 与原生菜单统一消费既有业务配置管理员组；
  客户配置身份不需要平台身份。配置写入遵守原生 ACL、记录规则及公司登记用途；安装和依赖绑定当前公司，
  重复升级复用安装记录。无真实恢复语义的 batch rollback 已删除。
- 验证层移除旧 semantic/week2/phasex 汇总链和场景兼容协议检查；保留匿名拒绝、
  当前消费者与实际行为验证。同次 Make 执行中仅消除已有完整成功证据的真实重复前置项。

## 验证索引

原始日志统一位于 `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/`。
以下是已完成的局部行为证据，不把历史结果当成最终候选全绿；受影响输入仍须按 run 失效。

| 覆盖 | 已有结果与日志 |
| --- | --- |
| 执行策略、主体授权 | `operation-policy-installed-clean-v1.log`：扩展 9、分派权限 5、原生动作 12 项 |
| 内部组合与配置 | `nested-execution-orm-v3.log`：原生动作 13、配置变更集 31 项 |
| 来源与策略统一 | `execution-descriptor-orm-v1.log`：扩展 11、配置变更集 31 项 |
| 门户退役 | `portal-retirement-orm-v1.log`：12 项 |
| 场景/pack/公司与身份边界 | `configuration-role-orm.log`：配置 13、产品投影 12、配置变更集 31 项；`configuration-transport-final-orm.log`：安装态扩展 11 项 |
| 侧栏默认值消费与选测 | `node-runtime-preflight-fix.log`：侧栏 4、选测 333 项 |
| 入口与行业边界 | `configuration-transport-consumers-v2.log`：兼容业务路由 0，扩展消费者与行业边界通过 |
| 前序增量聚合 | `retirement-validation-clean-iteration-v2.log`：67 目标、1675 测试；仅代表当时输入 |

修复过程的失败日志保留：configuration transport ORM v1 是注册映射接线缺陷，
v2 是测试公司缺少正式用途登记（PIT-016），v3 是旧升级历史 datetime 的 JSON
序列化缺陷（PIT-074）；v1 注册贡献接线遵循 PIT-013。
相应修复没有放宽权限或断言。最终聚合曾因系统 Node 被误判为 npm 二进制而前置阻断，
修正并验证缺失拒绝；第二次聚合在发现平台/业务配置身份混用后主动中断（PIT-002），
以真实客户配置身份补齐成功路径后再冻结，均不记作完整聚合通过。变更影响分析的 13 项当次断言继续保留，并新增零案例/漏检/错误复用拒绝；
历史 acceptance JSON 的字节比对已退出门禁（PIT-020），当次完整结果保存在原运行目录。
清理后缺失资产归零，inventory 测试改为核对真实统计，并验证隔离样例从缺失到修复归零；
不再要求仓库必须保留历史债务。v5 聚合的过时断言失败及已通过目标原始日志保留。
v6 发现退役门户按钮案例残留，已从可执行案例集中移除；历史快照保留。
契约目录不再生成推测示例，缺失历史示例明确记为未记录，不能证明行为通过；
已声明示例继续校验引用和响应，实际行为仍由 ORM/集成承担。
剩余 25 项批量检查集中发现并修复 5 条 smoke 接线旧登记及配置生命周期测试覆盖登记；
4 项契约生成/解码登记纠正为 runtime，临时目录/一致性/权限报告写入 `.runtime/backend`。
另 26 项单元检查集中修复两处旧消费者夹具：操作策略使用实际 Handler 声明，
关系读取使用共享嵌套调用边界；原父子发布及 ACL 断言保留，产品权限未放宽。
v8 去重后暴露 P0A 前端测试只输出自定义 PASS、借用前置测试计数的问题；
现使用标准 Node TAP，独立 1 项完整断言测试通过，零测试拒绝保留（PIT-075）。
剩余 9 项运行态检查全部通过，日志 `remaining-runtime-checks.log`。
历史 semantic 漂移记录保留在
`portal-retirement-exporter-v1.log`，不刷新历史快照制造一致。

远端 smart_core 分片发现旧断言仍要求基类统一声明 `write_proxy`（PIT-020）。
来源元数据不能替代执行策略；改为验证已安装的偏好读取/维护 Handler 同一家族、
不同操作策略及对应副作用，同时保留非业务事实来源断言。
`source-effect-boundary-orm.log`：定向类 79 项通过，隔离库已清理。
v10 发布在推送前停止：已通过的本地回执被检查点错误拒绝，造成整批重复选测（PIT-076）。
已统一回执权威清单、按历史本地/远端划分核验闭环，并把同一迭代范围传到 ORM 类选择。
选测 335 项、ORM 选测工具 17 项通过；未修改历史回执，原 104 目标回执可正常成为检查点。
原始失败与中断记录保留，未把中断聚合记为通过。
v11 在 `7fc55b3c7` 发布成功：实际 12 文件、15 目标、945 项；79 项安装态证据经校验复用。
远端闭环收集器曾将尚不可见的 PR 计划判为无自动覆盖，额外调度 demo 46932481172；
已停止该收集器并修复待定/失败禁止补发的边界，原始运行保留，不作为 PR 成功。
独立复核对 `0ffee16ca` 提出 S1：认证副作用仍声明 read。登录、注销、机器交换和带过期
同步的凭据列表现如实声明 `read_subject_mutation`，原生分组与实际凭据校验均保留。
`authentication-effect-boundary-orm.log`：33 项，含 HTTP 凭据生命周期及预览/只读嵌套提前拒绝；
`authentication-http-login-logout-orm.log`：5 项，含真实注销后 token_version 递增、旧 token 返回401。
旧 CI 两条验收车道还暴露付款台账已发布却仍被夹具当作 Preview；负例改为撤下本事务真实
发布快照后验证拒绝，不修改产品状态推断。`fixture-publication-state-orm.log`：1 项通过。
以上隔离载体均清理；后续按新精确提交重绑复核与远端 CI，不继承旧 SHA 的结论。
`a3dac1baf` 精准聚合 9 目标、253 项通过，独立复核确认原 S1 修复、无剩余已确认 S0–S2。
收尾复现 GitHub 提交索引漏报：按 SHA 查询为空，精确运行46939148449却绑定同一 SHA/PR/base。
共用运行发现增加同工作流最近100条的完整SHA筛选回退；API异常仍阻断，最新失败不退旧成功，
后续运行及 artifact/计划校验不变。18 项单测与真实只读发现通过，独立复核确认范围和校验未放宽。

## 集成与未覆盖项

- 本地：`00dcdf798` 的精准聚合 104 目标、2405 项通过，见 `final-candidate-publish-v9.log`；
  后续修正按受影响输入验证。全模块集成下沉远端，浏览器端 QUnit 未以本地
  Node 函数测试冒充执行。持久数据审计因 `sc_dev_demo` 缺少 `construction.work.breakdown`
  仍为 `not_run + environment_defect`，不授权修复持久库。
- PR：#1095 已发布并就绪；远端来源/副作用旧断言失败已定位并定向修复，
  待修正候选的必需 CI、独立复核与受保护合并；不继承其他提交成功。
- 主线：`517385a9ff0d523e120178dcae8182dfdad2d0f2` 的六条长链已成功，
  由 `MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202` 保存；不重复调度，也不证明本分支集成。
- 部署、真实数据迁移、业主功能及产品拆分发布：未执行。
