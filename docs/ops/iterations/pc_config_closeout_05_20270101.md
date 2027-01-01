# PC-CONFIG-CLOSEOUT-05：业务基础配置产品标准与企业扩展边界

## 身份与范围

- 基线：`8b6ce5f1798e78ca2644bdab30e97276df2f0c6d`
- 分支：`feature/pc-config-closeout-05-20270101`
- 产品层：P1 施工行业标准配置数据
- 模块：`smart_construction_core`

本批复用现有 `sc.dictionary`、`project.cost.code` 和
`sc.project.stage.requirement.item`，不新建预算类型、字典、阶段要求或编号模型。

## 源码事实

- 三类对象共 77 条 shipped 数据：字典 42、成本科目 29、阶段要求 6。
- 现有种子使用 `noupdate="1"`，但模型没有产品来源与写入边界，企业管理员可以修改
  产品标准记录，`noupdate` 不能阻止运行时污染。
- `sc.dictionary` 的唯一约束只有 `(code,type)`，阻止公司/角色范围变体合法并存。
- `sc.dictionary` 的 `scope_type/scope_ref` 继续作为运行时语义作用范围，不另建第二套
  作用域模型；`company_id` 明确企业公司/角色扩展的归属。
- 成本科目已经是成本计划、台账、采购、结算等模型的既有事实源，菜单与动作名已统一为
  “成本科目”，本批不回退名称，也不新增预算类型。
- 阶段要求由项目阶段办理直接读取，产品标准与企业新增项共享同一有效清单。
- `ir.sequence` 的字段白名单和产品序列限制已经成立；本批只补种子升级保护。

## 整改方向

1. 三模型增加显式 `is_product_default`，产品标准只读，企业扩展正常创建、修改和删除。
2. 字典唯一键按类型、编码、作用域和归属公司判定；公司及角色范围企业扩展均按
   `company_id` 隔离。
3. 77 条产品默认记录在种子中显式标记，旧安装通过定点迁移按精确 XMLID 标记，不触碰
   企业记录业务字段。
4. 产品编码序列种子启用 `noupdate`，保护企业已维护的格式；既有字段白名单继续执行。
5. 字典字段默认保持静态：模型 `create` 将产品标准归为共享全局、将企业扩展默认归为
   当前允许公司；不通过动态字段默认表达式绕过原生字段语义证明。

## 验证

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `make verify.business_foundation_ownership.orm` | PASS，18/18；真实执行 `prepare → after_upgrade_1 → after_upgrade_2` | `.runtime/test-baseline/1798774534421210329/receipt.json` |
| 产品默认升级保留 | 77/77 标记恢复，业务字段逐项不变；4 条企业扩展不变 | 同上 |
| 字典范围变体 | 两次升级后旧 `(code,type)` 约束移除，两公司同类型同编码仍并存 | 同上 |
| 产品或用户编号保护 | 产品默认策略写入、删除及越权字段拒绝；自定义序列 `PC05-CUSTOM-` 与 `write_date` 保持 | 同上 |
| `make verify.product.fact_closure.orm` | PASS，1/1；安装态事实、企业设置、角色/字典范围与付款权限回归一致 | `.runtime/test-baseline/1798775858379036633/receipt.json` |
| `make verify.init_data.fact_inventory.static` | PASS；23 个验证器单测及 5452 条静态初始化事实 | 本次候选回执 |
| `make ci.local.iteration` | PASS；执行 24 个受影响目标 | `.runtime/frontend-dev-validation/executions/20270101T035255Z-3153846-925529478/receipt.json` |

升级回放新增存储归属字段 `company_id` 时，Odoo 会正常刷新字典记录的通用审计
`write_date`；回放因此核对产品记录 ID、来源标记、业务字段及企业扩展不变，不把
通用审计时间误报为业务覆盖。企业自定义编号的格式与 `write_date` 仍要求精确保持。

失败记录与分类：

- `.runtime/test-baseline/1798757221571642438/receipt.json`：
  `validation_tool_defect`。回放把新增存储计算字段触发的通用 `write_date` 刷新误作
  产品业务字段漂移；77 条默认记录及 3 条企业扩展业务值均保持不变。
- `.runtime/test-baseline/1798757853390436065/receipt.json`：
  `validation_tool_defect`。数据库 `datetime` 与 JSON 中 ISO 字符串值相同但类型不同。
