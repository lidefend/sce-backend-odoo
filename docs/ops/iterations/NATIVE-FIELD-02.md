# NATIVE-FIELD-02

退役旧权限组显示镜像。

基线为 `4f7a85e6d`。删除 `res.users.sc_user_permission_group_ids` 字段和共享计算中的对应赋值，保留 `sc_user_role_group_ids` 的原有只读能力。旧键继续保留在受管用户写入和正式导入的拒绝规则中。

现有原生字段退役映射声明旧字段安装后缺失，替代字段为空。唯一产品事实闭环覆盖缺失、另一只读字段保留、旧格式拒绝、正式授权、撤销及独立授权保留。本批只使用已有的字段缺失结果。

上一批 [31 项裁决报告](../../audit/native-field-01/NATIVE-FIELD-01-review.md) 和 [CSV](../../audit/native-field-01/reviewed-fields.csv) 随本次提交流转。
