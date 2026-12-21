# MAIN-RELEASE-CORE 主线发布资格验证收敛

## 目标

主线发布资格继续证明 exact main、公共安全、自有核心契约和前端可交付性，
但不再执行与首板核心无关的历史过程矩阵。

## 范围

- P4：主线发布条件、专业/前端事件模式、操作员全量发布调度与证据校验。
- 基线：`8ba263c31ad27e79d7a005eda9573e46cec50875`（PR #1287 合并后的 main）。

## 边界

- 不修改 P0–P3 产品行为、角色、ACL 或业务语义。
- 不部署、不写真实租户数据。
- 保留显式 PR candidate/诊断路径，只收敛主线发布资格链。

## 实现结果

- 主线 `schedule/workflow_dispatch` 进入独立 `mainline_release` 模式。
- 专业链保留 owned-logic 和唯一产品事实闭环 ORM，跳过硬编码离线基线、候选 ORM profile
  与 Release L3 业务完成度过程矩阵。
- 前端链保留 owned-logic 与生产构建，跳过性能控制/探针、完整历史 `pnpm test:release`
  和 managed ORM。
- `release.main_full` 收敛为公共安全、专业核心、前端核心、发布条件四个工作流。
- `merge_policy_gate` 退出主线发布条件，继续承担 PR 合并策略。
- 发布证据继续验证 exact main/tree、运行与尝试身份、必需步骤成功、owned-logic 计划身份
  和最终发布条件，不再要求完整前端历史报告或 Release L3 过程产物。

## 当前验证

- `verify.ci.scheduled_gates`: PASS
- `verify.ci.workflow.contract`: PASS
- `verify.frontend.dev.incremental.unit`: PASS（389 项）
- `verify.frontend.delivery_hardening.guard`: PASS
- 精确 HEAD 的 PR 必需检查及合并后的主线发布资格：待远端执行。

## A01–A06 运行证据整改

- 唯一产品事实 ORM 的准备、生成镜像、执行、取证和清理全部归入
  `owned_logic_checks`，不再跨 Job 传递不可共享的本地运行环境。
- 计划生产器、主线证据校验器和测试夹具统一使用同一离线目标选择函数；
  Backend 8、Frontend 6、Tooling 3 的规划与校验口径一致。
- 产品事实证据绑定精确 head、唯一执行方法、一次执行、数据库、日志摘要、
  两项义务以及 `CONFIG_FACT_ALIGNMENT.result=matched`；缺失、重复、错库、
  错版本、错误方法或错误结果均拒绝。

## B01–B09 调度与验证收敛

- 普通产品变化只进入 `verify.product.fact_closure.orm`。配置 XML 与原生字段
  变化把各自精准 scope 交给同一测试方法，不再启动独立 Odoo selector。
- 普通 PR 不再调用 `backend_impact_suite(product)`，也不运行历史三套全量聚合
  `backend_iteration_lanes`；Demo/Acceptance 仅保留单套件显式诊断，产品 suite
  已从该入口移除。
- 配置专用 PR 的最终裁决改读实际执行产品闭包的 `owned_logic_checks`；新增工具
  检查会先与 owned-logic 工具基线做集合差分，同一目标只执行一次。
- 后端计划中的已选测试与未选测试严格互斥，不再把已选行同时写入两侧。
- 删除未收集的历史过程闭包、只服务它的辅助方法以及历史三套全量聚合器。
- Make、workflow、选择器、路径所有权和运行文档统一为当前首版契约。

## 本轮本地验证

- `verify.ci.workflow.contract`：PASS，覆盖 A/B 调度、发布证据、路径所有权和工作流契约。
- `verify.ci.scheduled_gates`：PASS，发布条件与精确 main 身份语义保持一致。
- `verify.github_actions.security`：PASS。
- `verify.frontend.dev.incremental.unit`：PASS（384 项）。
- `verify.frontend.delivery_hardening.guard`：PASS。
- `verify.product.fact_closure.orm`：PASS，1 项唯一安装态测试，
  `ORM_RESULT_GUARD=PASS`。
- 配置 XML scope 与原生字段 scope 各经同一唯一测试方法执行 1 项安装态诊断，
  均 `ORM_RESULT_GUARD=PASS`。
- `ci.local.iteration`：PASS；59 个变更路径只选择唯一产品事实 ORM，没有旧全量派发。
- 生成测试清单、复杂度报告、覆盖快照与 `ci.generated_reports.guard`：PASS。
- 本地 test profile 曾因 Docker 默认地址池耗尽被阻断；清理未使用网络后恢复，
  未删除卷或其他用户数据。
- 最新候选远端必需检查及最终合并：待提交推送后执行。

## TEST-CLOSE-R2 最终整改

本轮继续限定在 P4 验证与发布工具，不修改 P0–P3 产品行为，不新增 ORM
测试方法、常驻 CI 门禁或跨请求缓存。

### 精准范围与事实对账

- 配置与字段规划先按职责拆分，再分别计算范围；任务登记等辅助文件不再遮蔽
  字段声明。项目视图与付款字段混合变化同时保留
  `configuration_fact_scope` 和 `native_field_scope`。
- 本地增量、冻结的 owned-logic 计划、PR/主线 Job 和 `local.test` 回执共用同一
  scope 内容及 `scope_sha256`；实际执行从计划环境取得两个 scope，回执不一致
  立即失败。
