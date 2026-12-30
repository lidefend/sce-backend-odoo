# 本地发布读回

P4 标准本地开发工具。原基线 a431f8db58470d77c7413aeb1e17de6e812d96a6，原树干净。
本地升级缺少草稿与有效快照的差异反馈。复用原发布服务、原租约和两库身份。范围仅由现有 Make 编排选择，默认保留平台同步。候选代码不改 P0/P1、配置事实、权限或日常发布。

沿用 make verify.local.development_lifecycle.unit 的 scripts.verify.test_local_dev_product_release_prepare.LocalDevProductReleasePrepareTest。
test_upgrade_release_readback 验证相等、增量、同数变化及无快照。test_release_scope 验证默认跨库、显式单库及非法范围。test_runtime_release_uses_the_same_policy_and_commits_only_after_integrity 验证正式冻结、完整性和提交顺序。test_platform_release 验证平台消费同一来源。回滚限本批工具提交。

升级读回脚本由 focused 直接绑定 test_upgrade_release_readback。原 Make 编排和租约由 test_release_scope 及 test_make_entry_acquires_write_lease_and_binds_exact_database 覆盖。
就绪读回由 verify.local.env.readiness.unit 执行，Make 和任务登记由 verify.baseline.iteration.execution.policy、verify.agent.ledger.unit 和 audit.verification.lane_coverage.check 检查。
仅执行实际路径选择，不附加面向契约生成/消费和已安装环境的整组基线，不排除路径命中项。

TestRunnerNoDependencyMutationTest.test_both_actual_test_entries_preserve_dependencies 仅对齐 test.sh 显式隔离文件选项，test_safe.sh 保持原断言。verify.frontend.dev.incremental.unit 与 verify.frontend.dev.incremental.plan 核对 local_dev_demo_authority_preflight.py 选择原生命周期目标，没有新增门禁。

## 本地结果

原件保留在本树 .runtime/agent-runs/LOCAL-RELEASE-READBACK/。生命周期首轮三项夹具初始化异常，明确 mock 接口后通过。最终 lifecycle-03.log 102 项、readiness-02.log 15 项、mapping-01.log 391 项、registry.log 20 项通过。scoped-01.log 中基线策略 23 项、登记 18 项和 lane coverage 通过。该轮就绪失败已在父版本同树 9eedda15db2742471abb5d7c79867053db376a3f 复现，原件 readiness-parent-tree.log。只改该测试的固定隔离文件前缀，未改运行命令。
选测 selection-03.log 覆盖 13 个原始路径、7 个原有目标、0 未映射，无产品 ORM。升级样本 149/148、相同数量不同摘要、外部平台、无快照与无摘要均为离线夹具。跨库正例允许两库指纹不同。本次离线检查未访问运行库。待独立复核，远端 CI、主线、部署和用户验收均未执行。

受管生成器为选测文件新增一行刷新两份派生报告，未改变阈值或职责。

## 同步与专项实证

#1499 合入后经受管入口同步至 27a8033de21de0ede73174c2363e72e11c1b3cb7。保留双方登记和选测规则，按原生成器重算两份报告。原生命周期、就绪检查按登记输入与原始日志复用，选测脚本按组合差异复验。

另行授权的本地联验使用运行源码 3cadeead780e 与工具 eb79f5e91。五个实际工具文件和当前候选逐字一致。原升级后的标准策略含 149 个正式入口，原有效快照含 148 个，差集仅仓库设置。显式 local 范围仅执行一次标准发布，有效快照 #4 与当前草稿对齐，菜单双向差集均空，预览及库存未变，平台导入为零。工具覆盖已恢复。本地原件保存在同一运行目录 18081-restored，跨库路径仅有离线验证。候选未附运行制品，不据此声明新头已执行库操作或真实跨库验收。

## 最终路径归属

原发布预检在推送前指出四个工具脚本未归属。同责发布测试此前落入 backend_quality_tooling。五个精确路径沿用 local_platform_control 的高风险、控制面和本地及远端生命周期检查。原验证脚本仍触发就绪及通道覆盖，相邻的 local_dev_product_release_prepare_v2.py 仍未归属。路径归属与工作流契约由既有回归覆盖。

撤回本批在 frontend_dev_incremental.py 上重复的单行映射。选择器直接消费原归属配置。重算后的两份派生报告、选择器均与同步主线一致。前述映射和报告变更仅属前序验证过程。五个实测工具文件保持原始字节。

## R1 运行版本绑定

b04deb28a 的 Make 入口仅对照请求与工作树。现有 Odoo shell 默认在当前服务容器内执行，转发 PRODUCT_*，容器保留自身的 SC_SOURCE_REVISION。发布入口在冻结前通过现有 runtime_product_identity 读取并核对完整提交，沿用数据库、环境、租约和发布预检。

同一请求与工作树、旧容器身份的离线对照中，旧版可调用模拟冻结和提交。R1 对旧版、缺失及 unknown 均在冻结、提交、写文件前拒绝。一致时仍通过原发布器，回执带请求和运行版本。历史联验的运行前后与发布身份均为 3cadeead780eabe91c3a21eb4aa7e3939616e05b。R1 只调整五份实测工具中的 local_dev_product_release_prepare.py，历史原件仅用于身份和未改流程对照，不作为 R1 实库执行证据。
