# 本地测试模板复用后升级变更模块

## 现象与根因

当前本地测试模板身份包含被测模块的全部安装源。只要修改
`smart_construction_core` 的模型、视图或 Python 运行码，模板就被判为
`rebuild:template_identity_changed`，即使模板内的依赖模块和环境完全相同也会重新全量安装。

## 本批规则

- 精确安装身份不变时继续直接复用。
- 依赖闭包、运行镜像、profile 和非模块安装输入不变，只有依赖闭包内已安装模块的运行源码
  变化时，允许复用现有模板，在隔离尝试库中通过 Odoo 原生模块升级应用变更。
- 模块清单、`__manifest__.py`、`hooks.py`、测试目录或其它安装控制输入变化时继续全新安装。
- 升级成功后才替换当前工作树模板槽；失败不得驱逐原模板。
- `verify.product.fact_closure.orm` 明确禁止升级捷径，继续执行全新安装事实闭环。

## 范围与排除

- 只修改本地测试模板生命周期、受管入口及对应测试。
- 不修改产品模型、契约、权限或前端。
- 不共享可变尝试数据库，不写入持久开发库或验收库。

## 实现

- 旧模板身份生成紧凑的兼容描述：运行镜像、PostgreSQL 镜像、profile、模块依赖闭包、
  安装控制项、非模块安装输入和各已安装模块运行源码摘要。
- 只有依赖闭包内已安装模块的运行源码可以变化；`__manifest__.py`、`hooks.py`、
  测试包、依赖集合、运行镜像、profile 和非模块安装输入变化均拒绝升级。
- 当前工作树已有旧模板时，先从旧模板克隆隔离库并执行 Odoo `-u`，成功后回读升级模块
  仍为已安装，再替换当前工作树模板槽；失败保留旧模板。
- 共享资产 `compatibility.json` 由资产 manifest 摘要绑定。新工作树可扫描共享资产库，
  选择兼容数据库快照恢复到自己的工作树实例，再在独立尝试库执行同一升级路径。
- 升级完成后发布的新资产包含当前兼容描述，后续工作树可直接复用升级后的数据库基线。
- `LOCAL_TEST_TEMPLATE_UPGRADE=1` 为普通本地测试默认值；
  `verify.product.fact_closure.orm` 强制写入 `0`，保持全新安装语义。

## 单元与契约验证

- `verify.local.development_lifecycle.unit`：120 项通过。
- `verify.changed.odoo.tests.unit`：102 项通过，覆盖共享资产兼容摘要绑定与损坏拒绝。
- `verify.ci.workflow.contract`：772 项测试汇总通过，其中新增测试确认唯一产品事实闭包
  始终关闭模板升级。

## 真实跨工作树回放

- 工作树 A 在同一提交 `3a5d1654b5c4b5f11b9c3d9a0f89ed6f79245f7a` 建立
  `smart_construction_core` 数据库基线，模板 key
  `adbec1cf185e95...`，共享资产
  `b3ed9a99958c7b7aa1d4e2c593c349763f6564f837a92a9fd14a5210c32d20c2`。
  本次因工具安装控制输入变化执行完整安装，耗时 250.954 秒，1 项 ORM 测试通过。
- 工作树 B 从同一提交启动，原本没有模板数据库。只在
  `addons/smart_construction_core/models/core/project_core.py` 加入一条无行为影响的
  临时注释后运行同一登记测试。
- B 的决策为 `reuse:upgrade`，共享资产来源为 A 的
  `b3ed9a99958c...`，实际只升级 `smart_construction_core`；没有升级
  `smart_core`，没有执行完整安装。恢复耗时 23.391 秒，升级耗时 45.013 秒，
  模板准备与克隆合计 76.221 秒；ORM 测试 1/1 通过并生成新共享资产
  `9ab96fa3d55eac...`。
- 回放结束后临时注释已逐字节还原，验证工作树干净。
- 原始证据：
  - `.runtime/local-test-template-upgrade/cross-worktree-proof/receipt.json`
  - `.runtime/local-test-template-upgrade/cross-worktree-proof/prepare.log`
  - `.runtime/local-test-template-upgrade/cross-worktree-proof/odoo.log`
  - `.runtime/local-test-template-upgrade/cross-worktree-proof/command.log`

## 2027-01-02 分层规则修订

后续所有者裁定明确：日常迭代的产品事实闭包同样复用稳定数据库基线并升级变更模块；远端
clean/fresh 检查独立承担全新安装与正式资格证据。上文“迭代产品事实闭包强制关闭模板升级”
的历史实现已由 `ITERATION-TEMPLATE-UPGRADE-RULE-20270102` 修订；重新运行真实历史候选时，
`LOCAL_TEST_TEMPLATE_UPGRADE=0` 仅用于正式模式或显式全新安装审计。
