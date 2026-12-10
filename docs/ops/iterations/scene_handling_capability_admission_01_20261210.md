# Scene Handling Capability Admission 01

## 1. 本轮变更

### 目标

锁定“原子能力进入特定 Scene，再由已发布 Scene 形成产品办理能力”的闭环，并纠正平台与行业职责。

### 完成

- Odoo 原生事实作为原子能力发现和执行 Authority，本项目不复制原子能力注册表。
- `smart_core` 增加通用 Scene 身份、办理能力准入和解析机制。
- `smart_construction_core` 只提供施工场景、原生入口、行业能力组和默认角色数据。
- 142 个施工产品入口全部生成稳定 native-delegate Scene 身份。
- 每个产品入口必须由维护中的产品场景显式准入。
- 企业角色选择产品办理能力，再由平台机制展开到原生能力组。
- 产品事实由 `product_policy_menu_sync.xml` 载入；JSON 仅生成、校验和传递。

### 未完成

- 本批次不验证 Odoo 原生 ACL、Record Rule、Action 执行器或浏览器权限结果。

## 2. 职责边界

- Odoo native metadata remains the atomic-capability discovery authority.
- `smart_core` owns generic Scene identity, admission, version/release semantics, handling-capability resolution, and Contract V2 delivery.
- `smart_construction_core` owns construction Scene content, native entries, industry capability groups, product defaults and role defaults.
- `smart_construction_scene` owns only construction Scene Runtime integration and provider registration.
- JSON files are generated transfer artifacts, not seed, migration or runtime inputs.

## 3. 影响范围

- Materialize product policy facts from Odoo XML on install and upgrade.
- Generate the locked product policy and source JSON from the XML facts.
- Add product handling capability projection from maintained product scenarios.
- Require every product entry to be admitted by one or more product scenarios.
- Replace enterprise role capability-group selection with product handling capability selection.
- 启动链：否
- Contract/schema：是，产品办理能力来源与角色组合输入发生变化
- 路由：否
- 公共 Intent：否

## 4. 风险

- P1：已有产品默认角色版本需要按产品办理能力身份生成新版本。
- P1：未准入场景或没有原生能力组的场景会 fail-closed。
- P2：历史兼容的角色能力组行仍可读取，但新企业角色界面只选择产品办理能力。

## 5. 验证

- `make verify.product.fact_closure.orm`
  - PASS：1 test
  - 结论一：XML 产品事实可以安装。
  - 结论二：安装后的数据库事实与最终生成契约逐项一致。
  - 回读：`CONFIG_FACT_ALIGNMENT={"result":"matched","obligations":["database_installation","installed_facts_to_generated_contract"],...}`
- `PYTHONPATH=scripts/ci python3 -m unittest scripts.ci.test_contract_mechanism_impact scripts.ci.test_backend_suite_plan`
  - PASS：118 tests（闭合验证政策与选测器反向阻断）
- 永久门槛：施工产品迭代只能选择
  `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`。
  任何新增 ORM selector、原生组继承、`has_group`、ACL、Record Rule、Action/Menu 执行、
  用户组分配/撤销/并发、浏览器权限矩阵或 `TestBusinessRole` 类级回归都会在计划阶段
  fail-closed 阻断。
- `python3 -m unittest scripts.ops.test_promote_product_ten_center_policy scripts.ci.test_contract_mechanism_impact && python3 addons/smart_core/tests/test_scene_shell_compiler.py`
  - PASS：63 tests（产品 XML/JSON 投影、P0 准入与解析、Scene 身份）
- `LOCAL_TEST_TEMPLATE_MODULE=smart_construction_core make local.test.test MODULE=smart_construction_core TEST_TAGS=...`
  - PASS：2 tests
  - 结论一：施工数据可在隔离测试库安装。
  - 结论二：安装后的数据库产品事实、Scene 身份、角色目录与最终生成契约逐项一致。
- 不验证 Odoo 原生 ACL、Record Rule、Action 执行器或原生权限组继承行为。

## 6. 产物

- `.runtime/handling-capability-unit.log`
- `.runtime/scene-handling-admission-orm.log`
- `.runtime/test-baseline/1796869311268418583/receipt.json`

## 7. 回滚

- 回退本批次对 XML 产品事实、P0 Scene 办理能力机制、角色版本输入和生成 JSON 的修改。
- 重新运行 `make contract.product_menu.generate` 恢复生成物。
- Odoo 原生原子能力和执行机制不在回滚范围内。

## 8. 下一批次

- 目标：以当前 Scene 准入机制继续完善施工行业场景组合覆盖。
- 前置条件：业务方确认各场景的原子能力、办理顺序和业务结果。
- 阻塞项：无平台机制阻塞。
