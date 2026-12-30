# Local Development Environment v1

本地研发固定为四个完全独立的生命周期单元。该约定只服务研发与回归，不改变正式
租户架构，也不允许将任一本地数据库直接提升为生产数据库。

| 用途 | Compose project | Database | HTTP | 数据策略 |
| --- | --- | --- | --- | --- |
| 新功能持续迭代 | `sc-local-dev` | `sc_dev_demo` | `http://127.0.0.1:18081` | 常驻，demo 随当前功能升级 |
| 平台控制面 | `sc-local-platform` | `sc_platform_control` | `http://127.0.0.1:18092` | 独立角色和卷，仅安装 `smart_core`，无行业或业务数据 |
| 历史业务样本兼容 | `sc-local-sample` | `sc_dev_sample` | `http://127.0.0.1:18084` | 按需从日常环境恢复，不承诺新功能配置齐全 |
| 干净安装回归 | `sc-local-clean` | `sc_clean` | `http://127.0.0.1:18083` | 无 demo/fixture，可显式销毁重建 |

四套环境使用独立 PostgreSQL、Redis、Odoo filestore/session 卷和精确 dbfilter。
`sc_dev_sample` 的销毁操作受现有 guard 保护；`sc_clean` 的重建还要求确认短语。

## ORM 测试模板生命周期

`sc-local-test / sc_test` 是独立的一次性 ORM 测试域，不是第五套持久产品库。其资源分为：

- `sc_test`：每个测试目标从模板克隆的一次性数据库；
- `sc_test_template__<template_module>`：按模板模块保存的预安装模板；
- `.runtime/test-baseline/sc-test-template__<template_module>.json`：本地诊断标记，
  数据库注释仍是身份权威；
- `sc-local-test-db-1` / `sc-local-test-redis-1`：共享测试服务；
- 临时 `sc-local-test-attempt-*` / `sc-local-test-prepare-*` carrier：单次执行载体。

默认约束：

1. 模板模块必须包含实际请求的测试模块；manifest 依赖链不覆盖时，在 Docker 和数据库写入前
   失败。
2. `smart_construction_bundle` 覆盖 core/scene/bundle，但不覆盖反向依赖它的
   `smart_construction_acceptance_fixture`。
3. fixture 测试使用 `smart_construction_acceptance_fixture` 模板；两类模板同时保留，不再互相
   驱逐。
4. fresh-install 指纹排除只在升级阶段执行的 `/migrations/`；upgrade 指纹单独包含这些文件。
5. 每个测试目标仍克隆新的 `sc_test`，测试间数据隔离不变。
6. 增量聚合回执必须为每个 required target 保存一条完整结果；复用行携带来源回执、
   原始日志和日志哈希，索引也以完整 required target 集为键。
7. 同一 runtime tree 的混合执行/复用回执必须可以关闭 checkpoint；再次执行不得因
   聚合回执只保存已执行子集而重复运行。

`sc_dev_demo` 是新功能开发的唯一常驻本地产品库。代码改变功能事实时，配套 demo 必须同步
升级并由该库验证，不能依赖历史业务记录碰巧满足新前置条件。
`sc_dev_demo` 的 demo 用户口令默认使用固定的开发口令（当前值 `scdevpass`，由
`scripts/dev/local_dev_demo_credentials_prepare.sh` 声明），并写入固定 0600 `.env.dev`；
按所有者决定（2026-10-03），本地日常验证使用固定简单口令以避免反复读取一次性密钥。需要
每次安装独立随机口令时，显式设置 `SC_DEV_DEMO_PASSWORD_MODE=random` 恢复原有生成路径。
该固定口令只对 `sc-local-dev` / `sc_dev_demo` 生效：它不改动验收 fixture、`sc-local-sample`、
`sc-local-clean`、合同生命周期/快照环境或任何正式租户，也不改变通用登录默认值。禁止复用
JWT、bootstrap 或数据库密码代替该凭据。
模块增量升级后使用 `local.dev.sync_demo` 幂等同步当前 demo；只有需要从空库重建时才使用带
精确确认的 `local.dev.rebuild_demo`。

