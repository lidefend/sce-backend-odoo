# 主线前端渲染守卫

- P0 负责 Web 共享导航、表单动作和企业初始化状态的呈现，沿用现有契约、事件和设计系统。
- P4 负责离线渲染清单、绑定反例及生成证据，核验组件已有职责。基线为 `bcce19cb0d92c881ddccd3de48b5b5fb99ea95f1`。
- 本地范围包括受影响静态、组件、浏览器与构建验证。ORM、远端集成及发布资格验证按本地修复范围排除。

## 验证结果

- 在干净主线重现 8 项失败。独立分支修复共享加载、错误与操作绑定的验证，登记企业侧栏目录及分析透视控件的归属。原生动作和项目侧栏的布局改用自有呈现标记，帮助控件复用锁定组件库的公开尺寸变量。
- 跑通 `make verify.frontend.rendering_detail_state.unit` 的 79 项测试，196 个渲染表面归属缺口为 0，正式样式中的内部组件库选择器和视觉字面值缺口为 0。表单组件守卫通过 73 项 SSR 断言。基线和修复日志分别在 `.runtime/rendering-main-baseline.log` 和 `.runtime/rendering-main-focused.log`。
- 本地 Chromium 验证侧栏长标题可换行、分组可折叠及展开、叶子菜单可选中。实际企业初始化组件验证错误提示、重试和无权限提示。浏览器及组件日志分别在 `.runtime/rendering-main-browser-final.log` 和 `.runtime/rendering-main-enterprise.log`。
- `make ci.local.iteration` 的 17 个入口全部通过，另有前端构建和生成证据校验通过。见 `.runtime/rendering-main-iteration-r2.log`、`.runtime/rendering-main-build.log` 和 `.runtime/rendering-main-generated-preflight.log`。
- 修复在独立本地分支等待集成。回退可撤销该分支的修复提交，风险限于前端渲染和相应验证。

## PR #1347 R1

- R1-01 验证父页面透视控件的导入、渲染及两个事件绑定。删除控件或断开任一事件的反例均被拒绝。
- R1-02 验证企业初始化和侧栏的重试按钮位于错误状态的 `actions` 插槽。默认插槽、错误名称和静态停用均被拒绝。实际组件的重试回归通过。
- R1-03 初始化反馈使用独立样式类，业务域状态标签保留原布局。
- R1-04 Chromium 验证导航标题换行后各行完整可见。注入纵向裁切时，换行断言仍成立，可见性断言正确失败。
- 渲染守卫通过 81 项测试，定向增量验证通过。见 `.runtime/rendering-main-r1-unit-final.log`、`.runtime/rendering-main-r1-enterprise.log`、`.runtime/rendering-main-r1-browser.log`、`.runtime/rendering-main-r1-clipped.log` 和 `.runtime/rendering-main-r1-iteration.log`。
