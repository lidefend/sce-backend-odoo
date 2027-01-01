# 项目业务域后端集中整改

GitHub #1557 汇总 #1554、#1555、#1556。本批基于 f0cca8489，通过同一候选交付。

- 本人任务与当前项目筛选
- 工程分配层级金额
- 按单位展示工程量
- 立项必填区与新建提示
- 草稿资料补录
- 项目成本与财务入口
- 我的工作任务入口
- 待办来源标识

工程数量与金额取自有效的 project.boq.allocation 明细。本级金额可加总，含下级金额为递归小计，模型禁用默认分组求和。WBS 发布本级分单位数量，移除恒为零的兼容字段。project.task 的同名字段由任务清单计算，单独保留。

项目筛选取自 project.task.user_ids；财务与成本按原生动作的本人条件和当前 project_id 取交集。待办来源名称按访问者身份读取。工作台入口、补录按钮和立项分区由原生视图及动作发布。

“我的工作”归跨域场景 my_work.workspace。my.work.summary 从各来源读取本人可办理事项，项目任务仅是其中一个来源。项目任务子查询按原生 user_ids 集合选择。场景正式入口为 /s/my_work.workspace；问题记录中的 /p/my_work.workspace 命中通用列表，需要在导航消费侧复测。

全局页面实际请求产品工作台分支。保留付款与审批，投影原生分派任务和指向公司业务记录的本人活动，按当前公司、记录规则及发布入口读取。个人工作场景的已发布 /p 路径绑定专用工作台。项目概览入口仍按当前项目限定。

## GitHub 验收索引

以下是复现与验收依据。已实现、安装验证、页面验证和独立评审分别核对。

### [#1550](https://github.com/lidefend/sce-backend-odoo/issues/1550)