`local.dev.sync_demo` 必须在既有领域不可变规则下幂等执行，并在 `local.dev.verify_demo`
未通过时失败关闭。生命周期脚本只能准备身份、凭据、服务和调用既有 demo profile；若失败
源于缺少税种、审批方案或其他产品样本，应登记到对应 P1 demo/fixture 责任层，禁止在 P4
Make、Compose 或恢复脚本中伪造业务数据绕过。

`sc_dev_sample` 是按需兼容检查用的技术样本库，不是 demo fixture 库，也不是发布验收权威。
它可以由日常开发服务器的 paired backup 恢复，保留可供浏览和联调的业务关系；但不保证
自动包含新功能所需的最新字段、配置、审批方案或测试夹具。涉及 schema、视图、安全规则或
业务配置变化时，仍必须先执行目标模块的受控升级，再按专项合同准备测试数据。

## 日常入口

```bash
make local.env.status
make local.dev.up
make local.dev.ps
make local.dev.logs
make local.dev.upgrade MODULE=smart_construction_core
make local.dev.frontend
make local.dev.frontend.watch
make verify.local.dev.frontend.quick.gate
make verify.local.dev.payment_request.native_parity.readonly
make verify.local.dev.payment_request.full_chain SOURCE_SHA=$(git rev-parse HEAD) CANDIDATE_FINGERPRINT=<full-fingerprint-sha256>
make verify.local.dev.payment_request.settlement_component.journey
make verify.local.dev.payment_request.attachment_m2m.journey
make verify.local.dev.tender_award.unit
make verify.local.dev.tender_award.journey PRODUCT_CANDIDATE_SHA=<approved-product-sha> P4_TENDER_AWARD_BATCH=<owned-batch>
make local.dev.test MODULE=smart_construction_core TEST_TAGS='/smart_construction_core:TestP1PaymentRequestCapability'
make local.dev.reset_payment_request_fixture
make local.dev.sync_demo
make local.dev.verify_demo
make local.dev.contract_snapshot
CONFIRM_LOCAL_DEV_PRODUCT_RELEASE=I_ACKNOWLEDGE_LOCAL_DEV_PRODUCT_RELEASE \
  PRODUCT_RELEASE_SOURCE_REVISION=<full-sha> make local.dev.product_release.prepare
CONFIRM_LOCAL_DEV_DEMO_REBUILD=REBUILD_CURRENT_FEATURE_DEMO make local.dev.rebuild_demo
make local.dev.down
make local.dev.snapshot
make local.platform LOCAL_PLATFORM_ACTION=prepare
make local.platform.frontend
make local.platform LOCAL_PLATFORM_ACTION=install
make local.platform LOCAL_PLATFORM_ACTION=health
make local.platform LOCAL_PLATFORM_ACTION=down
CONFIRM_LOCAL_PLATFORM_REBUILD=REBUILD_LOCAL_PLATFORM_CONTROL make local.platform LOCAL_PLATFORM_ACTION=rebuild
make local.sample.prepare
make local.sample.up
make local.sample.logs
make local.sample.snapshot
make local.sample.health
make local.sample.down
CONFIRM_LOCAL_DEV_SAMPLE_DISCARD=DISCARD_LOCAL_TECHNICAL_SAMPLE make local.sample.discard
make local.clean.prepare
make local.clean.up
make local.clean.logs
make local.clean.frontend
make local.clean.install LOCAL_CLEAN_MODULES=sc_norm_engine
make local.clean.health
make local.clean.down
```