- `.runtime/test-baseline/1798758561069167211/receipt.json`：
  `validation_tool_defect`。第一次升级后新建的企业字典未跨 Odoo shell 进程提交；
  第一轮内存回读通过，第二轮升级因事务回滚看不到记录。
- 三次修正均只作用于回放夹具；产品保护、唯一约束、序列白名单和企业扩展断言没有
  放宽。相关规则登记为 `PIT-174`。
- `ci.local.iteration` 的首次实质后端门禁发现新增字段使用动态默认表达式，安装态
  原生字段语义无法静态证明，分类为 `product_defect`。按上述第 5 点改为静态字段
  声明并在既有 `create` 边界归一，未增加字段映射或第二套语义表；修复后产品事实
  闭包在 2026-12-31 的候选上 1/1，业务基础定向目标最终为 16/16。
- `.runtime/test-baseline/1798764621662269000/receipt.json`：
  `baseline_evidence_defect`。测试夹具把付款资金控制期硬编码为
  `2026-01-01..2026-12-31`，而 2027-01-01 新建付款使用当前日期，故在 PC-05
  断言之前被既有付款守卫拒绝。当日新建并发布的新模板 key
  `213a65b3201e0684470fa8e6e9163ea3d5140cd682ee146a12c332fe0c4173bd`
  仍复现同一失败，排除了模板跨日假设；规则登记为 `PIT-176`。

上述跨年失败属于历史验证回执。独立 PR #1543 修正测试基线并合并后，最终
`make ci.local.iteration` 与产品事实闭包均已通过；PC-05 产品源码未包含付款业务修改。

## 主线同步

候选通过受管未发布分支入口同步到精确 main
`c093cd6ab940515187fac1aa26dab5d67147d17f`。首次回放仅在两份机械生成报告
（复杂度预算与拆分队列）发生冲突，入口恢复原 HEAD 后以受管再生成模式完成，形成
产品提交 `163b5b37e`、再生成提交 `061d25548` 与基线元数据提交 `b4f23f0fc`。
同步后的业务基础定向目标再次通过 16/16 及三阶段真实升级，证据为
`.runtime/test-baseline/1798766433891748674/receipt.json`；同步未改变 PC-05 产品
语义。`PIT-176` 仍是与批次无关的最终产品闭包阻断。

## R1 角色范围与精确升级身份

独立终审指出唯一索引虽支持 `role`，企业配置管理员写入边界却只允许 `company`。
复核确认 `role` 是正式交付范围：`role_entry` 与 `home_block` 按角色编码投递，企业
初始化诊断也把角色范围字典归到字典管理入口。因此本批补齐企业维护能力：

- 企业角色的公司归属来自既有 `sc.business.role(company_id, code)`，角色编码必须
  存在于目标公司；企业只能创建或修改当前允许公司的角色范围字典。
- `sc.dictionary.company_id` 是企业公司/角色扩展的明确归属；唯一身份包含公司归属，
  允许两家公司在同一角色编码下分别维护各自字典。
- `smart_core` 的既有作用域投影增加归属公司条件，两个启动数据生产者都只在调用者
  授权公司内投递角色范围行，不再因 `sudo()` 读取而广播到其他企业。
- 升级回放模拟旧库 `company_id` 为空的公司/角色行，验证迁移分别按公司引用与唯一
  角色归属恢复，企业业务字段保持不变。

迁移中的产品配置身份收窄为 77 个明确 XML-ID；53 个 `noupdate` 序列身份也逐一列出，
全部对应 `data/sequence.xml`，不再按模块名下所有 `ir.sequence` 泛化冻结。

R1 验证：

- `make verify.business_foundation_ownership.orm`：PASS，18/18，并完成三阶段升级；
  回执 `.runtime/test-baseline/1798774534421210329/receipt.json`。
- `make verify.system_init.menu_boundary.guard`：PASS。
- `make verify.system_init.contract.schema.guard`：PASS。
- 构造启动行投影守卫与初始化事实静态检查：PASS。

`PIT-176` 与 PC-03 正式菜单测试基线由独立 PR #1543 处理。该 PR 经独立终审批准后
squash merge 为 main `8340cd1c45edfacd92fa0f6f5abc54e626727184`，获批源码树与合并
结果一致。PR #1542 随后通过受管 merge-main 同步到该精确 main，开始最终四项验证。

