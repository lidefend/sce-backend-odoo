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
