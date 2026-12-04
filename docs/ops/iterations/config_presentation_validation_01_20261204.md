# 配置事实与前端呈现精准验证

基线：`8b566f6615883d5f8a5579d0c785791f78822edc`。P4 标准工具专题。

目标：复用现有本地与远端入口，由同一精确差异证明选择受影响验证；配置、机制、权限与工具变化不能混同。

| 门禁 | 状态 | 入口/依据 |
| --- | --- | --- |
| 身份、边界 | required | 当前工作树与精确 base/head |
| 产品模块基线 | excluded | 此专题不修改产品运行代码；选择器测试须证明产品责任不丢失 |
| 选测器及消费者 | required | verify.frontend.dev.incremental.unit / verify.ci.workflow.contract |
| 产品契约与前端构建/浏览器 | excluded | 此专题没有产品源修改；检查新车道对后续产品变更的要求 |
| 本地精准验证 | required | ci.local.iteration |
| 远端集成 | required | 精确 HEAD 四项必需检查 |
| 定时发布与部署 | excluded | 本专题只调整迭代验证 |

未知、混合、安全或机制输入变化仍采用既有保守验证；不以配置扩展名推断低风险，不使用 ci:candidate 补发普通 PR。

状态：实现完成，本地受影响验证通过；未推送、未进行远端集成或部署。

验证工具失败记录（PIT-017）：旧 workflow 字段名称断言未同步；原日志 `.runtime/contract-mechanism-selection-v2.log`、`v3.log`。已改为检查独立机制判定字段，保留 full 分支行为。早期未 begin 的手动测试不伪造回执；后续由受管入口重新登记执行。

增量检查首次发现新独立 plan Make 入口没有消费者引用（PIT-012，`.runtime/contract-mechanism-ci-local.log`）。已移除平行入口，直接复用原有 `verify.frontend.dev.incremental.plan`，没有抬高覆盖基线或增加豁免。

后端范围：首批覆盖 smart_construction_core 已有原生视图/菜单/窗口动作 XML 配置；真实配置事实 ORM 1 项通过，复用工作树模板（receipt `.runtime/test-baseline/1796351062404265038/receipt.json`）。不变机制不再触发整模块和无关依赖消费者；新增/删除记录、权限/查询策略、业务 seed、命令及混合源码变化保留原车道。

环境缺陷（PIT-084）：原 artifacts 为 root 所有空目录，host 写入守卫失败，重命名也被环境拒绝，原目录未变。把本地工具自测输出明确指向工作树 `.runtime/ci-host-artifacts`，GitHub Actions 仍检查真实 artifacts；正反例证明 CI 默认路径未变，没有改写权限或关闭守卫。

测试断言修正（PIT-017）：新增后端计划测试曾按 list 计算 shard 长度，实际 shard 是带 tasks 的对象；改为计算真实 tasks 数，仍要求一个配置任务。

选测登记修复（PIT-088）：产物目录守卫测试原本无本地路径映射，增量计划正确拒绝；已把守卫及测试映射到已有 scheduled_gates 目标，没有跳过未知项。

覆盖登记修复（PIT-012）：新 ORM tag 补齐 class-selected 处置，新 CI 测试脚本登记真实 Make gate，并通过既有 export 更新覆盖快照；未改变任何覆盖阈值。

实现：本地与远端共用独立因素判定；符合范围的 native configuration 在本地替换重型 ORM，在远端输出单模块/单测试类 focused plan。冻结计划、执行输入指纹和隔离回执均绑定新判定代码与策略，防止范围变更后复用旧规则。

已验证：配置事实真实 ORM 1 项；机制/配置选择正反例 9 项；CI workflow contract 全套通过（完整结果见 `.runtime/contract-mechanism-ci-workflow-v2.log`）。最终增量验证继续记录在 `.runtime/contract-mechanism-ci-local-v6.log`。

最终范围证明采用 JSON 原生列表，往返后与重算计划严格相等；篡改 configuration_fact_scope 的计划必须在执行前拒绝（PIT-082）。本地增量 v6 已通过全部 11 个目标，收尾序列化回归在 v7 验证，未触发额外产品 ORM。

最终本地增量 v7 通过全部 11 个目标；回执 `.runtime/frontend-dev-validation/executions/20261204T023857Z-2880609-29654970/receipt.json`，日志 `.runtime/contract-mechanism-ci-local-v7.log`。日志中的 child.unit 失败行为是 349 项规划器单测覆盖的负例，顶层目标及最终执行结果均为 PASS。远端 CI 尚未执行。