首次同步后的本地闭包：

- 业务基础 ORM：18/18 PASS，三阶段升级完成；
- 产品事实闭包：1/1 PASS；
- `ci.local.iteration`：PASS，执行 24 个受影响目标。

此后 main 合入独立审计提交
`4ce6162f15b9719ca6ec4c99e0a97383c7d1c96f`。PR #1542 已通过受管 merge-main
同步该精确主线并形成候选 `6f50c3cf1177ba58e3073770918ce4a2235e46e9`；产品源码
树未因同步改变。最终回执必须绑定该候选重新取得，不能沿用上一主线的结果。

上一轮同步候选的验证为
`cfedc3898ad71fe4128418ecc70a1a98dfcee5ab`，其对当前 main
`4ce6162f15b9719ca6ec4c99e0a97383c7d1c96f` 的基线绑定与上面的同步候选一致。
该候选上重新取得：

- `make verify.business_foundation_ownership.orm`：PASS，18/18；真实完成
  `prepare → after_upgrade_1 → after_upgrade_2`；回执
  `.runtime/test-baseline/1798777028001617693/receipt.json`。
- `make verify.product.fact_closure.orm`：PASS，1/1；安装态事实与生成契约一致；
  回执 `.runtime/test-baseline/1798777849714519650/receipt.json`。
- `make ci.local.iteration`：PASS；执行 24 个受影响目标，复用 0 个，阻断 0 个，
  未运行 0 个，非零测试合计 1075；执行器因当前候选不能证明远端覆盖身份，将
  trusted scan 显式按 full 模式执行；汇总回执
  `.runtime/frontend-dev-validation/executions/20270101T043131Z-3813546-777729198/receipt.json`。

以上为本地精准验证。PR 合并仍以待发布提交的四项精确 HEAD 远端 CI 和独立终审为准。

发布前复核发现 main 又通过 PR #1547、#1548 前进到
`aed95d33809bc483548d7a1c69457bf013f6cfd0`，其中包含本地测试执行器与增量
工具修改。PR #1542 已通过受管两阶段 `workspace.branch.merge-main` 同步，
形成保留双亲的候选 `60b150613690e8ce7f39cbfaeca7582577daa3ad`。机械生成报告
按合并后源码重新生成；由于验证工具输入已经变化，上述 `cfedc3898` 回执仅保留为
上一候选证据，最终证据必须在 `60b150613` 及后续仅元数据提交上重新取得。

该候选的三项本地验证随后全部通过：业务基础 18/18、产品事实闭包 1/1、
`ci.local.iteration` 执行 24 个目标且非零测试 1078。发布前复核又发现 main 合入
PR #1549，前进到 `dcbc0fe14a5b9793b0a73f977644dd9ca1ed99c2`，并再次修改
`scripts/dev/local_test_runner.py`。PR #1542 通过受管两阶段入口同步形成候选
`c6f333c7958b4a95b2b772e690dffe69c9955a36`；上一候选回执保留为历史，最终回执
必须在当前候选上重新取得。

最终精确候选为
`82180a53382aa5b227faba36a1b8338b9ca4b9f3`，基线为
`dcbc0fe14a5b9793b0a73f977644dd9ca1ed99c2`。在该候选上重新取得：

- `make verify.business_foundation_ownership.orm`：PASS，18/18；重复升级后
  77 条产品配置、4 条企业扩展、两条范围变体及企业编号格式保持；三阶段回执
  `.runtime/test-baseline/1798781897048548955/receipt.json`。
- `make verify.product.fact_closure.orm`：PASS，1/1；安装态事实与生成契约一致；
  回执 `.runtime/test-baseline/1798782608073645706/receipt.json`。
- `make ci.local.iteration`：PASS；24 个相等目标中由受管复用器实际执行 6 个、
  复用 18 个，阻断 0、未运行 0；本轮执行非零测试 300。trusted scan 因当前
  扫描权威发生变化，显式以 full 模式执行 secrets、personal、history 三类扫描。
  汇总回执
  `.runtime/frontend-dev-validation/executions/20270101T055706Z-836177-821778957/receipt.json`。

