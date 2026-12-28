# AUTH-NAV-01 自定义角色导航候选独立治理

## 审计范围

以主线 `3f1fbda57779f59d03eb25921e27972c1c4fd754` 为基线。候选来自
[#1410 的只读审计](https://github.com/lidefend/sce-backend-odoo/pull/1410)
（取证时 HEAD 为 `e512fa18ee3263e1a000028ed33e3044bac42b1a`）。
本任务与金额权限独立，保留 [#1408](https://github.com/lidefend/sce-backend-odoo/pull/1408)
已交付的结算入口。此处只记录核验范围和证据，不向运行时提供授权清单。

取原件中的两个 gzip 包，Base64 解码并解压后，分别核对 CSV 的 SHA-256。

| 原件 | SHA-256 |
|---|---|
| 全矩阵 | `b27991f956c7d8a790b27003f8709cd1ec3e3d74ba48f05ffeca0dd7fdbb3472` |
| 分类 | `fd26b0f2c5159bab3645f239b6ca2b566352d23b4abefde27e6f7d9d15600227` |

以能力组 XMLID 和菜单 XMLID 为联合键。使用 smart_construction_core/data 中
business_capability_group_metadata.xml 的可选能力及其编码、product_menu_source.json
的已发布菜单，复核矩阵与二者笛卡尔积相等。另与 formal_business_product_menu_policy_v1.json
中标准版启用且已发布的入口集合对账。44 × 145 共 6,380 对，未见重复或遗漏。

从原始矩阵筛选 window_group_acl_pass、company_scenario 为 True 且 identity_deny_all
的组合，逐字段复核它们与原分类共有的七列。得到 237 对，涉及 34 项能力、75 个入口，
身份均为 restricted。逐项对照 scenario_product_surface.json 的活动场景意图和直属入口类型，
未见差异。这是历史运行结果与主线声明的交叉核对，没有重新执行 6,380 次登录或授权。
矩阵反映身份筛选阶段，最终入口还有显式主路由投影，不能把 237 对全部记为缺陷。

## 核验顺序

| 原始分组 | 对数 | 处理 |
|---|---:|---|
| 合同经办主路由缺失 | 2 | 首批核对收入、支出合同，逐条验证正例、拒绝和撤权 |
| 结算经办已修复 | 2 | 作为回归对照，保留 #1408 的限定范围 |
| 工作台辅助 | 35 | 我的工作 34 对、数据总览 1 对，按工作台契约单独核查 |
| 间接只读证据 | 16 | 只核对独立查看需求，不推导办理权限 |
| 待隔离核实 | 182 | 按下表拆分，核验前维持原有行为 |

下表先区分菜单及动作是否同时直接声明根能力，再看原始模型 ACL 和已核对的场景意图。
数量以本次快照为准，不固化为未来入口数量断言。

| 批次 | 证据 | 对数 | 核验重点 |
|---|---|---:|---|
| A | 直接声明、可写、handle | 91 | 经办 23、审批 41、整改 14、发起 13。分别核对业务操作，审批不推导经办 |
| B | 直接声明、可写、其他意图 | 5 | 显式查看或主数据入口与写权限的差异 |
| C | 直接声明、模型只读 | 68 | 区分查看、报表、审批和办理，不据此增加写权限 |
| D | 缺少直接声明、模型可写 | 18 | 检查组继承和跨场景授权来源，不能由写权限反推菜单 |

## 首批合同经办

原件 NAV_AUTH_CONTRACT 显示，非 sudo 用户的角色版本审批通过后，两个原生菜单均由
不可见变为可见，两个正式主路由仍不可见。原件记录事务已回滚。该结论引用已有隔离回执，
本次独立核对了下列源码事实。

- [原生业务能力](../../../addons/smart_construction_core/data/business_capability_group_metadata.xml)
  声明 contract.operate 可创建、修改并提交合同。
  [原生窗口动作](../../../addons/smart_construction_core/views/core/contract_views.xml)
  分别指向 construction.contract.income 和 construction.contract.expense。
- contract.registration 的 handle 还包含 sc.general.contract（日常合同）。
  [组继承](../../../addons/smart_construction_core/security/contract_settlement_capability_bridge.xml)
  又使合同经办继承结算经办组。这两种关联均不足以证明应增加另一个正式主入口。
- [P1 接线](../../../addons/smart_construction_core/core_extension.py)
  当前只向 principal_primary_menu_xmlids 提供
  [结算经办的限定投影](../../../addons/smart_construction_core/services/role_surface_contract.py)。
  [P0 身份解析](../../../addons/smart_core/identity/identity_resolver.py)
  已支持将明确授权的主路由并入受限身份，并保持一般菜单发现关闭。
  首批缺口位于 P1 的业务授权与正式入口关联，现有证据不支持放宽全局身份过滤。

下一步在既有隔离验证环境使用同一非 sudo 用户核验。按每份生效角色版本独立检查明确选择
的根能力、当前公司与经营方式，不跨版本拼接。沿现有发布、企业启用、菜单、动作、模型和
记录规则逐层核对，最后核对实际打开的场景与模型。验收按相对授权前的新增路由集合判断。

| 场景 | 应验证的变化 |
|---|---|
| 单独合同经办审批生效，两个场景入口均可用 | 收入和支出合同主路由可达，并能完成该角色允许的办理 |
| 仅继承、独立查看、审批或其他角色并存 | 不自动扩大为合同经办，不删除其他合法入口 |
| 日常合同、合同变更、结算入口 | 不随本批自动新增，单独拥有结算经办时保留其合法入口 |
| 跨公司、经营范围不符、企业停用、未发布或显式禁用 | 不新增对应入口，直接请求仍受原有权限控制 |
| 撤销角色和同会话重读 | 仅撤回该版本提供的入口，已有合法来源继续生效 |

## 本次验证

在主线源码运行 make verify.capability.identity_boundary.unit 和
make verify.navigation.publication_consumers.unit，9 组共 259 项通过。未修改运行时代码、
前端、ACL、企业配置和金额权限。尚未在新隔离库逐对复验，未部署。
