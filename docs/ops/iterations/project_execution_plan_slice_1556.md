# 项目执行计划业务化表达与现行计划隔离（#1556）

- 分支：`feature/project-execution-plan-business-language-1556`
- 主线基线：`fbb57470ea2eaee37059a852148b4944b74460b9`
- Formal Product Layer：P1
- Layer Target：施工项目执行计划入口、动作和原生页面
- Module：`smart_construction_core`
- Standard vs User-Specific：施工行业标准事实
- Why Here：现行安排与调整安排的选择、工作项检查和执行计划状态都属于施工行业标准业务语义。

## 本批范围

- 将普通页面中的“WBS 版本／执行结构／完整性校验／发布”改为“项目执行计划／工作项／检查计划／启用执行计划”等业务语言。
- 项目入口优先呈现正在执行的计划；尚无现行计划时只呈现最新可编辑计划，调整草稿与现行计划不混排。
- 单项目菜单直达入口保留模型方法生成的现行计划范围，不由菜单脚本覆盖为“仅按项目”。
- 检查失败定位到具体工作项，并恢复为编制中或调整中；原执行计划保持正在执行。
- 普通列表、表单和搜索不展示内部计划编号与来源计划；动作标题使用业务状态而非编号。
- 调整记录只提供现行安排与历史安排，搜索筛选区分当前执行、正在调整和历史安排。

## 排除

- 不修改权限、审批流程或执行计划状态集合。
- 不新增前端计划选择逻辑，不做全局字符串替换。
- 不写入或迁移持久业务数据库。

## 当前验证

- 精准选择与机制影响回归：`make verify.ci.precise_selection.unit` 275 项通过。
- 本地迭代：`make ci.local.iteration` 12 个目标通过，回执
  `.runtime/frontend-dev-validation/executions/20270102T095152Z-4181261-80396491/receipt.json`。
- 产品事实闭环：`make verify.product.fact_closure.orm` 1/1 通过，回执
  `.runtime/test-baseline/1798883627961973860/receipt.json`；机制未变化时
  `configuration.contracts=0`、`widget.contracts=0`，安装与事实对账成立。
- 本批实际差异未命中契约生成、协议结构、共享机制依赖或运行时派发，因此继承锁定机制；
  产品动作、视图、模型、业务方法、测试和 P4 分类工具不会被误判成生产机制变化。
- 远端精准 HEAD 必需检查在候选发布后绑定。
