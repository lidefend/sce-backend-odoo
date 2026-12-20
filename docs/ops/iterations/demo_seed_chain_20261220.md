# Demo 种子链组织范围收口

- Baseline: `e4bcfba2d6b9f44c8f7b4d05edd31537c291eff5`
- Branch: `fix/demo-seed-chain-20261220`
- Layer: P1 `smart_construction_demo`
- Status: active

## 现象

设备计划等场景记录受原生“本人创建或项目成员”记录规则约束。最新主线将设备经办
从项目经办中拆出后，执行管理场景只把物资经办加入项目成员，设备经办仍被原生
数据范围规则拒绝。

## 修复

- 在所有需办理执行管理样品的项目上预告加入劳资、设备、质量、安全、分包及
  项目审批/全功能复核席位。
- 将工资登记样例的申请人改为业务发起岗，使其原生 ACL 与“仅本人申请”记录
  规则同时成立。
- 为调整后的同一 XML blob 登记既有的合成银行账号/证件号误报，保持规则和范围
  不放宽。
- 增加场景组织范围回归，确保领域经办不被遗漏。

## 排除

- 不放宽任何产品记录规则或 ACL。
- 不修改产品模型、契约或部署工具。

## 验证

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| Python/XML 语法 | passed | `py_compile` 与 `ElementTree.parse` |
| Demo 离线生命周期 | passed | `make verify.demo.lifecycle.unit`，152 tests |
| 本地运行态 ORM | not_run / environment_defect | 共享 Docker 地址池耗尽；由精确 PR 头远端检查补证 |
