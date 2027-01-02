# 工作树准备与纯工具选测治理隔离

- 分支：`fix/worktree-selection-governance-20270102`
- 主线基线：`e9ada5259789b9f57918d96a1e5e6ffb66b61aa9`
- Formal Product Layer：P4
- Layer Target：linked 工作树准备与本地验证选测
- Module：`make`、`scripts/ops`、`scripts/verify`
- Reason：准备环境解析和纯控制面选测均属于交付治理基础设施。

## 独立提交

1. linked 工作树从 Git common dir 解析主工作树 `.env.dev`。
2. OWNED-LOGIC 的排除类别覆盖 changed-tests 规划恢复、Codex 控制面和发布安全控制面。

## 排除范围

不修改 Odoo 产品模型、数据、契约、权限或前端运行逻辑。

## 验证

- `verify.workspace.worktree.guard`：154 项通过，覆盖 from linked worktree 对主仓 `.env.dev` 的解析。
- `verify.frontend.dev.incremental.unit`：407 项通过，覆盖三个控制面类别不再触发 OWNED-LOGIC 产品基线。
- `make ci.local.iteration`：在治理分支修改选测器本身时会按设计重新选择产品基线；本轮在进入 ORM 前中止，仅保留为规划观察，不作为通过证据。
- 远端精确 HEAD 必需检查：待本地提交后绑定。
