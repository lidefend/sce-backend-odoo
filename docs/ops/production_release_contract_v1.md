# 生产发布契约 v1

本文定义镜像构建和数据库生命周期控制，不构成部署授权。

## 不可变镜像输入

生产 Dockerfile 保留可读版本 tag，并以不可变 `sha256` digest 固定基础镜像。生产 Compose 同样按 digest 固定 PostgreSQL 与 Redis。构建必须使用 `EXPECTED_RELEASE_SHA` 指定的提交，最终 OCI revision label 必须与之相等。

正式应用镜像仓库固定为 `ghcr.io/lidefend/sce-product`。本地 Docker image ID、
archive config digest 与 registry manifest digest 是三个独立身份，不得互相替代。
候选必须先推送 version tag 和 source tag，并确认二者解析为同一个 registry
manifest digest；扫描、release manifest 和生产 Compose 只绑定该 registry digest。
生产节点必须按 `ghcr.io/lidefend/sce-product@sha256:<digest>` 拉取，禁止把
`docker save/load` 后的本地 image ID 冒充 registry digest。

更新基础镜像时，必须读取官方 registry manifest，选择目标平台（当前为 `linux/amd64`）的 digest，直接向 registry 验证 `repository:tag@sha256:digest`，再更新引用并执行 `make verify.production.release_contract` 和隔离镜像验收。不得仅依赖浮动 tag 或本地缓存推断 digest。Odoo 或 PostgreSQL 大版本变更必须另立兼容性任务。

## 数据库身份与存储

正式名称固定为：

- `sc_migration_rehearsal`：迁移演练库，绝非生产库。
- `sc_platform_control`：独立平台控制库，只保存平台控制事实。
- `sc_production`：首个正式租户的兼容数据库名，不得成为后续租户的共享库名。
- `sc_tenant_<tenant_code>_prod`：新增正式企业租户数据库的标准名称。
- `sc_prod`：只读封存的旧练手库，永远不能作为初始化或升级目标。

每个目标库使用独立的 PostgreSQL、Redis、filestore、session、tmp 和 log 卷，名称为 `sce-<database>-<purpose>`。演练库与正式库不得共享 filestore。没有匹配 filestore 快照的数据库备份不是完整恢复点。

生产目标必须显式声明：

```text
SC_DEPLOYMENT_ROLE=tenant|platform_control
SC_PLATFORM_CONTROL_DB=sc_platform_control
TENANT_EFFECTIVE_RELEASE_DB=<tenant business database>
PLATFORM_RELEASE_DB=<compatibility alias; must equal TENANT_EFFECTIVE_RELEASE_DB>
SC_TENANT_ID=ten_<stable tenant identifier>   # required for sc_tenant_* targets
```

`PLATFORM_RELEASE_DB` 继续表示租户本地生效版次快照载体，不再表示平台控制库。租户业务库必须与平台控制库分离；租户启动时不得通过 ORM 跨库访问平台控制库中的业务记录。`sc_production` 可继续承载首个正式租户，但不得据此创建第二个共享业务库。

## 运行与管理入口分离

普通容器启动在确认显式目标库存在且已安装 `base` 前只执行只读检查。数据库缺失、不可达或未初始化时立即停止。普通启动永不创建数据库、安装/升级模块、恢复数据或加载 demo/fixture。

数据库生命周期命令严格独立：

```sh
# Safe templates only; secrets remain outside the repository.
TARGET_DB=sc_migration_rehearsal SC_ENVIRONMENT=migration_rehearsal \
SC_DEPLOYMENT_ROLE=migration_rehearsal \
TENANT_EFFECTIVE_RELEASE_DB=sc_migration_rehearsal \
EXPECTED_RELEASE_SHA=<40-char-commit> make release.production.db.preflight

TARGET_DB=sc_migration_rehearsal SC_ENVIRONMENT=migration_rehearsal \
SC_DEPLOYMENT_ROLE=migration_rehearsal \
TENANT_EFFECTIVE_RELEASE_DB=sc_migration_rehearsal \
EXPECTED_RELEASE_SHA=<40-char-commit> make release.production.db.init

TARGET_DB=sc_migration_rehearsal SC_ENVIRONMENT=migration_rehearsal \
SC_DEPLOYMENT_ROLE=migration_rehearsal \
TENANT_EFFECTIVE_RELEASE_DB=sc_migration_rehearsal \
EXPECTED_RELEASE_SHA=<40-char-commit> TARGET_MODULE=smart_construction_core \
make release.production.module.upgrade
```

`init` 只对当前调用成功创建的数据库拥有失败补偿权。如果随后的 Odoo `base` 初始化失败，命令会重新执行完整门禁、终止该库的残留连接并删除本次创建的数据库，然后返回原初始化失败状态，使同一安全命令可以重试。调用开始前已经存在的数据库永远拒绝初始化且绝不删除；创建前失败不会触发清理。清理自身失败时命令以独立错误码停止并明确报告可能存在孤儿库，不得宣称可以安全重试。仓库不提供通用 drop 入口。

还必须显式提供精确卷变量和候选镜像。任何正式租户库或平台控制库的初始化、安装、升级及配置写入，另需一次性确认 `SC_PRODUCTION_CHANGE_APPROVED=I_ACKNOWLEDGE_SC_PRODUCTION_CHANGE`，且镜像 revision 必须等于 `EXPECTED_RELEASE_SHA`。该确认值不得写入 Compose 或版本库。

生产配置设置 `list_db = False`、精确 `dbfilter` 和 `SC_ALLOW_DEMO_DATA=0`。即使调用方尝试启用 demo，所有正式生产目标也拒绝 demo/fixture 模块。初始化始终使用 `--without-demo=all`。

## 发布与回滚边界

正式初始化或模块升级前，必须冻结写入并建立已校验的数据库/filestore 成对备份，验证 manifest 与 checksum，并完成另行授权的恢复演练。模块升级写入 schema 或元数据后，仅切回旧镜像不是完整回滚；必须按已批准方案恢复成对数据库和 filestore 恢复点。

本契约不授权部署、服务器变更、建库、数据迁移、附件封存或 Nginx/TLS 变更。
