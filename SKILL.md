---
name: ai-mc-mod-dev
description: 项目「ai帮我开发网易《我的世界》mod」：面向网易《我的世界》中国版 PE/基岩版 Add-on 的零基础 AI 开发技能。当用户想从零做模组/整合包、写自定义附魔、进阶弓弩武器、手持/玩家动作、附魔台与自定义方块、夜晚事件、图鉴 UI、排查网易 MCStudio 脚本报错、或按平台规则打包上传时使用。内含已实机跑通的《更好的附魔》参考模组、打包脚本与踩坑清单，并明确说明不覆盖地图、光影、自定义实体等范围。
---

# ai帮我开发网易《我的世界》mod

这是一个面向**网易《我的世界》中国版 PE（基岩版）Add-on** 的实战技能。目标：让 0 基础用户也能在 AI 协助下，按正确顺序做出能进游戏、能过机审、能上传的附魔/武器/UI 整合包。

## 这个 Skill 能快速带你做好什么

- **从零搭工程**：MC Studio 新建空白附加包后的目录含义、行为包/资源包/`manifest.json`、脚本入口 `modMain.py`、Python 2.7 代码约束。
- **自定义附魔**：用 `netease_enchants` 注册附魔，配齐行为包 + 资源包 JSON、`zh_CN.lang` 名称颜色、附魔书 `customTips`、附魔台/附魔书产出与洗附魔后的提示清理。
- **自定义武器与物品**：进阶弓/弩、三发弓、蓄力与松手判定、弩拉满换 `_charged` 物品、合成配方、创造菜单注册、图标与手持模型。
- **动作与表现**：`query.mod.*` 变量 + `AddPlayerAnimationIntoState` 注入原版拉弓/举弩动作、`attachable` 第一/第三人称、二段跳 `0.48` 竖直速度、自绘准星 HUD、伤害数字、原版音效播放。
- **自定义方块与系统**：`netease_blocks`、方块实体外观、高阶附魔台台面与打火石交互、金色字形粒子、自定义耕地状态、夜晚事件与其他服务端玩法事件。
- **图鉴/说明 UI**：`ui/_ui_defs.json`、`ScreenNode`、原生 `scrolling_panel` 滚动内容、网格按钮热区、详情弹层、像素素材与实机预览流程。
- **排错与审核**：日志/屏幕提示定位、录屏抽帧核实、静态检查 E0602/禁用 `os`、打包错误码 16/18/20/24/37/42 的处理。
- **打包与发布**：全英文安全路径的 Add-on zip、必须包含的空 `entities/` 目录条目、发布图片规格、H.264/AAC/16:9/≤50MB/≤90s 视频转码、992×558 封面图。

## 先说实话：不能承诺的范围与局限

- **不能快速做地图**：没有做过地形/关卡/剧情地图/存档结构/`level.dat`，不要承诺“帮你做地图”。地图需求请让 AI 现场搜索网易官方最新文档或另找专长。
- 只覆盖**网易中国版 PE/基岩版 Add-on（物品、附魔、方块、UI、脚本玩法）**；不覆盖 Java 版、联机大厅/服务器开服、SAPI 服务端模组。
- 不擅长：自定义实体模型与复杂动画、粒子编辑器深度调参、材质光影/Shader、音乐与音效制作、登录支付与后台服务、商业定价与合同。
- 不保证 SDK 行为永不变；遇到具体 API 参数不确定时，先查官方文档 / 实际 `inspect` 或让用户提供报错与版本。
- 不保证一次过审，也不能代替真机测试。所有“已完成”必须经过**语法检查 + 资源包/行为包校验 + 实机或日志证据**。
- 不能替用户操作账号登录或实际上传开发者平台；产出可上传的 zip 与素材，由用户自行上传。

## 开始前只问最关键的 3 件事

1. 目标是**从零新做**还是**改已有工程**？已有工程先读目录和 `manifest.json`，不要覆盖用户文件。
2. 这一版先做哪一个最小闭环（例：1 个附魔书 + 1 把弓 + 1 个图鉴页），不要一次铺 30 个附魔。
3. 运行端是手机 PE 还是电脑基岩版？有没有截图/日志/录屏/官方链接？

## 标准工作流（0 基础照做）

1. **定需求**：把用户的一句话拆成“文件清单 + 验收标准”。例：“做一个二段跳附魔”= 行为包/资源包附魔 JSON + `zh_CN.lang` 白色名字 + 靴子附魔判定 + 客户端跳跃上报 + 服务端 `SetPlayerMotion((vx,0.48,vz))` + 实机验证。
2. **看现状**：先 `Glob/Grep/Read` 当前工程，确认 `MOD_NAME`、系统名、事件名、常量、已有 JSON 风格；不要凭记忆写接口。
3. **小步实现**：一次只改一个系统；改完立刻做 Python 2.7 编译、JSON 解析、路径 ASCII 检查。
4. **实机验证**：让用户进游戏测并回传日志/截图；需要时用屏幕提示（`SetOneTipMessage`/`NotifyOneMessage`）而不是只 `print`。
5. **打包前检查**：跑 `scripts/preflight_check.py`，再跑 `scripts/package_addon.py` 生成 zip；核验 zip 顶层只有行为包和资源包两个文件夹。
6. **上传/发布**：按 `references/07-packaging-and-publish.md` 准备视频、封面和纯文本详情。

