# 质量验收与安全交底现场办理合成

质量验收采用获验候选 `06e62017d318f749f8d06e6f4f87604db07899d4`。[#1467](https://github.com/lidefend/sce-backend-odoo/issues/1467) 和 [#1468](https://github.com/lidefend/sce-backend-odoo/issues/1468) 分别处理验收依据串关联和已确认结论直接改判。已有独立定向安装态回执 `fe64708c69561c652f7b74459d27b6ed1ad267d1ab63f077099e52f1f1175574`。

[#1470](https://github.com/lidefend/sce-backend-odoo/issues/1470) 的安全交底产品补丁来自 `59671d064c46baa57b614d3cfa39a40c1753a9ed`。原生交底表单按项目查询方案，保存和提交核对方案归属，提交仍要求方案已获批准。

两个安全测试入口共用同一断言。组合安装态仅执行现有唯一产品事实 ORM 的 `native_operations`，质量及安全使用同一普通安全质量管理员和两个获准访问的项目。安全用例通过真实关系候选 API 核对草稿及已有记录，通过正常改挂和提交草稿来源方案制造来源失效。交底因此无法提交，仍可取消、重置、清除旧来源及选择本项目批准方案后提交。执行日志记录 `SAFETY_DISCLOSURE_PROJECT_SCOPE`。

本批留在独立候选，统一发布及练习租户验收由后续调度。