`sc-local-platform` 的安装、启动、升级和重建会幂等校验并同步 `.env.local.platform`
中声明的平台管理员口令；已匹配时不重写密码。平台前端使用独立
`frontend/apps/web/dist-platform`，通过 `make local.platform.frontend` 构建，不与
`sc-local-dev` 或 `sc-local-clean` 共用前端产物。

`verify.local.dev.payment_request.full_chain` 只使用 `sc_dev_demo` 中登记的专用付款申请
fixture，按真实角色完成提交、管理层审批、付款登记审批、支付和台账核对。整条旅程期间不重置；
成功后保留已付款申请、付款登记和台账作为不可变验收历史，下次运行时由已登记的
`payment_request_floorplan_demo` seed 创建新一期受管 fixture；只清理付款前中断的可删除数据，
不重载无关演示数据，也不绕过财务追溯规则。

`verify.local.dev.tender_award.journey` 仅在 `sc_dev_demo` 中创建带显式批次 XMLID 的
投标、单条清单和单条开标记录，复用既有项目、业主与项目经理账号。浏览器从正式投标入口
确认中标事实，随后由 Odoo 权威回读核对报价、清单合计、中标快照、确认人、确认时间及未创建
合同；成功后只删除该批次拥有的三条记录。旅程失败时保留批次供诊断，并要求操作者通过同一
受管 fixture 入口显式清理，禁止手工拼接数据库或 API 命令。

当持久样本库损坏或明确需要从日常开发服务器刷新时，先用日常环境的 governed paired
backup 取得 `database.dump + filestore.tar.gz + manifest.json + SHA256SUMS`，下载到
`/home/lidefend/workspace/.secure/local-dev-refresh/sc_demo-<timestamp>-<id>/`，然后仅在固定目标卷
不存在时执行：

```bash
CONFIRM_LOCAL_DEV_SAMPLE_RESTORE=RESTORE_VERIFIED_DAILY_SAMPLE \
  make local.sample.restore \
  LOCAL_DEV_SAMPLE_BACKUP_DIR=/home/lidefend/workspace/.secure/local-dev-refresh/sc_demo-<timestamp>-<id>
```

该入口验证来源哈希和 manifest，恢复为 `sc_dev_sample`，重命名 filestore，生成独立本地
database UUID，并在首次启动 Odoo 前禁用本地 cron 与外发邮件服务器。若固定目标卷已存在，
入口失败关闭；必须先创建 `local.sample.snapshot` 并另行归档，禁止就地覆盖。确认归档后，
技术样本只能通过下列固定入口销毁，再重新执行 restore；禁止手工删除容器或卷：

```bash
CONFIRM_LOCAL_DEV_SAMPLE_DISCARD=DISCARD_LOCAL_TECHNICAL_SAMPLE make local.sample.discard
```

只有需要验证全新安装或升级幂等性时才重建干净环境：

```bash
CONFIRM_LOCAL_CLEAN_REBUILD=REBUILD_ISOLATED_REHEARSAL \
  make local.clean.rebuild LOCAL_CLEAN_MODULES=sc_norm_engine
```

`.env.dev`、`.env.local.sample` 与 `.env.local.clean` 都由主工作树作为唯一凭据权威保存。
所有链接工作树必须调用上述 `local.dev.*` / `local.sample.*` / `local.clean.*` 入口，不得在各工作树生成同名凭据文件，也不得手工组合
Compose project、数据库、卷或端口。若 clean 凭据文件缺失但固定卷仍存在，普通 prepare/up
必须失败关闭；只有受控 rebuild 可以生成新凭据并立即重建该隔离演练环境。

链接工作树执行完整 Frontend Quick 时必须使用
`make verify.local.dev.frontend.quick.gate`。该入口仅通过 Git common-dir 解析主工作树的固定
`.env.dev` 权威，拒绝调用者覆盖、软链接、非 `0600` 权限、错误 owner 或错误 `local.dev`
身份；它不会在链接工作树复制、生成或链接凭据文件。普通
`make verify.frontend.quick.gate` 的默认语义保持不变。

