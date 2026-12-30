# #1490 施工进度计量数值口径

标准产品 P1 smart_construction_core。原生 Float 字段、提交校验和项目最大进度汇总直接使用 0–100。表单额外声明的百分比控件触发了与存储口径不符的语义和精度要求。本批仅改原生视图及验证，排除 P0、前端特判、数据转换、权限、菜单发布和 #1484 的 slots 结构问题。

## 原生事实和影响范围

基线 `562bb553e9ecae8eecc43050494f04dc00d64e5f`。实机原件 `progress-create-v2.json` 的 SHA-256 为 `76bad80a432f8658410bf73879b46922885e354fbedff9731877ed51d0963795`。新建请求返回 200，字段类型为 float，描述符为 percentage，有 percent 单位且没有 digits。前端在字段描述符条件校验中拒绝了这一组合。同一表单的工程量字段以普通数值交付。

`menu_sc_construction_progress` 和 `menu_sc_project_progress` 指向同一 `action_project_progress_entry`。当前产品菜单清单发布前者，后者只核对原生动作绑定，不新增菜单或权限。表单沿用模型的“累计完成比例(%)”、帮助中的“35 表示 35%”和非草稿只读条件。列表已按数值交付。仅删除表单的 `widget="percentage"`，原有提交校验和按项目取最大值的口径不变。回退可撤回本次视图差异与配套断言。

## 验证与批次交接

- `verify.business_config.formal_list.unit` 改动前表单投影得到 percentage，改动后列表和表单均得到 number，328 项通过。验证读取实际菜单、模型、视图并调用现有字段装配器。
- 视图结构、导航消费者、场景投影和覆盖登记的离线检查通过。
- 在现有项目经理事务中补充新建契约、保存 35 后失效缓存并重读、草稿编辑契约和提交后只读契约、同一项目最大进度 35 的断言。合成批次在 `verify.product.fact_closure.orm` 的 `roles` 范围核对 `PROJECT_MANAGER_ACCEPTANCE=progress_rate_35_saved_submitted_reopened`。本地未启动服务或写库，未取得该安装态结果。
- 实机原件的 `formStructureContract.slots` 为空，结构验收独立归属 #1484。字段投影通过不代表整个新建页面已通过浏览器验收。