- [后端整改明细：用户在哪一步读不懂，契约应该交付什么](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8274585295)
- [契约内容评审：用实际选角色的决定来验收](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8274597740)
- [用户在角色页实际会卡住的问题（按场景复核）](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8274615092)
- [新增走查：管理员点“确认”前后，能否说清这次改变了谁、改变了什么？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275514109)
- [追加 5 项：办理之后，我还能找到原单、认出经手人、知道下一步吗？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275578111)
- [继续走查企业角色分配列表：勾选一组记录后，管理员能否判断会发生什么？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275669576)
- [追加走查：授权单结束后，管理员如何回答员工？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275716967)
- [从一个员工的「数据权限 → 分配或调整企业角色」入口走查（17–19）](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275795222)
- [20–22｜管理员回查「企业角色授权记录」时，能否说清当时发生了什么？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275833413)
- [23–25｜恢复默认和取消编辑时，管理员能否预见下一步？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275863543)
- [26–29｜从角色页给员工授权：点确认后到底提交了什么？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275871006)
- [30–31｜浏览器复现：授权人员身份与候选状态](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275910347)
- [32–34｜同一个人员/角色选择任务，换设备和输入方式后还能完成吗？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275917456)
- [35–37｜有结果、尚未查询、查询失败，这三种状态管理员能分清吗？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275930787)
- [38–39｜发现一个可确认到错误对象的窄屏交互](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8275948180)
- [40–41｜管理员收窄财务岗位职责时，能否预见保存和取消的影响？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276029105)
- [42–44｜同一个员工，从系统用户列表、档案和数据权限页看，会得到相同答案吗？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276048287)
- [45–46｜从角色回查时，“能看什么”和“该打开哪笔”还各有一个断点](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276075753)
- [47–48｜新建角色并同时分配人员：保存后的反馈够不够用？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276131426)
- [49–50｜独立移动端成员选择器的恢复操作](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276148290)
- [Web 前端复验进展｜33、34、35、37、38 已在 feature/role-ux-01 工作树修正](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276153296)
- [51–52｜撤掉一个角色后，员工为什么还看得到这笔业务？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276163902)
- [53–54｜在搜索结果中辨认岗位和授权依据，业务值是否与详情一致？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276201738)
- [55｜“我打开的是王芳的分配记录，为什么提醒我必须找另一位管理员？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276240467)
- [本轮第 30–55 项的前端修复回执：本地分支 `feature/role-ux-01` 提交 `811da49da` 已处理第 31、33、34、35、37、38 项。](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276311829)
- [56｜“提示让我回角色页点『更新已授权人员』，为什么找不到这个按钮？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276507360)
- [第 56 项补充可复核证据（本地分支 811da49da）。使用仓库现有测试适配器 _NativeTreeFormFixtureParser，读取 business_ro](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276538388)
- [第 56 项追加验证：已从按钮解析追到 V2 动作契约，再到 Web 的确认文案函数。复核分支 feature/role-ux-01，提交 811da49da。复现方式：](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276593618)
- [57–58｜管理员点确认时，能判断此刻生效的是哪一步吗？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276627033)
- [59–60｜从普通角色详情查人、选人时，名单回答了哪个问题？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276672645)
- [第 30 项前端选择器已修复，本地分支 feature/role-ux-01 提交 c429f00d5。复现数据为已选陈敏和另一条姓名未返回的记录。编辑态和只读态均在原位](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276737452)
- [第 30 项确认环节补证；第 61 项 Web 文案已修复](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276783711)
- [62｜“我在分配人员向导里选错了人，点表单底部的『取消』能直接退出吗？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276821454)
- [63–64｜从授权名单勾选多人办理，到底处理了几人？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276898520)
- [65｜“我勾了采购经办和仓管两笔分配，列表只说『失败 1』，该改选哪一项？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276932083)
- [66｜“我确认的是甲、乙两批；如果勾选在等待期间变成甲、丙，这次到底办哪两批？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8276991669)
- [67–68｜批量办理之前选了几条，之后新入队几批？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277032883)
- [69–70｜授权调整提交后，我该等谁、去哪里核实结果？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277069675)
- [71–72｜管理员读授权调整人数时，能否看出统计的是哪群人、哪件事？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277108402)
- [73–74｜回查已办授权：当时有无人工审批？该角色是否授予利润查看权？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277140928)
- [75–76｜从授权历史核对“当时用的是哪版、哪一笔调整”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277170888)
- [77–78｜打开历史「授权依据」，该版本能看哪些金额？点击更新会用哪一版？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277202559)
- [79｜“项目盈亏分析能看什么？右边的 cost.approve 是说我能批准付款吗？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277237900)
- [80–81｜比较实际岗位时，办理明细为何会漏掉决定性的职责？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277289324)
- [补充第 53、54 项的排查和复验结果。](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277354249)
- [第 50 项已在前端分支 `feature/role-ux-01` 修复，本地提交 `016a9f273`。](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277421122)
- [第 37 项补充独立移动端修复。用户问题：“我已经按公司筛过，为什么现在只看到一串英文，连清除公司都找不到？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277448685)
- [第 49 项｜管理员在移动端核对已选人员时，姓名读取中断或超出一页。本地分支 `feature/role-ux-01` 已修复，提交 `6f22599f3`。](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277488818)
- [“我把姓名改了，甲公司旁边的 12 个人是这次找到的吗？” 排查发现，管理员在人员选择器输入新关键词后，前端清除了候选记录，却保留上次查询的公司选项和数量。真实 Web ](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277544234)
- [第 36 项已修复。管理员分配人员时，“搜不到这个姓名”的三种结果现在有不同反馈。](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277605708)
- [第 39 项已在 Web 前端修复。管理员按当前条件搜到 3 个角色、每页显示 2 个时，现在首页显示“显示第 1–2 条，共 3 条”，可点“下一页”找到第 3 个角色](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277691573)
- [第 32 项仍待契约补全｜输入“陈敏”出现两人，管理员凭什么选择其中一位？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277736776)
- [“我选了 5 个人，提交前怎么核对第 4、5 人？能只移除第 4 人吗？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277786295)
- [名单核对交互补充：“我用键盘移除一个人后，能接着核对下一人吗？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277814468)
- [“我在第 1 版点『更新已授权人员』，要更新的是用第 1 版的人，还是所有落后于最新版的人？他们将改用哪一版？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277845221)
- [“历史记录写着‘调整角色职责’，列了‘合同查看、合同经办’。这次新增的是查看，还是经办？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277871795)
- [普通企业角色撤销后，管理员无法从记录定位这一次撤销的办理单](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277909648)
- [已办单的人员名单：“这里的『已撤销』指这张分配单当时没办成，还是这个人后来被撤销了？”](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277956104)
- [对第 15 项补充失败详情的复核，并补记一个可定位的失败原因文案](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277972046)
- [选了三个人，还没预览就取消。为什么重新打开单据，“本批用户数”成了 0？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8277987948)
- [第 8、9 项补证｜申请被驳回并取消后，我重办时究竟该删掉利润权限，还是改企业范围？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8278016910)
- [批量预览的可读性：只调整成本利润，为什么要从 503 行里核对这次变化？](https://github.com/lidefend/sce-backend-odoo/issues/1550#issuecomment-8278035269)

### [#1554](https://github.com/lidefend/sce-backend-odoo/issues/1554)

- [从项目概览复核首次送审、驳回重提、通过待启动和启动后](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278104603)
- [从“快速创建”到项目台账：能否找回刚建的那笔、认出下一步？](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278142843)
- [草稿显示“立项完成度 1/3”，经办人现在能提交吗？点“去补齐资料”会编辑哪笔？](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278151973)
- [标准立项保存后能不能接着提交？按月份回查时，为何找不到刚填写的开竣工计划？](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278187256)
- [“我替同事立项，明明选他做项目经理，台账为什么先显示我？他打开详情又会看到谁？”](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278219542)
- [同一张项目详情里出现两个“项目经理”，交接项目时以哪处为准？](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278227428)
- [联营项目从哪个“快速创建”进入，会影响我能不能选对经营方式](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278253611)
- [“我暂时没填业主，后来把单位填进了‘客户’，为什么立项资料还缺业主？”](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278279537)
- [经办人在甲项目概览点“查看财务”，想看甲项目的钱，入口实际指向“我的付款申请”](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278314174)
- [项目概览里的“查看阶段要求”：经办人想知道现在要做什么，点开却是配置清单](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278410108)
- [项目概览联审记录｜从甲项目点进去，到底还能看到甲项目的什么？](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8278415184)
- [项目经理浏览器实证与责任层（分支前端 96c55973b，local.dev，1440×960）](https://github.com/lidefend/sce-backend-odoo/issues/1554#issuecomment-8279019064)

### [#1556](https://github.com/lidefend/sce-backend-odoo/issues/1556)

- [项目经理维护工作分解计划：添加一项、缩进一层、校验版本，分别在哪里卡住？](https://github.com/lidefend/sce-backend-odoo/issues/1556#issuecomment-8278472399)
- [项目执行计划｜项目现在按什么安排施工？我改的内容何时开始执行？](https://github.com/lidefend/sce-backend-odoo/issues/1556#issuecomment-8278507005)
- [已用有分配记录的项目复现，数量 10 显示为 0，分配 1,200 元在表尾显示 3,600](https://github.com/lidefend/sce-backend-odoo/issues/1556#issuecomment-8279014002)

### [#1557](https://github.com/lidefend/sce-backend-odoo/issues/1557)

- [补充复现｜接单人点「我的工作」，打开的是项目台账](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279127993)
- [待办事项｜回款申请和结算确认的「来源记录ID」都是 1，经办人无法用它辨认单据](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279163770)
- [产品配置｜企业管理员看不懂参数适用于谁、谁能维护](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279337684)
- [项目中心、安全管理｜风险库列表的“Active”是什么？另有驾驶舱入口名称错字](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279374222)
- [产品配置｜企业设置让业务配置管理员进入「企业角色分配」，同账号的业务菜单却找不到这个入口](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279396250)
- [财务中心 P1｜申请备用金，页面却要求按扣款单填写](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279424863)
- [全业务域浏览器复核总表（前端整改单 #1558）](https://github.com/lidefend/sce-backend-odoo/issues/1557#issuecomment-8279485695)

### [#1558](https://github.com/lidefend/sce-backend-odoo/issues/1558)

- [成本中心｜保存目标成本草稿被拒后，同一条拒绝原因显示两次](https://github.com/lidefend/sce-backend-odoo/issues/1558#issuecomment-8279337909)
- [合同中心｜同一笔人民币合同，一行金额采用两套格式](https://github.com/lidefend/sce-backend-odoo/issues/1558#issuecomment-8279374451)
- [会计账务中心｜“分析分配”显示 {"1":100}，会计看不到钱分给哪个账户](https://github.com/lidefend/sce-backend-odoo/issues/1558#issuecomment-8279407550)

角色范围、公司归属、发布权限和项目筛选由后端按来源记录裁决。前端只消费业务标签和已发布的场景。新建态和重复错误提示以 role-ux-01 的 bc7a495aa、a1775a8cf 为联测依据。已在 #1550、#1557、#1558 评论回传事实链。

f86bfea4a 的受管安装回执 1798802156364298693 为 31 项通过（含公司活动、他公司排除、项目任务和 WBS 汇总）。后续前端重叠修改已撤回，生产端的已授权新建记录 id 条件独立于无关默认值计算。浏览器环境由 role-ux-01 保留，尚无公司事项与项目任务同时出现并打开的端到端回执。

通用新建记录身份契约和原生金额字段验证映射分别由 #1560 和 #1561 独立交付。本分支的契约缓存签名对应业务入口标签变更。WBS 金额字段的远端验证依赖 #1561。

## 驾驶舱和项目结构

安装态复现了同一驾驶舱动作的两个菜单身份。正式工作台菜单持有动作，停用旧空菜单并移除能力侧重复声明。项目与 WBS 节点从已安装的动作取得视图、层级及当前项目域。

投标按钮在双项目回放中返回空域，结构记录 1、2 都被选中，而投标仅属于第一个项目。修正由投标记录取得项目，复用项目关联窗口动作。安装态反例回执为 1798810692133307295。#1573 独立交付消费证据判定。