三项回执均绑定候选 `82180a533`。后续仅文档/元数据提交不改变产品输入，发布候选
仍需以推送后的精确 HEAD 四项远端 CI 和独立终审为准。

## R2：角色归属、跨公司投递与真实旧约束名

独立终审指出的三项阻断已按原模型和原迁移版本修正：

- R2-01：删除 `17.0.0.205` 中按 `create_uid` 默认公司猜测角色字典归属的回退。只有
  角色编码在所有公司中唯一时才恢复归属；多公司同码且缺少明确归属的历史记录保持
  `company_id=NULL`，启动投递按缺失公司归属 fail-closed。
- R2-02：`smart_core` 与行业扩展生产者都把授权公司过滤下推到带 `limit=200` 的查询，
  不再先读其他公司的前 200 条再丢弃。角色桶按 `(role_code, company_id)` 隔离同码
  企业；既有 `__global__` 桶仍保持单组，entry 携带所属公司以区分来源。
- R2-03：迁移改为删除 Odoo 对 `_sql_constraints` 实际生成的
  `sc_dictionary_sc_dict_code_type_uniq`；三阶段升级回放也创建同一真实约束名，不再
  以手工简称掩盖升级问题。

真实安装态定向回执：

- `make verify.business_foundation_ownership.orm`：PASS，20/20；真实执行
  `prepare → after_upgrade_1 → after_upgrade_2`，77 条产品配置、4 条企业扩展、
  两条公司范围变体和真实旧约束删除全部通过；回执
  `.runtime/test-baseline/1798786753504211804/receipt.json`。
- 该回执包含：205 条越权公司高优先级记录不挤占真实授权记录、两家授权公司相同角色
  编码配置按所属公司分开、歧义历史角色字典两次升级后均保持未归属。

整改过程失败记录按原回执保留：

- `.runtime/test-baseline/1798785217848389942/receipt.json`：`product_defect`。
  首次查询下推实现错误地把 `False` 混入三项合法 scope，并把 `__global__` 按公司
  拆组；同时新增扩展断言缺少与正式上下文一致的读模型提升。
- `.runtime/test-baseline/1798785703222779247/receipt.json`：`product_defect`。
  移除混合 scope 值后，`__global__` 仍因按公司拆组而丢失原有全局记录；改为全局桶
  保持单组、entry 携带公司归属。
- `.runtime/test-baseline/1798786186645047898/receipt.json`：`validation_tool_defect`。
  20 项运行测试已全部通过，升级夹具把“唯一角色码”和“共享角色码”两个历史字典
  标反；修正夹具后真实三阶段升级通过。

发布前 main 又通过 PR #1551 前进到
`b5d52ec2f0ba19007ea54b515a0057e844de769d`。PR #1542 使用受管两阶段入口同步，
形成候选 `3c66ec41738ee8081f550ad11242e6b45413ba70`。该主线变化触及 P0 契约
生产链，因此业务基础 ORM 回执继续有效，最终产品事实闭包与本地迭代必须在合并后的
候选上重新取得。

最终 R2 发布候选为
`50507bd6c6a0e0287dca54918e41d87bdc00416c`，基线为
`b5d52ec2f0ba19007ea54b515a0057e844de769d`。最终回执：

- 业务基础 ORM：PASS，20/20，真实三阶段升级；候选
  `0b7c2b35d` 与最终候选的迁移、模型及测试文件内容一致；回执
  `.runtime/test-baseline/1798786753504211804/receipt.json`。
- 产品事实闭包：PASS，1/1；安装态事实与生成契约一致；回执
  `.runtime/test-baseline/1798787450249433698/receipt.json`。
- `ci.local.iteration`：PASS；24 个受影响目标中受管复用器实际执行 8 个、复用
  16 个，阻断 0、未运行 0；本轮执行非零测试 327。trusted scan 因扫描权威发生
  变化，显式以 full 模式执行 secrets、personal、history 三类扫描。汇总回执
  `.runtime/frontend-dev-validation/executions/20270101T071546Z-1294656-944486972/receipt.json`。

R2-01～R2-03 已由真实安装态三阶段升级与最终产品事实闭包同时验证。PR #1542
继续保持 Draft，等待最终待发布 HEAD 的四项远端 CI 与独立终审。
