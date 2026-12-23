# NATIVE-PARTNER-01

直接使用 Odoo 原生往来单位新增和修改。

`res.partner.create` 与 `write` 的语法树各包含两条语句，先调用 `super()` 再原样返回结果。删除这两处空覆写，将新增和修改继续交给现有 Odoo 继承链。旧 `_sc_sync_supplier_type_fields` 只有定义及注释引用，已一并删除。

`supplier_type_data.xml` 仍在行业模块清单加载，并调用 `_sc_backfill_supplier_type_ids`。回填、删除保护、黑名单、交易资格以及字段和视图声明均已核对并保留。比较整个模块的语法树，差异限于本次删除的三个方法及回填文档字符串。

沿用唯一产品事实 ORM，确认行业模块安装和安装态与契约对账。独立 PR 收集现有四项必需检查。

唯一产品事实 ORM 复用已有供应商字段断言，并核查批量创建及单选修改。旧单选与多选独立读写，业务分类使用原生 `category_id`。
