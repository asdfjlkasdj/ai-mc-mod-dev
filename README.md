# ai帮我开发网易《我的世界》mod

面向 **网易《我的世界》中国版 PE / 基岩版 Add-on** 的零基础 AI 开发 Skill。

目前只需要下载个 MC Studio，给 AI 说出你的简单想法，就能开发并发布自己制作的创意小 Mod，豆包也可以开发呦。

目标：让 0 基础用户也能在 AI 协助下，按正确顺序做出能进游戏、能过机审、能上传的附魔 / 武器 / UI 整合包。

终极目标：一切的一切、所有的一切都交给 AI，你只负责提意见，做甲方。

目前这个 Skill 做出来的东西相对较少，经验还不是很成熟。希望大家用这个 Skill 做出更多成熟项目，再用这些项目反过来不断完善这个 Skill，真正实现任何人都能将自己的有创意的想法复现出来。

## 这个 Skill 能快速帮你做什么

- **从零搭工程**：MC Studio 空白附加包目录结构、行为包 / 资源包、`manifest.json`、`modMain.py`、Python 2.7 约束。
- **自定义附魔**：`netease_enchants` 双包 JSON、`zh_CN.lang` 名称颜色、附魔书 `customTips`、附魔台与洗附魔提示清理。
- **武器与物品**：进阶弓 / 弩、三发弓、蓄力与松手判定、弩拉满换 `_charged` 物品、合成配方、图标与手持模型。
- **动作与表现**：`query.mod.*` + `AddPlayerAnimationIntoState` 注入拉弓 / 举弩动作、`attachable`、二段跳、准星 HUD、伤害数字、原版音效。
- **自定义方块与事件**：`netease_blocks`、方块实体外观、高阶附魔台交互、粒子、自定义耕地状态、夜晚事件。
- **图鉴 / UI**：`ui/_ui_defs.json`、`ScreenNode`、原生 `scrolling_panel` 滚动列表、网格热区、详情弹层。
- **排错与审核**：E0602 未定义变量、禁用 `os`、错误码 16 / 18 / 20 / 24 / 37 / 42 的定位与修复。
- **打包发布**：Add-on zip 结构、空 `entities/` 目录条目、发布图片规格、H.264/AAC/16:9 视频转码。

## 它不能做什么（请先看）

- **不能做地图**：没有做过地形 / 关卡 / 剧情地图 / 存档结构，地图需求请让 AI 现场搜索官方最新文档。
- 只覆盖 **网易中国版 PE / 基岩版 Add-on**；不覆盖 Java 版、联机大厅开服、SAPI 服务端模组。
- 不擅长复杂自定义实体模型与动画、光影 / Shader、音乐与音效制作、登录支付与后台服务。
- 不保证 SDK 行为永不变，也不保证一次过审；所有完成项都必须经过语法检查 + 资源校验 + 实机验证。
- 不能代替你登录账号或操作开发者平台上传。

## 仓库内容

```text
.
├── SKILL.md                  # Skill 入口：能力、工作流、硬性约束
├── README.md
├── references/
│   ├── 01-beginner-workflow.md
│   ├── 02-enchant-system.md
│   ├── 03-weapons-items-actions.md
│   ├── 04-blocks-events-ui.md
│   ├── 05-debugging-and-pitfalls.md
│   ├── 06-prompting-playbook.md
│   ├── 07-packaging-and-publish.md
│   └── 08-reference-mod.md
├── scripts/
│   ├── preflight_check.py    # 打包前静态体检
│   └── package_addon.py      # 按网易规则生成可上传 zip
└── assets/
    └── reference_mod/        # 《更好的附魔》完整参考模组（约 2.7 MB）
```

参考模组包含：30 个自定义附魔、4 把进阶金属弓 + 三发弓 + 4 把弩（含 4 个上弦形态）、约 45 个脚本、附魔图鉴 UI、高阶附魔台、夜晚事件、双包 manifest 与打包好的参考 zip。

## 安装到你的 AI 环境

把整个文件夹放到你所用 AI 环境的用户 Skill 目录，目录名保持 `ai-mc-mod-dev`：

```bash
git clone https://github.com/<你的用户名>/ai-mc-mod-dev.git
mkdir -p "<workspace>/.user_skills"
cp -r ai-mc-mod-dev "<workspace>/.user_skills/ai-mc-mod-dev"
```

Windows PowerShell 示例（请把 `<workspace>` 换成实际路径）：

```powershell
git clone https://github.com/<你的用户名>/ai-mc-mod-dev.git
New-Item -ItemType Directory -Force "<workspace>\.user_skills" | Out-Null
Copy-Item -Recurse -Force ".\ai-mc-mod-dev" "<workspace>\.user_skills\ai-mc-mod-dev"
```

## 怎么用

对 AI 说：

> 用 `ai-mc-mod-dev` 技能，帮我从零做一个网易我的世界中国版 PE 的附魔书……

或者直接把 `SKILL.md` 的内容发给 AI，让它按里面的流程带你做。给 0 基础用户的提示词模板见 `references/06-prompting-playbook.md`。

## 附带脚本

```bash
# 打包前体检
python scripts/preflight_check.py <你的工程目录>

# 按网易中国版规则打包（输出 release_mod.zip）
python scripts/package_addon.py <你的工程目录> [输出.zip]
```

脚本已在参考模组上实测：

- `preflight_check.py`：329 个文件、172 个 JSON、46 个 Python 脚本全部通过。
- `package_addon.py`：生成 359 个条目，包含空的 `entities/` 目录，无中文 / 特殊符号路径。

## 说明

参考模组《更好的附魔》用于展示网易 PE Add-on 的实际写法，不是通用 SDK 封装。网易 ModSDK 接口可能随版本变化，遇到不一致时请以官方最新文档和实机日志为准。