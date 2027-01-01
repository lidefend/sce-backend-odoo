# 项目创建原生记录规则缓存与拒绝恢复（#1489）

## 身份与边界

- Branch: `feature/custom-frontend-system-convergence-20261231`
- Product work baseline: `b824258806b16f74535ec0574bcb4ffef22b7fe4`
- Main sync baseline: `4a0b47accc72197921bb2abb37b7d3cb492c27d9`
- Formal Product Layer: P0 platform kernel product
- Layer Target: Odoo `ir.rule` data-space cache identity and shared form save denial recovery
- Module: `addons/smart_core`, `frontend/apps/web`
- P1 verification scope: 真实 `project.project` 规则只作消费方回归，不修改规则域、ACL 或角色范围
- 排除：ACL/record rule 放宽、数据库结构或持久数据、运行环境、发布与部署
- P4 verification support: 两个方法级一次性 ORM selector，并串行接入现有
  `verify.platform.multi_company.orm`；不改产品路径选择规则或冻结覆盖基线
- Commit prerequisite: 2027-01-01 逐项复核 35 条到期的按需/诊断 target
  disposition，均为仍需人工确认或活环境的登记；仅将复核日期从 `2026-12-31`
  续到 `2027-03-31`，不改变 disposition、owner、理由或验证范围

## 首个有效根因

Odoo 17 的 `ir.rule._compute_domain()` 使用 `tools.ormcache`，缓存键包含
`tuple(self._compute_domain_context_values())`。当前项目级扩展只把
`user._sc_authorized_company_ids()` 放入缓存身份，但项目、合同等原生规则域实际
读取的是 `user._sc_data_company_ids()`。

因此数据域登记或非客户身份成员关系已经生效时，长进程仍可按旧缓存身份复用
“允许公司为空”的 `project.project` create 域；只有 registry cache 广播后才会
重新求值。#1489 的三组对照已经证明同一请求在广播后无需修改规则即可成功。

## 修复边界

1. 把当前 `_sc_data_company_ids()` 结果纳入原生规则缓存的上下文身份，不改任何
   规则域、ACL、公司范围或成员资格。
2. P0 回归用真实原生规则与直接关系写入证明不依赖 cache signal；P1 回归用真实
   `project.project` 规则与普通项目负责人权限组证明公司域随身份事实切换。
3. 共享表单保存/创建的 403 不再跳转整页无权访问；保留脏字段和创建草稿，显示
   非静默、可恢复的权限错误。

## 验证

- `verify.local.dev.data_space_uncached_membership.orm`：`not_run +
  environment_defect`。持久开发库 `sc_dev_demo` 缺少当前源码声明的
  `res_users.sc_tenant_owner_company_authority`，5 个测试均在公司夹具创建前
  因 `UndefinedColumn` 失败；未授权升级持久库，也未把该失败记作产品断言失败。
- `verify.changed_tests.orm`：一次性模板库成功建立，但整类执行带出 3 个既有
  contract ACL 基线错误与 1 个既有 source-bounded 域声明错误；本次新增缓存
  方法未出现失败。因不能借修无关基线收口，改用两个登记的方法级 selector。
- `verify.data_space.rule_domain_cache.orm`：PASS，1 test；一次性库中先预热
  原生规则域缓存，再直接写入成员事实，未广播 cache signal 即读到新公司域。
- `verify.project.rule_domain_cache.orm`：PASS，1 test；以普通项目负责人组
  预热失败的 `project.project` create，直接授予非客户身份后，同一创建方法
  无需 cache 广播即成功。
- `verify.frontend.contract_form_save_failure_recovery.unit`：PASS，45 个
  已报告场景；保存和创建 403 均不跳转，草稿/创建自动保存保留并显示可恢复错误。
- `verify.frontend.lint.src`、`verify.frontend.lint.scripts`、
  `verify.frontend.typecheck.strict`：全部 PASS。
- `audit.verification.lane_coverage.check`：PASS，两个方法级 selector 已接入
  现有 `verify.platform.multi_company.orm`，未扩大冻结治理面。
- 跨年后 pre-commit 暴露 35 条旧处置登记到期；逐项确认仍属于按需/诊断入口后
  仅续期至 `2027-03-31`。覆盖守卫重新通过，不改冻结基线或豁免。
- `make ci.local.iteration`：最终代码 PASS；产品事实闭环 1/1，覆盖登记、
  受影响共享前端回归与治理门禁全部通过。

## 下一项精确动作

六项登记检查与最终 `ci.local.iteration` 均已通过，产品修复和治理 selector
已形成独立本地提交。下一步仅在获准交付后推送精确 HEAD 并运行必需 PR CI；
合并后还需用受管环境复验 #1489 的真实项目创建成功链。当前未推送、未合并、
未部署，也未宣称用户验收完成。
