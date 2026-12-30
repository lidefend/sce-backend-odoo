# #1489 本地数据空间缓存通知

- P4 本地运维脚本负责在独立 Odoo shell 提交后广播缓存失效。已有浏览器夹具 `scripts/test/frontend_productization_fixture.sh` 使用 `commit`、`clear_cache`、`signal_changes`。
- sc_clean 实机同一项目经理入列并重登后仍收到记录规则 403。只广播默认缓存失效后，同草稿创建及台账重开均返回 200。没有变更产品授权事实。
- 本轮源码限定三个本地入口。沿用既有事务、目标库和确认条件。日常环境及实际业务数据均不参与本轮源码验证。
- 定向校验 `make verify.data_space.provisioning.guard` 保护现有入列及公司治理，`bash -n` 核对本地财务夹具，Python 编译检查核对两个本地脚本。原浏览器证据验证原生机制，不重新启动任何实例。
- 本地 provisioning 守卫与既有测试 50/50 通过。三个脚本的语法和变更检查通过。原实机记录 `ux-local-1230-pm-marked-sample-cache/receipt.json`：创建 trace `d222f16f-7570-427a-9022-32b0b5a678d5`，重开 trace `9d6755a6-fad6-4d99-b562-a5a9339a7d79`。本批源码仅提交本地。
- 当前主线基线 `93e011b9a` 上复核现有两个正向夹具原生顺序。三个本地入口的定向测试执行真正的事务边界，主线旧样本 3 处缺通知，新样本通过。现有受管 guard 52 项通过，生命周期参考23项通过。真实跨工作进程的回读待执行。