主线集成授权：所有者要求“集成主线”。发布预检识别测试清单陈旧（PIT-012），通过 ci.delivery.freeze.prepare 更新测试资产与复杂度派生报告；不修改产品源码或覆盖基线。沿用 squash 合并方式，待当前 HEAD 独立复核和必需远端 CI 通过后执行受保护合并。

独立复核修正：发现 app/contracts/v2 外实际 decoder 未纳入机制因素；扩展为 app/contracts/** 并加入 onchangeFeedbackEvaluation.ts 与 unifiedPageContractV2.ts 实际路径反例（PIT-088）。配置事实继承对齐的所有者裁定不变。

所有者追加修正：旧 make/ci.mk 多片段工具改动被扩大为三类后端全量，改为精确 Git 上组合 P4 片段证明；保留其他字节、既有目标前置依赖、共享变量、执行器和未知变更的保守范围。新增反例覆盖混合运行时与 Make 注入。首轮测试遇到 package/direct-script 导入差异（PIT-017），仅对测试导入范围补齐脚本目录。

组合证明验证通过：选测/closure 正反例 9+62+37+21 项；ci.local.iteration 执行 5 个受影响目标全部通过，回执 `.runtime/frontend-dev-validation/executions/20261204T025707Z-3077208-993619524/receipt.json`。独立增量代码复核无 S0–S2；当前待冻结新 HEAD 的远端 CI。

实际候选计划发现两项残留粗粒度触发（PIT-088）：两份纯规划器测试仍归 backend_tooling，新增 tests/__init__.py 注册使 focused 回退 full。已将前者登记到既有 P4 工具测试分类；后者仅允许精确 Git 中对本次新增普通测试文件的直接相对导入增量，保留原顺序/集合，其他初始化语义保守回退。真实计划回读 closure=false，focused 仅 smart_construction_core 新配置事实测试方法；完整 CI 工具契约及 closure 单测通过。

独立复核补齐新注册的继承测试与纯 Python 分支：新注册文件每个类都必须可枚举，否则回退；ORM 选整类含继承方法，纯 Python 保持整文件执行，避免空 ORM selector 的 KeyError（PIT-017）。混合不可枚举继承类、整类/整文件选择均有回归。

远端 fb1eb5d2 的 public_guard 失败根因是新增测试仅支持包导入，直接脚本入口缺 scripts 包；merge_policy 为连带失败。清除 PYTHONPATH 在本地复现后修为脚本目录导入，直接入口通过（PIT-017）。增量校验另检出两个工具测试被附带额外 closure 自测；为其独立登记既有 workflow 工具目标，保持精准本地选测断言。旧 HEAD 的取消/失败不作为新候选通过证据。

最终追加修正本地通过：直接脚本入口 54 项、模块选测入口及 closure、349 项本地规划器测试均通过；最终增量执行 6 个目标全部通过，回执 `.runtime/frontend-dev-validation/executions/20261204T030916Z-3224907-76748166/receipt.json`。生成证据预检通过；独立代码复核无剩余 S0–S2，待新提交远端验证。

6fff05c7 远端已验证 demo/acceptance 跳过、product 为单 focused task；执行前 frozen-plan 校验发现复用分配器重新生成整模块任务，注入独立审计排除 tags，导致与 focused 源任务不一致（PIT-082）。本地同计划复现后改为 focused 仅分配已证明任务并更新耗时，不重建选择器；RUN/部分REUSE/全REUSE的JSON往返与篡改拒绝有回归，冻结校验不放宽。

所有者要求拆分第三项质量触发：共享 backend_test_scope 证明用于质量分类和focused计划，纯测试及安全登记从产品runtime投影排除，ORM不取消；helper纳入远端计划、isolated回执和本地checkpoint输入。复核补齐 tests+数据库生命周期工具混改仍保留 module_suite（PIT-088），单独生命周期工具仍为 managed_acceptance。

第三项质量拆分最终本地验证通过：直接脚本55项、workflow contract及既有规划器回归通过；ci.local.iteration全部12目标PASS，回执 `.runtime/frontend-dev-validation/executions/20261204T033134Z-3415683-758045447/receipt.json`。配置ORM复用非零通过证据，未重建产品环境；独立复核S2已关闭。
