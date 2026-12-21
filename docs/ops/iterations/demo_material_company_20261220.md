# Demo 材料档案公司一致性修复

- Baseline: `af4a58af6ca0bc6cdd4ba9b58b2ea88bdddb6967`
- Branch: `fix/demo-material-company-20261220`
- Layer: P1 `smart_construction_demo`
- Status: verification_pending

## 现象

最新主线重建日常 Demo 时，`s80_execution_management_surface` 在创建
`sc.material.catalog` 时被原生公司一致性约束拒绝：场景产品没有公司归属，
但材料档案归属 `base.main_company`。

## 修复

- 将 `sc_demo_product_080_steel` 明确归属于 `base.main_company`。
- 增加 Demo 场景材料档案和绑定产品公司一致性的离线回归。

## 排除

- 不放宽产品材料校验约束。
- 不修改产品 ACL、模型、契约或部署工具。

## 验证

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| Python/XML 语法 | passed | `py_compile` 与 `ElementTree.parse` |
| Demo 离线生命周期 | passed | `make verify.demo.lifecycle.unit`，151 tests |
| 本地运行态 ORM | not_run / environment_defect | Docker 预定义地址池耗尽，尚不能创建一次性测试网络；由精确 PR 头远端检查补证 |

下一步提交当前修正并发布 PR，待远端检查通过后合并，再继续日常 Demo 完整重建验证。
