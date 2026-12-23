# 系统用户批量导入与列表体验

- P0 在通用契约生产端裁决原始上下文，在通用列表组件统一列宽、文本截断和计数。
- P1 在系统用户原生视图声明管理岗位和可选主公司列。管理岗位读取既有能力组，企业业务角色继续独立呈现。
- 校验重复上下文和动态上下文、合成账号真实办理及回读。练习租户仅核对授权记录。
- 回退代码和行业视图声明即可撤销本批页面行为。检查失败或作用域出现偏差时停止进入集成。
- UX-006-R1 覆盖 Web 输入组件族和共享场景原生控件，静态守卫自动发现输入节点。
- UX-018 由角色分配动作提供用户和公司范围，工作页签按该范围复用，并使用业务对象名称。

## 本地续接结果

- 验证基线为 `90c6a48d80f536376354a44f7edc0cfe7ecbc700`，候选包含当前分支的未提交改动。续接修复集中在 SSR 测试夹具、焦点测试的弹层定位和本地 ORM 选测。原有表单告警和焦点断言保留。
- 安装和契约对账通过。唯一选中的方法是 `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`。工作树隔离数据库共执行 1 项，回执同时证明 `database_installation` 和 `installed_facts_to_generated_contract`，包含新增管理岗位字段的选测范围。测试实例清理已核验。见 `.runtime/system-users-continuation-exact-orm.log` 和 `.runtime/test-baseline/1798042706428031212/receipt.json`。
- 沿用本批原有的 clean 环境浏览器证据。桌面端和移动端各完成一条合成用户的批量导入和列表回读。桌面角色页签按用户与公司分开，重复打开同一用户复用页签。见 `.runtime/system-users-browser/result.json`、`.runtime/system-users-browser/tabs.log` 和 `.runtime/system-users-browser/mobile-facts.log`。
- 焦点浏览器测试覆盖 24 个控件，复验 7 个弹层的打开与关闭。SSR 测试通过 73 个用例。选测器通过 391 个用例。见 `.runtime/system-users-continuation-focus.log`、`.runtime/system-users-continuation-form.log` 和 `.runtime/system-users-continuation-planner-unit.log`。
- 完整增量门禁仍阻塞于 `verify.frontend.rendering_detail_state.unit`。按同一锁定依赖在干净基线复现了相同的 8 项失败，涉及页面路由、工作流操作、分析页与企业初始化组件的旧状态绑定，以及企业侧栏目录和分析透视控件的归属缺项。见 `.runtime/system-users-continuation-rendering-baseline-bound.log` 和 `.runtime/system-users-continuation-iteration-r2.log`。
- 增量回执通过 35 个入口，其中复用了 27 个。余下 27 个入口用登记命令单独执行并通过，原失败守卫仍阻塞整轮通过。见 `.runtime/system-users-continuation-affected-contract-tests.log`、`.runtime/system-users-continuation-remaining-local.log` 及上述 ORM 回执。
- 批次处于验证阻塞。主线集成、部署与真实用户验收均处于本地批次范围之外。

## 同步主线后的本地验证

- 在 `fix/system-user-management-current-main` 续接，基线为合并 PR #1347 后的 `791dfda207a328d3a927ad2c3b665ecd6e3c4440`。保留主线的 `mobile` 导入字段、页面渲染规则及 SSR 夹具，合成新缓存版本并更新摘要。原系统用户工作树的 63 个变更路径与同步前逐项一致。
- `make ci.local.iteration` 的 63 个入口均通过，执行 33 个并复用 30 个。唯一 ORM 方法通过，证明数据库安装和生效事实到最终契约逐项一致。隔离测试实例清理已核验。见 `.runtime/system-users-current-main-iteration-r2.log` 和 `.runtime/test-baseline/1798045503715244959/receipt.json`。
- 已用 `mobile` 模板在桌面端和移动端各导入一条合成系统用户，并从列表读回。角色页签通过跨用户区分与同一用户复用验证。见 `.runtime/system-users-current-main-browser/result.json`、`.runtime/system-users-current-main-browser/role-tabs.log` 和 `.runtime/system-users-current-main-browser/mobile-facts.log`。
- 渲染、焦点浏览器验证、前端构建和生成证据检查均通过。串行重跑消除了 clean 容器重启时出现的 Chromium 网络中断。当前批次完成本地验证，等待集成决策。

## PR #1348 第一轮整改

- 管理岗位沿用 Odoo 17 原生 `res.users.has_group`，验证非提权管理员对已保存账号的读取、普通账号、跨公司范围和未保存记录。
- 角色分配页签标识保留目标用户、当前公司和允许公司集合。对排序去重后的公司集合生成固定长度摘要，回归覆盖大公司范围、切换、重复打开和恢复路由参数。
- 契约生产端统一处理静态重复上下文及未解析的原生上下文。列表请求同时转交动态上下文和当前筛选条件。

## PR #1348 第二轮整改

- P0 通用列表请求按原生动作、路由、预设筛选、已保存筛选、分组从低到高传递上下文。后端沿用原生表达式求值并逐层覆盖同名键，列表分页与分组行分页共享请求上下文。P1 管理岗位和页签身份沿用复审通过的实现。
- 本轮复用已有请求回归、列表参数边界及产品事实闭包。以四项精确 HEAD 门禁作为终审输入。