## 硬性工程约束（违反会直接翻车）

- **Python 2.7 语法**：文件头 `# -*- coding: utf-8 -*-`；中文用 `u"..."`；打印含中文先 `.encode("utf-8")`；不要用 Python 3 的 f-string/typing。
- **禁止导入 `os` 等平台禁用模块**（含本地文件读写、`os.getcwd()`、临时目录调试文件）。允许的常用模块：`json`、`math`、`random`、`time`、`traceback` 与 `mod.*`/ModSDK；平台审核会报 “use some disabled module function: ['os']”。
- **禁止嵌套 lambda 依赖外层循环变量**：`(lambda i: ...)(index)` 会被机审 E0602 判 `Undefined variable 'i'`；改成默认参数 `lambda args=None, i=index: self.OnXxx(i)`，或抽成具名方法。
- **系统名/模块名/事件名/常量名一改全改**：`modMain.py`、`xxxCommon.py`、客户端、服务端、UI 注册必须完全一致。
- **客户端只负责输入与判定并上报，服务端校验并改世界**；不要把改运动/扣物品/发奖励放在客户端。
- **附魔 Tooltip 颜色有两套**：装备/武器上附魔名颜色读资源包 `texts/zh_CN.lang` 的 `enchantment.*` 字符串（普通 `§f` 白、宝藏 `§6` 金、诅咒 `§c` 红）；附魔书的 `customTips` 由 `enchantCommon.build_book_tips()` 用 `ENCHANT_RANK_HEX` 生成。两边都要同步改，只改一边会出现“书是白的、装备还是蓝的”。
- **UI 优先照抄原版控件机制**：滚动列表用原生 `scrolling_panel`，不要自创翻页按钮；网格点击热区只包物品方块，不要把名字和间隙也做成按钮；改布局先出预览图等用户确认。
- **打包 zip 内路径/文件名只用 ASCII 安全字符** `a-zA-Z0-9._-/`；zip 顶层只有行为包、资源包两个文件夹，且必须写入目录条目（空 `entities/` 也要存在）。
- **不要擅自改用户没让改的东西**：用户说“改成人家要求的”并给视频/截图时，先读材料确认到底改格式、改文案还是改代码；拿不准先问。

## 参考文件索引（按需读取，不要一次全读）

- `references/01-beginner-workflow.md`：0 基础建工程、目录结构、最小闭环、验收清单。
- `references/02-enchant-system.md`：新增一个自定义附魔的完整步骤、附魔书 Tip、颜色、附魔台与常见坑。
- `references/03-weapons-items-actions.md`：弓弩物品/配方/attachable/动画注入/二段跳/准星/音效。
- `references/04-blocks-events-ui.md`：自定义方块、方块实体、夜晚事件、耕地状态、图鉴 UI 与滚动列表。
- `references/05-debugging-and-pitfalls.md`：问题定位方法、日志与事件顺序、踩过的坑总表。
- `references/06-prompting-playbook.md`：怎么向 AI 提需求、怎么让 AI 自我检查、报错/录屏时怎么给提示词。
- `references/07-packaging-and-publish.md`：上传规则、错误码、打包脚本、视频/封面/详情规格。
- `references/08-reference-mod.md`：参考模组《更好的附魔》文件地图与可抄片段。

## 附带脚本与模板

- `scripts/package_addon.py <project_root> [out.zip]`：按中国版 Add-on 规则打包；自动识别行为包/资源包、写入目录条目、校验 ASCII 路径与 `manifest.json`。
- `scripts/preflight_check.py <project_root>`：打包前体检（manifest、min_engine_version、空 `entities/`、禁用 `os`、pyc/缓存文件、JSON 合法性、Python 2.7 编译若环境可用）。
- `assets/reference_mod/`：可直接 `Read/Grep` 的《更好的附魔》参考模组（30 个附魔、9 把基础弓弩及 4 个上弦形态、图鉴 UI、约 45 个系统脚本）。这是**参考实现**，不是要求每次照抄整包；引用时先结合用户当前工程改常量与路径。

## 建议的执行口径

- 先读 `references/01-beginner-workflow.md` 对齐全局，再按任务读对应分册；不要为了一个简单附魔把 40 个参考脚本全读一遍。
- 用户完全 0 基础时：每一步只给一个动作 + 一个验收结果；文件放哪里、改哪几行、怎么进游戏测，都要说清楚。
- 用户问“能不能做 X”而 X 在局限清单里时，直接说不能/不熟，并给可搜索学习的方向，不要硬编接口。
- 交付前必须自检：导出文件在、编译通过、zip 可解压且结构正确、用户要求的规格逐项核对。