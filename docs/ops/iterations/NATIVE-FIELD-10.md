# NATIVE-FIELD-10 系统用户手机号原生化

系统用户原生视图、受管写入及导入使用 `res.users.mobile`，由 Odoo 保存在关联联系人的 `mobile`。历史 `res.users.phone` 继续存储原记录。旧 CSV 须重新下载模板。

复用唯一产品事实 ORM 和四项远端必需检查。回退以撤销独立 PR 为准。
