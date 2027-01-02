# 配置验证前置阻断与文件级选测收敛

- 分支：`feature/p4-validation-fastfail-precision-20270102`
- 主线基线：`7e91721b9bbc5c84ad531d7bd60bbad8ddcc14a4`
- Formal Product Layer：P4
- Layer Target：本地配置事实验证与增量选测路由
- Module：`scripts/dev`、`scripts/verify`
- Reason：配置事实映射和本地选测均属于 P4 验证基础设施。

## 范围

- 配置事实范围存在 `unresolved_fact_scope` 时，在 managed runtime、模板准备和数据库启动前失败。
- 将 `project_core.py` 对付款审批状态机检查的整文件路由收敛到该检查实际编译的付款生命周期方法。

不修改 Odoo 产品模型、数据库、产品契约、权限或前端运行逻辑。

## 验证

- `make verify.changed.odoo.tests.unit`：112 项通过，1 项既有条件跳过。
- `make verify.frontend.dev.incremental.unit`：409 项通过。
- 实际 `#1556` 变更集只读重放：不再选择
  `verify.payment.approval_state_machine.unit` 和
  `verify.unified_page_contract.v2.assembler`；产品事实闭环、菜单/视图守卫和项目中心守卫保持选择。
- 已记录 `PIT-178`：未映射配置范围必须在运行态前阻断。
- 已记录 `PIT-179`：整文件选测必须按真实变化方法收敛。
- 远端准确 HEAD 必需检查：待候选发布后绑定。
