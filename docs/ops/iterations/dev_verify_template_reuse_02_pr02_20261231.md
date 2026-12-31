# DEV-VERIFY-TEMPLATE-REUSE-02 PR-02 本机共享不可变模板资产库

状态：实施中。PR-01 已以 squash commit
`9c9d1befc5f5a5a4c81cef54d823e1edd0f22e2d` 合并，合并树与获批 PR HEAD
`150a6d227a346a6b24e6c27bfa93314ce5be40c6` 一致。

本批仅处理 P4 本地模板资产分发。产品语义、`template_key` 规则、数据库模板复用
裁决、独立 attempt 数据库和安装态验证门槛保持 PR-01 已合并行为。

## 目标边界

- 内容寻址、不可变、可校验的共享资产目录。
- 复用现有 custom-format dump、manifest 和安全校验，不建设第二套数据库格式。
- 发布完整校验后原子可见；同身份并发发布只有一个有效发布者。
- 恢复时重新核对完整身份和 dump 完整性，再在目标工作树实例创建模板数据库。
- 每次测试仍在其工作树实例从本地模板克隆独立 attempt 数据库。
- 清理必须与恢复共享锁，不能删除正在恢复或被克隆引用的资产，也不能清理其他工作树资源。

## 实现

本机共享库位于 Git common dir 下：

```text
<git-common-dir>/sce-product-template-assets-v1/
  assets/<identity 前两位>/<identity>/
    identity.json
    template.dump
  locks/
  runtime/
  staging/
  trash/
```

资产目录按完整安装与环境身份内容寻址。身份包含 portable 模板 key、schema、完整安装源、
Odoo 运行时指纹、PostgreSQL 镜像、Odoo base image、脱敏 profile 和 template module。
`template_key` 本身、数据库 comment 和复用裁决保持不变。

实现继续使用既有 custom-format `template.dump`、`identity.json` 和 dump SHA-256 校验。
Odoo 运行时指纹复用 CI 的 `odoo_runtime_fingerprint()`，并按内容寻址的镜像 ID 缓存在
共享库中，避免每个工作树重复导出同一镜像。

- 发布在共享 staging 中完成 dump、凭据检查、manifest 和摘要校验，文件降权后在
  同身份排他锁下原子改名到最终目录。
- 最终目录与文件设为只读；已存在且校验成功的资产不会被覆盖。
- 恢复在身份共享锁内先验证 manifest、dump 摘要和完整身份，再创建目标工作树模板库。
  恢复后再次核对 template module 与 requested module。
- 清理命令默认 dry-run；`--apply` 才删除，逐身份获取非阻塞排他锁。被恢复持有共享锁
  的资产会列入 `busy`，不会删除；目录只限共享库自身。
- 每个测试在本地模板恢复后仍执行工作树 PostgreSQL 内的独立 attempt 数据库克隆。

清理入口：

```text
python3 scripts/dev/product_test_template_archive.py cleanup --older-than-days 30
python3 scripts/dev/product_test_template_archive.py cleanup --older-than-days 30 --apply
```

离线精准测试已覆盖：内容寻址身份、非目标凭据变化不失效、运行时指纹缓存、原子失败
不可见、并发发布单一发布者、只读不可变目录、恢复锁阻止清理，以及不清除共享库外的
其他工作树资源。

## 三工作树真实验收

验收使用同一 commit
`65abbbe13eef860be6f4b742f89ca95648fc9846` 的三个独立 Git worktree。A 为当前
worktree，B/C 是临时 detached worktree；三者的 Git common dir、镜像和安装输入相同，
但 Compose project、PostgreSQL 卷、模板数据库、attempt 数据库和锁各自独立。

1. A 运行 `smart_core` 模板准备，完成安装并原子发布共享资产
   `976ca15d8dff285e0cac3114a7d8699a32f872e714ac5bea1819b8b2b2de3705`。
   该次使用的扩展生命周期目标因进入与共享库无关的长时间测试主体而中止，不记为通过；
   模板构建、共享发布和后续恢复证据保留。
