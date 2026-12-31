# 初始化清单验证目标只读收口

## 身份与责任

- 基线：`daf917f31d278f9fff055ae1515e987e8a59065e`
- 分支：`refactor/init-data-inventory-readonly-20270101`
- 产品层：P4 验证与交付工具
- 目标：`verify.init_data.fact_inventory.static`

该问题只影响验证过程的工作树隔离，不属于 PC-04 审批产品语义。修复不修改
审批模型、迁移、权限、前端、产品场景或任何 `smart_construction_core` 运行事实。

## 根因与修复

原验证目标直接调用 `init_data_fact_inventory.py static`。该命令是生成器，会重写
三份受版本控制的初始化清单；即使生成结果与现有文件一致，执行中的文件写入和
陈旧报告差异也会使受管迭代判定“源在运行期间发生变化”。

本次将三份报告先在内存中渲染，再区分两个明确入口：

- `verify.init_data.fact_inventory.static` 继续执行既有 `static` 命令，但该命令现在
  只逐字节比较现有文件，通过时零写入，陈旧或缺失时返回受影响路径；
- 显式刷新改由
  `python3 scripts/audit/init_data_fact_inventory.py write-static` 承担，保留完整
  生成能力。

新增单元测试覆盖：干净产物验证通过且文件字节不变；预期事实变化导致验证失败时，
现有三份文件仍保持原字节；CLI 的只读检查与显式写入命令互不越界。

## 验证

| 检查 | 结果 |
| --- | --- |
| `verify.init_data.fact_inventory.unit` | PASS，23 tests |
| `verify.init_data.fact_inventory.static` | PASS，只读 `static` facts=5446 |
| `docs/audit/init_data_01` 工作树变化 | 0 |

修复不部署、不写数据库，也不包含在 PC-04 PR #1536 中。
