# 旧共享模板资产跨工作树兼容升级

- 分支：`fix/template-legacy-asset-reuse-20270102`
- 主线基线：`43cdd2d8c76671d478be85ecc47b027e61305248`
- Formal Product Layer：P4
- Layer Target：共享本地 Odoo 测试模板资产兼容分类
- Module：`scripts/dev`
- Reason：旧资产摘要迁移和跨工作树模板恢复属于本地验证基础设施。

## 范围

旧紧凑兼容摘要缺少新格式的 `outside_module_sources`，且其 `module_controls` 混有测试摘要。
本批只对这类旧摘要忽略控制项差异，同时继续严格校验 runtime、镜像、profile、模板模块、
依赖闭包、非 addon 源及运行源码摘要。新格式资产继续严格拒绝控制项变化。

不修改 Odoo 产品模型、数据库事实、产品契约、权限或前端运行逻辑。

## 验证

- `make verify.changed.odoo.tests.unit`：112 项通过，1 项既有条件跳过。
- `make verify.product.fact_closure.orm`：从共享旧基线恢复模板，环境计划为
  `reuse:upgrade`，只升级 `smart_construction_scene`，没有冷建；
  `ORM_RESULT_GUARD=PASS tests=1`，安装态事实与最终生成契约对账通过。
  回执：`.runtime/test-baseline/1798868143522027759/receipt.json`。
- `make ci.local.iteration`：通过，只执行 5 个治理目标；
  回执：`.runtime/frontend-dev-validation/executions/20270102T053737Z-2888409-102631358/receipt.json`。