2. B/C 并发运行登记的
   `verify.local.test.template.asset_store.orm`。两者均得到
   `reuse:verified_local_archive`，没有安装模块，并各自克隆独立 attempt 数据库：

| 工作树 | 资产身份 | template decision | attempt 数据库 | 准备/克隆秒 | 结果 |
| --- | --- | --- | --- | ---: | --- |
| B | `976ca15d8dff` | `reuse:verified_local_archive` | `sc_test_9e62791a0d94_f413e919b829` | 16.609 / 0.291 | 1 项通过 |
| C | `976ca15d8dff` | `reuse:verified_local_archive` | `sc_test_601b1ed43079_7b005117a11b` | 16.182 / 0.337 | 1 项通过 |
| A（旧身份） | `976ca15d8dff` | `reuse` | `sc_test_0b1290501e7a_df768ca9d92a` | 7.001 / — | 1 项通过 |

3. B 修改真实安装输入
   `addons/smart_core/views/ui_menu_config_policy_views.xml`。下一次运行得到
   `rebuild:template_identity_changed`，差异报告只归因到该文件，拒绝旧资产，并发布
   新资产
   `83e2bc78f011be8e8693dd2df573d46d92c37a176e38b57cb87c02650f73d54f`；
   新模板准备/克隆 30.178 / 0.419 秒，1 项通过。旧资产仍保留，未被新身份覆盖。
4. B 身份变化后，不修改的 A/C 继续使用旧模板并各自通过，证明两个身份资产可以共存
   且不会影响其他工作树。
5. 清理入口先 dry-run 列出两个 planned 资产；`--apply` 在排他锁内成功移除两个资产，
   返回 `busy=[]`、`removed=[两个身份]`。B/C 专属容器网络、三个卷临时工作树均已
   回收；主工作树和既有工作树资源未改动。

原始证据副本位于 `.runtime/pr02-acceptance/evidence/attempts/`，包括 B/C 恢复、
B 身份变化和 A 旧身份继续复用的 receipt、日志与身份文件。

## 独立终审 R1：根路径符号链接拒绝

`LocalTemplateAssetStore` 原先在保存 `root` 前调用 `resolve()`，导致后续
`is_symlink()` 只能看到已解析目标，无法识别调用者传入的符号链接根目录。

整改后：

- 保存未解析的绝对路径 `requested_root`；
- 在 `resolve()` 之前检查原始路径和绝对化后的最终根路径是否为符号链接；
- 每次创建或复检共享库布局时同时检查 `requested_root` 与已解析根目录；
- publish、restore、cleanup 和 cleanup CLI 共用构造入口，符号链接根目录在接触任何目标
  资源前 fail-closed；
- 悬空符号链接同样因 `is_symlink()` 为真而被拒绝；
- 测试确认拒绝后目标目录已有资源和内容原样保留。

本整改不修改资产身份公式、`template_key`、数据库复用判断、独立 attempt 数据库或
已经完成的三工作树共享恢复逻辑。运行时指纹缓存损坏恢复和异常中断遗留的
`staging`/`trash` 回收保留为后续观察，不在本批扩大范围。

## 独立终审 R2：父目录符号链接完整拒绝

R2 将检查从最终路径名扩展到请求根目录的每个词法路径组件：

- 相对路径先与当前工作目录拼接，但不调用 `resolve()`；
- 从文件系统根开始逐组件调用 `is_symlink()`；
- 任意父目录组件或最终组件为符号链接时，在路径解析和任何 publish、restore、
  cleanup 操作之前 fail-closed；
- `..` 在已检查前一个组件之后才回退，不能用父目录片段绕过已见的符号链接；
- 每次布局复检继续同时检查未解析请求路径和解析后的实际路径。

测试覆盖绝对路径、相对路径、普通根符号链接、悬空根符号链接及“父目录符号链接指向
已有资产目录”四种情况。父目录链接场景下 publish、restore、cleanup 与 cleanup CLI
均未调用目标操作，原资产 dump 仍可校验，目标目录中的哨兵文件保持不变。

本整改仍不修改资产身份公式、`template_key`、数据库复用判断、三工作树恢复或
独立 attempt 数据库。
