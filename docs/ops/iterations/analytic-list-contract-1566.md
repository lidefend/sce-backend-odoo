# 分析分配列表原生控件契约

GitHub #1566，来自 #1559 的独立机制修复。

仅为原生列明确发布的分析分配控件传递已有加权关系声明。

## 最新主线复现

在 rebase 前的当前主线 `9cf65fecd67d7f1fc140eb754df515a16e4baa11` 上，使用
`test_ui_contract_v2_boundaries.py` 的现有独立加载器调用
`_view_column_schema_by_name`。输入为唯一一个声明了
`widget_source=native_explicit` 的 `analytic_distribution` 原生列，且列上已有
`widget_semantics.kind=weighted_relation`。结果如下：

- 生成的列 schema 只保留 `widget` 和 `widget_source`；
- `widget_options` 缺失；
- 关闭修复时该最小输入稳定复现 #1566，而不是依赖历史页面数据。

因此问题在当前主线仍存在，整改范围继续限于原生列声明到列表字段描述符的现有传递链。

## 验证

- `make verify.unified_page_contract.v2.assembler`: PASS。定向测试 73 项通过，汇编器 guard 的 4 份输入来源一致。
- `make ci.local.iteration`: PASS。受影响集合为 18 个目标；9 个目标复用原回执，9 个目标在本次精确候选重新执行，包含唯一产品事实 ORM、列表边界、契约动作、运行时、状态、稳定投影和汇编器守卫。
- 修复只复制已有 `widget_semantics.weighted_relation` 到同一原生分析分配列的 `widget_options`；普通 JSON 或未显式声明的列保持原样。