链接工作树执行仓库级 `make ci.local.quick` 时，入口同样通过上述权威解析器，在隔离环境中
调用内部 `ci.local.quick.run`；禁止直接调用内部目标。主工作树的 `ci.local.quick` 行为保持
不变。clean exact-head 成功后生成的工作树本地收据可由 `make pr.merge` 复用；HEAD、tree、
clean 状态或收据任一不匹配时仍回退执行完整门禁。

所有本地入口会先清除父进程继承的 project、database、dbfilter、volume 与 port 身份，再从
对应的权威 env 文件重新装载。不得通过 shell export 覆盖身份，也不得直接调用嵌套 Make、
Compose 或底层脚本。`down`/`logs` 不隐式创建凭据或资源；`up`/`health`/`test`/`upgrade` 会先
验证其固定生命周期单元已经准备完成。

`local.dev.snapshot` 同时保存 PostgreSQL custom dump 与对应 filestore，并生成 SHA-256
清单。产物位于 `artifacts/local-dev/snapshots/`，不进入 Git。

`local.dev.contract_snapshot` 使用同一固定 `sc-local-dev / sc_dev_demo / ^sc_dev_demo$`
身份调用既有 `contract.export_all`，用于功能迭代后的契约快照刷新。禁止通过通用
`codex.snapshot` 手工覆盖 Compose project、数据库或凭据来替代该入口。

模块升级后，`local.dev.verify_authority` 在原只读会话中输出 `LOCAL_DEV_PRODUCT_RELEASE_READBACK`。
它并列显示当前工作树 HEAD、本库草稿、有效快照、策略摘要、指纹和 `diff_from_active`。同数量也可能待发布。
`CURRENT` 仅表示草稿与本库有效快照声明一致。无快照、缺少摘要和待发布分别标记。独立平台未核验单列，不影响本库对账。
升级不会发布快照，也不代替发布预检或普通岗位验收。

`local.dev.product_release.prepare` 保留显式确认、完整 HEAD 和写租约。仅在获准发布时执行。
冻结前，工作树 HEAD、`PRODUCT_RELEASE_SOURCE_REVISION` 和当前 Odoo 容器自身的
`SC_SOURCE_REVISION` 必须指向同一完整提交。运行版本缺失或不符时停止发布，
先核对实际运行工作树与容器身份。成功回执的 `identity` 同时提供请求和运行版本。
两种范围都通过现有发布器在 `sc_dev_demo` 冻结并激活 `construction.standard`，
从已核验的快照导出带来源、摘要及实际场景和页面数量的发布包。

- 指定 `PRODUCT_RELEASE_SCOPE=local` 仅发布本库，不调用平台导入。
- 默认 `PRODUCT_RELEASE_SCOPE=with-platform` 继续调用 `sc_platform_control` 导入。
  独立平台核对源策略摘要、场景结构和来源草稿，在提交前回读唯一有效快照及门禁。
  若该步失败，需分别核对两个库的回执，本库提交已完成。

`local.dev.frontend.watch` 是受管的 Vite HMR 入口。它固定复用 `.env.dev` 的
`sc_dev_demo` 与 `ODOO_PORT` 身份，在 `127.0.0.1:5174` 上启动开发服务器，并统一
注入 HMR host/client port、严格端口和缓存目录；`local.dev.frontend` 仍然只负责
静态构建，不替代热更新迭代。

## 本地写租约（sc_dev_demo）

多个 worktree 或执行器共享 `sc-local-dev / sc_dev_demo` 时，所有数据库写入必须经过同一个
本地写租约，禁止并发升级、同步或重建。

