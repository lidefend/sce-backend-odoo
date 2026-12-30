# 新模块原生控件增量验证

P4 标准交付工具。基线 a431f8db58470d77c7413aeb1e17de6e812d96a6，初始树干净。
原生配置和正式发布器负责事实与控件语义。仅修复选测和安装态诊断，排除产品权限、新注册表、全量重扫、冷装和 18081。
回放 #1501 的 Git 差异，使用 verify.contract.mechanism_impact.unit 下 ContractMechanismImpactTests.test_native_widget_scope_follows_installed_record_types_and_manifest、test_widget_scope_expands_for_one_unresolved_identity_even_with_a_match 和新模块外部 Action 用例。沿 verify.daily.published_face.target.unit 核真实发布预检和原生控件判断。回滚仅本次变更。

## 差异与证据

- #1501 原头 0e675b17b 相对共同基线 1c983e363 有 23 条路径。原计划与两次离线复算的 scope 完全相同，已选择仓库设置和父菜单。原归档未见已完成的 ORM widget 阶段。
- 以原策略与归档原生主表单模拟 get_view，两版选择器均只命中 149 个入口中的仓库设置。stock.action_warehouse_form 下的 resupply_wh_ids 使用 many2many_checkboxes，既有注册表判定不支持。未提供真实投影引起的缺契约提示只属于模拟边界。
- 新模块在 Git 基线确无清单时按新增数据选测。合成 partner_extra 绑定外部 base.action_partner_form 和 res.partner 继承视图，工作树与提交均选中两个标识。未加载 XML 排除。损坏清单或基线不可读仍保守展开。
- 对账复用正式发布草稿组合，按场景绑定选中 1/2。既有 many2many_tags 命中投影检查，缺投影、未知语义、有效视图取回失败及缺失安装记录分别阻断。保持原权限和正式预检裁决。离线替身只提供安装边界，不能证明实际继承合成、岗位可见或运行态交付。
- verify.contract.mechanism_impact.unit 通过 44 项，verify.daily.published_face.target.unit 通过 38 项。原件在本树 .runtime/agent-runs/NATIVE-WIDGET-INCREMENTAL 下的 replay-before/after、warehouse-original、warehouse-boundary、red、focused-01 和 preflight-01 日志。
- 生成器同步两份代码规模派生报告。计划仍选唯一产品事实 ORM，受本轮禁止冷装与运行库冻结限制未执行。未发布、未部署。