- `product_scenario_seed.xml` 与 `product_policy_menu_sync.xml` 按白名单核对
  安装函数、参数、源文件摘要及数据库回填结果；函数移除、未知函数、额外声明块
  或非字面量参数均拒绝。
- 普通配置对账继续绑定安装值；视图、Action、Menu 及其他原生配置通过正式入口
  矩阵定位真实消费者，并由现有 Contract V2 投影断言检查最终消费结果。找不到
  应有消费者时明确失败。
- 空 JSON 容器按 Odoo ORM 的 `False` 缓存表示归一后与声明的 `[]`/`{}` 比较；
  非空 JSON 值及其他字段仍逐项严格比较。

### 产品事实回执

- 唯一回执校验提取为 `scripts/ci/product_fact_closure_evidence.py`，本地
  `make verify.product.fact_closure.orm` 在 `local.test` 结束后立即校验；PR、
  主线和手动发布证据复用同一校验器。
- 回执必须绑定精确 HEAD、唯一方法、单次执行、隔离数据库、日志摘要、两项验证
  义务、全部 `CONFIG_FACT_ALIGNMENT` 唯一标记、`matched` 结果和实际 scope；
  GitHub Actions 还必须来自 clean 候选。
- `published_snapshot_checked` 保留原始布尔观测值，不把“未检查发布快照”
  改写为“通过”。
- 自动回执守卫已加入现有 `verify.ci.workflow.contract`，并登记到路径所有权和
  本地选测映射；没有增加必需工作流。

### 定向验证

- `make verify.ci.workflow.contract`：PASS，含 8 项产品回执守卫测试。
- `make verify.ci.scheduled_gates`：PASS。
- `make verify.owned_logic_validation.unit`：PASS。
- `make verify.ci.main_full_release.unit`：PASS。
- `make verify.frontend.dev.incremental.unit`：PASS（390 项）。
- `make verify.test.coverage.registry`：PASS（253 个 tag group，32 个 CI 单测脚本）。
- `make ci.generated_reports.guard`：PASS。
- `make ci.local.iteration`：PASS（14 个选中目标，含唯一产品事实 ORM）。
- 场景初始化 XML 的真实 ORM 对账：1 项唯一方法 PASS，
  `scope_sha256=d6c5da397ec5afae99356abd8ff147e11b5974ac8cba884dc3749522253bcede`。
- 菜单策略初始化 XML 的真实 ORM 对账：1 项唯一方法 PASS，
  `scope_sha256=5637283d2836c78166db3171b4e731b67cdbf31299ae26b6b303c5376ce62c23`。
- 项目搜索视图消费者与付款字段 Contract V2 描述符的混合 scope 同时执行：1 项唯一
  方法 PASS，`scope_sha256=7c423c7e154d3114933169082872b6349199f73ca8074f7b88f3ecf7af637602`。
- 显式诊断已验证：安装值漂移、契约投影错误、正式入口消费者缺失及初始化策略
  事实漂移均会失败。该诊断不进入普通产品迭代。

上述本地证据全部来自提交前的改动工作树；最终 PR 仍须由精确 HEAD 的四项必需
检查重新绑定。主线发布资格要在 #1288 合并后按最终 main 单独执行。

## TEST-CLOSE-R3 最终定点整改

R3 只处理独立复审确认的四类漏检，不扩大验证体系：

- 精准消费者探针显式携带 `fact_scope`，只执行当前受影响入口的有效断言；
  代表矩阵的嵌入组件、子视图关系字段和 `save_draft` 覆盖条件仅用于显式全量诊断。
- 配置消费者改为按每条变更记录逐一解析，再合并与去重。一条记录命中不能再掩盖
  另一条未命中；失败信息包含源文件、XMLID、记录模型和目标模型。系统参数审计表
  明确映射到系统参数页的受管写入入口，其他未解析辅助模型继续 fail-closed。
- 原生字段规划区分新增、修改和删除路径。新增模型文件使用空旧声明集合，首次
  字段即进入安装字段与 Contract V2 描述符对账；字段或文件删除保留显式移除义务；
  Git 读取异常与正常文件不存在分开报告。新增文件中的业务方法仍保留自有逻辑
  验证责任。
- 严格回执校验要求 `process_status=0`、`guard_status=0`，并把测试启动、结果汇总
  两侧数据库、对账标记数据库和回执数据库绑定一致。实际对账日志输出本次真正消费
  的 `scope_sha256`，与计划范围和 receipt 摘要统一校验。

### R3 定向验证

- 离线定向回归：324 项通过，覆盖字段新增/删除、Git 错误分类、消费者逐条阻断、
  混合配置与字段范围、非零退出码、错库汇总、标记缺失/重复/损坏和范围不一致。
- `make verify.ci.workflow.contract`：PASS。
- `make verify.ci.scheduled_gates`：PASS。
- `make verify.owned_logic_validation.unit`：PASS。
- 唯一产品 ORM 基线：1 项唯一方法 PASS，实际日志携带
  `scope_sha256=f47281de0322866ea6f7d669ffbab80159bb4dca078c9ab27db86e4383806895`。
- 配置与字段混合真实 ORM：1 项唯一方法 PASS，实际日志、receipt 与范围摘要均为
  `scope_sha256=69b88dee8c37429bd7f57d5377d43c05ae0c5eff6ef3c74c33948a122743a324`。
- 显式数据库诊断：2 项通过，覆盖单入口精准投影、逐条消费者阻断、安装事实和
  投影漂移拒绝。

R3 的远端四项必需检查仍待提交推送后按最终精确 HEAD 重新绑定。