- 租约文件：`/tmp/sc-local-dev-sc_dev_demo.write.lock`
- 持有者信息：同目录 `.owner.json`（operation / pid / worktree / branch / head / started_at）
- 查看状态：`make local.dev.write_lease.status`
- 默认等待：1800 秒，可用 `SC_LOCAL_DEV_WRITE_LOCK_TIMEOUT` 调整
- 测试专用 lock override：仅 `SC_LOCAL_DEV_WRITE_LOCK_TEST=1` 时允许

以下目标已自动串行化，不需要手工加锁：

```bash
make local.dev.upgrade MODULE=smart_construction_core
make local.dev.sync_demo
make local.dev.rebuild_demo
```

对应的内部 `.run` 目标必须携带租约 token；直接调用会以
`LOCAL_DEV_WRITE_LEASE_REQUIRED` 失败关闭。租约繁忙时输出
`LOCAL_DEV_WRITE_LEASE_BUSY` 和当前持有者 JSON，第二个执行器应等待或停止，不能绕过。

尚未自动串行化的写目标（fixture reset、demo load/seed、付款 full-chain、投标旅程等）
在迁移前必须使用通用包装：

```bash
ROOT_DIR="$PWD" bash scripts/dev/local_dev_write_lease.sh "payment_fixture" -- \
  make local.dev.reset_payment_request_fixture
```

租约验证入口：

```bash
make verify.local.dev.write_lease.unit
```

## local.dev 入口命名空间一致性

local.dev 的公开入口使用 `/t/demo`，但 `sc_platform_namespace_seed.xml` 是全局种子，
默认把 `ns_000000000002` 绑定到 `sc_demo`。local.dev 实际服务 `sc_dev_demo` 时会出现：

```text
421 NS_NAMESPACE_TARGET_MISMATCH
namespace ns_000000000002 binds sc_demo but this instance serves sc_dev_demo
```

这是 P4 本地入口身份问题，不是产品契约或 demo 数据问题。使用以下入口修正和验证：

```bash
make local.dev.entry_identity.ensure
make local.dev.entry_identity.verify
```

- `ensure` 只在 `sc-local-dev / sc_dev_demo` 上运行，自动串行化并更新本地 `demo` 别名绑定；
- `verify` 同时核对 namespace 的 `database_name` 和 `/t/demo/api/runtime-version` 的实际 served DB；
- 不一致时以 `LOCAL_DEV_ENTRY_*_MISMATCH` 失败关闭；
- 不修改日常 `sc_demo` 的公开入口，不修改全局 namespace 种子。

浏览器/HTTP 验收前必须先跑 `local.dev.entry_identity.verify`。

## 研发节奏

1. 在 `sc_dev_demo` 上增量升级目标模块、同步 demo 并做浏览器迭代。
2. 需要验证历史业务关系兼容时，才恢复并启动 `sc_dev_sample`；它不替代 demo 合格证据。
3. 涉及安装、schema、迁移或导入幂等性时，在 `sc_clean` 做干净回归。
4. 本地验收通过后才进入日常开发服务器，后者只承担正式部署前的最终验证。
5. 镜像仅在候选发布阶段构建；本地通过源码挂载与增量前端构建迭代。

## 证据通道硬隔离

日常产品迭代只允许使用本页登记的 `local.dev.*` 入口和
`verify.local.dev.*` targeted tests。它们绑定 `sc-local-dev / sc_dev_demo /
18081`，产物只能作为开发迭代证据，不能称为 release snapshot、发布候选
或最终验收证据，也不能据此执行 `make pr.push`。

只有产品结果已经确定并明确进入最终验收，才能关闭日常写入、冻结 HEAD，
并单独执行：

```bash
CONFIRM_FRONTEND_RELEASE_AUDIT=RUN_FROZEN_FRONTEND_RELEASE_AUDIT \
  make verify.frontend.release.local
```

该入口绑定独立的 `sc_frontend_acceptance` 身份域。若正式审计发现需要修改
产品，必须停止审计、返回 `local.dev.*` 完成新一轮开发；禁止一边修改一边
续写正式发布证据。
