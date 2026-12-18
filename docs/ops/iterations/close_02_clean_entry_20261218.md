# CLOSE-02 clean 本地前端入口修复

## 发现

在 `88a96e531` 的隔离 clean profile 完成无 Demo 标准新装并构建自定义前端后，
Odoo 健康，但 nginx 因缺少
`/etc/nginx/sc-routes/routes.map.conf` 持续重启，`local.clean.health` 返回
`frontend_http=000`。

根因属于 P4 本地装配：`config/nginx/templates/default.conf.template` 已改用
生成兼容的命名空间映射 include，但基础 `docker-compose.yml` 没有挂载本地
映射文件；该基础入口也没有对应的本地映射载体。

## 修复边界

- 仅补充基础本地 Compose 的只读 route-map 挂载和静态本地映射。
- 不修改 Odoo 业务、权限、数据库结构、产品契约或自定义前端。
- 不改变 daily runtime 按 duty 生成的映射。
- 由现有 nginx authority guard 覆盖挂载缺失的反例。

## 新装事实发现

nginx 修复后，公开入口 `system.init` 返回 200，标准导航正常交付 2 个入口。
但 D-12 将 `work.my_queue` 的有效 Action View Set 误判为不可渲染：
Odoo 默认 `tree/form` 视图的 `viewId` 合法为 `0`，诊断却要求正数 ID。

定点修复仅让 D-12 按 `action.views` 中实际声明的支持视图类型判断可渲染性，
不再把合法的模型默认视图判为配置错误；唯一产品 ORM 方法增加默认视图回归。

## 同批安装事实修复

首次完整新装还暴露两项初始化缺口：

- 新装后 `base.main_company` 的币种仍为 USD。安装期 XML 与模块钩子虽然会先写入
  CNY，但 Odoo 在全部模块钩子之后才执行 `account` 延迟图表模板安装，并按财政国家
  将币种再次写成 USD。修复在标准产品安装或升级后的 `ir.module.module`
  注册钩子中调用既有 `res.company._sc_ensure_cny_currency()`，位于图表模板安装
  之后；普通服务启动不执行该写回。
- Odoo 原始四个项目阶段仍为 active，与产品七个标准阶段并列；现有
  `_archive_default_project_stages()` 同样未被调用，且原名称搜索不能可靠匹配中文库。

修复接回标准安装钩子，并把原生阶段按
`project.project_project_stage_0..3` XMLID 精确归档，不改业务流程、模型或用户数据。

## 最终隔离新装结果

使用 `sc-local-clean`（`sc_clean`、精确 dbfilter、无 Demo、无验收夹具）重新安装
完整十个产品模块后：

| 验收事实 | 结果 |
|---|---|
| 十个标准产品模块 | 全部 `installed` |
| Demo、验收夹具 | 未安装 |
| 公司币种 | CNY |
| 标准项目阶段 | 产品七阶段 active；Odoo 原始四阶段 inactive |
| 企业角色 | 19 个，全部 enabled，均有 published 当前版本 |
| 审批策略 | 15 条，全部默认关闭，各 1 个建议步骤 |
| 业务记录 | 项目、合同、付款、采购等均为 0 |
| 标准字典 | 34 项，覆盖已声明的基础类别 |
| 成本科目 / 产品分类 / 计量单位 | 29 / 13 / 28 |
| 产品场景 | 49 个 |
| 初始化面板的缺失项 | 岗位、员工任职、角色分配、文档类型、物料目录、项目均按空企业事实报告为待配置 |

`sc.project.document` 的 `doc_type` 是原生必填字段，但各类企业的资料分类属于企业
配置，不应由产品凭空预制。因此 D-07 在空企业中报告缺少 `doc_type` / `doc_subtype`
是有效初始化事实，保留由配置管理员办理。

受管整包升级后，上述标准数量、公司币种、阶段状态与业务记录数量均保持不变；
公开 `/t/clean` 入口完成身份绑定、登录与“我的工作”打开，页面无失败响应和契约缺口。

`make ci.local.iteration` 对当前工作树全部通过；唯一产品 ORM 仍只选择
`TestScenarioDirectInitialization.test_installed_database_facts_match_contract`，
结果为 `database_installation` 与 `installed_facts_to_generated_contract` 的
`matched` 非零通过。同步环境分层文档的导航动作计数为当前权威值 143，
使既有拓扑守卫反映实际事实。
