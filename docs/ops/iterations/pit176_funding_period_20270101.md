# PIT-176：付款权限夹具资金控制期随被测日期收敛

## 身份与责任

- 基线：`c093cd6ab940515187fac1aa26dab5d67147d17f`
- 分支：`fix/pit-176-funding-period-20270101`
- 产品层：P4 验证基线
- 模块：`smart_construction_core` 测试夹具

付款金额权限测试把资金基线控制期固定为 2026 自然年，而付款申请日期来自
Odoo 原生当前日期。进入 2027 年后，测试在付款业务断言之前被既有控制期守卫
拒绝；这不是付款产品或 PC-05 配置缺陷。

本批仅让夹具以被测付款申请日期推导同一自然年的控制期，保留付款提交、资金
上限、金额权限和日期守卫断言。不修改付款模型、ACL、Record Rule、产品配置或
模板复用机制。

## 验证

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `make verify.product.fact_closure.orm` | PASS，1/1；安装态事实、企业范围正式菜单、付款提交、金额权限和资金上限回归完成 | `.runtime/test-baseline/1798772146108108482/receipt.json` |
| 复杂度派生报告 | 仅测试文件行数 `7673 → 7683` | `docs/engineering_convergence/complexity_budget_report.md` |

## 同批独立测试基线：企业范围正式菜单

R1 触发企业业务回归后发现，旧断言仍等待 PC-03 已停用的
`smart_construction_scene.menu_sc_enterprise_business_scope`。正式入口已是
`smart_construction_core.menu_sc_product_scenario_business_config`。

本批只把测试预期改为核对正式菜单存在且历史菜单不再投递，不修改菜单、Action、
场景或启用事实。
