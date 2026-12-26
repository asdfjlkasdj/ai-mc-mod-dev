# 01 零基础工作流与工程结构

## 1. 先选对类型

- 本技能只讲 **网易《我的世界》中国版 PE / 基岩版 Add-on**。
- 不要答应用户“做一张完整地图”：地图需要关卡、存档、`level.dat`、发布结构，本技能没有实机经验。遇到地图需求，明确说明“不熟”，建议查官方“地图上传规则/地图制作”文档或找地图作者。
- 玩法 Mod 常见两种载体：
  - **Add-on**：行为包 + 资源包，可做底包/附加包；本技能主要覆盖。
  - **地图**：包含世界存档与 Add-on；不在本技能承诺范围。

## 2. 新工程最小目录

用 MC Studio 新建“空白附加包”，或直接按下面结构建文件夹。目录名英文优先，避免中文与特殊字符。

```text
your_mod/
├── behavior_pack_xxxx/
│   ├── manifest.json              # 行为包清单，min_engine_version >= [1,18,0]
│   ├── entities/                  # 必须存在（即使为空），机审用它识别行为包
│   ├── netease_enchants/          # 自定义附魔定义
│   ├── netease_items_beh/         # 自定义物品行为
│   ├── netease_recipes/           # 合成配方
│   ├── netease_blocks/            # 自定义方块（可选）
│   ├── loot_tables/               # 宝箱/掉落表（可选）
│   └── Script_YourMod/
│       ├── __init__.py
│       ├── modMain.py             # 注册服务端/客户端系统
│       ├── yourCommon.py          # 双端共享常量与数据
│       └── xxxSystem.py           # 各玩法系统
└── resource_pack_xxxx/
    ├── manifest.json              # 资源包清单
    ├── textures/                  # 必须存在，用于识别资源包
    ├── texts/zh_CN.lang           # 中文名称与附魔颜色
    ├── ui/_ui_defs.json           # UI 定义入口
    ├── ui/*.json                  # 具体界面
    ├── netease_enchants/          # 与行为包同名的附魔客户端定义
    ├── netease_items_res/         # 物品图标/帧动画
    ├── attachables/               # 手持模型（可选）
    ├── animations/                # 动作与粒子（可选）
    ├── animations_controllers/、render_controllers/、models/（按需）
    └── sounds/（如自己做音效，需 .ogg ≤128kbps）
```

## 3. 两个 manifest 的最低要求

行为包 `manifest.json` 关键字段：

```json
{
    "format_version": 2,
    "header": {
        "description": "",
        "min_engine_version": [1, 18, 0],
        "name": "behavior_pack",
        "uuid": "唯一的-uuid",
        "version": [0, 0, 1]
    },
    "modules": [
        {"type": "data", "uuid": "另一个唯一uuid", "version": [0, 0, 1]}
    ]
}
```

资源包把 `modules[0].type` 改为 `"resources"`，并给另一组 UUID。平台审核错误码 37 明确要求 `min_engine_version` 不能低于 `[1,18,0]`；错误码 42 要求更新包版本时两个 manifest 的 `version` 一起加。

## 4. 第一个最小闭环（以“一个附魔”为例）

1. 选 ID：如 `doublejump:double_jump`。
2. 在 `behavior_pack/netease_enchants/` 与 `resource_pack/netease_enchants/` 各放一份同名 JSON，内容一致（字段见 `02-enchant-system.md`）。
3. 在 `resource_pack/texts/zh_CN.lang` 加：
   `enchantment.doublejump.double_jump=§f二段跳`
4. 在 `Script_YourMod/modMain.py` 注册一个服务端系统。
5. 服务端系统监听事件，检查玩家靴子的 `modEnchantData` 是否含 `doublejump:double_jump`，做效果。
6. 客户端系统负责按键/状态上报（如果需要）。
7. 进游戏：给靴子刷附魔书 → 穿靴子 → 触发 → 看效果和 Tooltip。

不要一开始就铺 30 个附魔；先做通一个，再批量复制。

## 5. 0 基础用户的验收动作

每次改完让用户按顺序做：

1. 完全退出世界/重启客户端（刷新 scripts、lang、UI）。
2. 进入开发/测试世界，确认控制台出现你的 `print("===XXX=== ...加载成功")`。
3. 用 `/give` 或创造菜单拿物品，验证一条核心流程。
4. 截图或复制日志反馈；如果只有“还是不对”，让用户提供“做了什么 → 期待什么 → 实际看到什么”。

## 6. 常见起点错误

- 只改行为包没改资源包：附魔不会显示或没有名字。
- 把文件夹名改成中文或带空格：上传机审可能直接报命名错误（错误码 16）。
- 空 `entities/` 文件夹只存在于磁盘：Python `zipfile` 只写文件不会写它，上传后报错误码 24；必须写目录条目或运行本技能打包脚本。
- 改了 `MOD_NAME` 但 UI 注册还用旧字符串：界面打不开，日志会出现系统找不到。
- 没重启客户端就验收：旧脚本/旧资源包缓存会让你误判。

## 7. 工具箱与校验

```bash
# 打包前体检（推荐）
python scripts/preflight_check.py <project_root>

# 按中国版规则打包
python scripts/package_addon.py <project_root>

# 如有 Python 2.7：
python2.7 -m compileall -q <project_root>/behavior_pack_xxx/Script_YourMod
```

每次改脚本后至少做：Python 2.7 语法检查（或同语法等价的 lint）、所有 JSON 用 UTF-8 解析、全路径 ASCII 检查、打包后 `zipfile.testzip()`。