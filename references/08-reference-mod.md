# 08 参考模组《更好的附魔》索引

`assets/reference_mod/` 是完整可读的实战参考工程，不是模板占位。它的定位是：**当你不知道某个功能在网易 PE Add-on 里长什么样时，直接翻这里找对应文件照结构改**。

## 1. 目录内容

```text
assets/reference_mod/
├── behavior_pack_l2I3h3qP/
│   ├── manifest.json
│   ├── entities/                 （空目录也保留，打包时必须打进去）
│   ├── netease_enchants/         （30 个附魔 JSON）
│   ├── netease_items_beh/        （15 个物品：弓/弩/上弦弩/图鉴书/经验书等）
│   ├── netease_recipes/          （12 个配方）
│   ├── netease_blocks/           （高阶附魔台、闪电苦力怕模型方块）
│   ├── loot_tables/              （箱子战利品）
│   └── Script_BetterEnchant/     （约 45 个 Python 2.7 脚本）
├── resource_pack_7UflXWBp/
│   ├── manifest.json
│   ├── texts/zh_CN.lang          （所有附魔名颜色与说明）
│   ├── ui/                       （图鉴主界面、详情、准星、伤害数字、狂欢夜 HUD）
│   ├── textures/                 （物品、方块、UI、粒子贴图）
│   ├── attachables/              （13 个弓/弩手持模型）
│   ├── animations/               （手持武器动画）
│   ├── animation_controllers/
│   ├── render_controllers/
│   ├── models/ entity/ particles/
│   ├── netease_items_res/        （物品图标与帧动画）
│   └── netease_enchants/         （与行为包对应的 30 个附魔 JSON）
└── BetterEnchant_Addon_reference.zip   （打包后的参考成品，约 359 条目）
```

## 2. 附魔书与附魔内容参考

### 30 个自定义附魔

- 定义集中在 `Script_BetterEnchant/enchantCommon.py` 的 `ENCHANTS` 列表（30 条，按部位展开约 65 条可附记录）。
- 行为包/资源包各一份 `netease_enchants/*.json`，必须保持一致。
- 名称颜色与本地化在 `resource_pack_7UflXWBp/texts/zh_CN.lang` 的 `enchantment.<命名空间>.<id>` 行：
  - 普通：`§f`（白）
  - 宝藏/稀有：`§6`（金）
  - 诅咒：`§c`（红）
- 附魔书 Tooltip 由 `enchantCommon.py` 的 `build_book_tips()` 根据 `ENCHANT_RANK_HEX` 生成；`enchantTipsSystem.py` 在背包变化/获得物品/切手/开背包时用 `ChangePlayerItemTipsAndExtraId` 刷新。

### 附魔类型覆盖

参考工程里可以找到这些真实实现：

| 类型 | 代表附魔/脚本 |
| --- | --- |
| 靴子二段跳 | `doublejump:double_jump` / `doubleJumpSystem.py` |
| 夜视 | `nightVisionSystem.py` |
| 自动熔炼、连锁挖矿、幸运挖矿 | `autoSmeltSystem.py`、`chainMineSystem.py`、`luckyMineSystem.py` |
| 保护/荆棘/耐久/虚弱/中毒/净化/痛觉遮罩 | `advancedProtectionSystem.py`、`thornsSystem.py`、`endureSystem.py`、`weaknessSystem.py`、`poisonSystem.py`、`purifySystem.py`、`painMaskSystem.py` |
| 弓弩专精（快速拉弓、万箭齐发、无尽、力量、冲击、火矢、耐久等） | `enchantClientSystem.py`、`weaponServerSystem.py` |
| 弓弩类武器 9 把（4 金属弓 + 三发弓 + 4 弩 + 4 上弦形态） | `enchantCommon.py`、`netease_items_beh/`、`attachables/` |
| 经验书、智慧、经验收获 | `xpBookSystem.py`、`wisdomSystem.py`、`xpHarvestSystem.py` |
| 熔岩行者、引雷三叉戟、一次性三叉戟、斩首、屠宰 | `lavaWalkerSystem.py`、`thunderTridentSystem.py`、`disposableTridentSystem.py`、`beheadingSystem.py`、`butcherySystem.py` |
| 附魔调优、升级保留附魔 | `enchantTuningSystem.py`、`upgradeKeepEnchantSystem.py` |
| 高阶附魔台 | `tableItemServerSystem.py`、`netease_blocks/high_enchanting_table.json` |
| 附魔图鉴书 + 详情页 | `guideCommon.py`、`enchantGuideBookScreen.py`、`enchantGuideDetailScreen.py`、`ui/enchant_guide_book.json` |
| 夜晚事件（狂欢/畜牧业/丰收） | `carnivalNightSystem.py`、`pastureNightSystem.py`、`harvestNightSystem.py`、`carnivalClientSystem.py` |
| HUD（准星/伤害数字） | `crosshairHud.py`、`damageHud.py`、`ui/crosshair_hud.json`、`ui/damage_hud.json` |
| 富营养化耕地 | `enrichmentSystem.py` |
| 音乐唱片 | `mingdaoSystem.py` |

### 可直接拿来做新附魔的范本

想新增第 31 个附魔时，推荐按下面顺序照抄：

1. `netease_enchants/` 挑一个同类型的 JSON 复制改名（如新增靴子附魔抄 `doublejump`）。
2. 行为包与资源包两份一起改 `identifier`、`description`（本地化 key）、`primary_slots`、`max_level`、`is_treasure_only`、`is_curse`。
3. `zh_CN.lang` 加对应 `enchantment.<ns>.<id>=§f中文名`（按稀有度选色码）。
4. `enchantCommon.py`：
   - `ENCHANTS` 加条目（图鉴用）；
   - `ENCHANT_RANK_HEX` 不用动，不新增稀有度就不用管；
   - `guideCommon.py` 的 `ENCHANT_SLOT_COUNT` 与 `_ENCHANT_SHORT`/`_ENCHANT_DETAIL` 如果图鉴要显示，要同步加文案与数量。
5. 服务端系统读装备/武器 `modEnchantData` 取等级并执行效果；客户端只负责输入上报或 UI 表现。
6. 实机验证：附魔书名称颜色、装备 Tooltip 名称颜色、效果是否按等级生效、图鉴详情是否显示、拆掉附魔后效果是否立即消失。

## 3. 参考模组 manifest

- 行为包 header uuid：`783c64dd-286b-42cf-8211-78498f578e54`；模块 uuid：`b1c1c20f-8f8a-496c-8b56-33093709f7fa`
- 资源包 header uuid：`13194a11-2054-4981-aa75-1f78c92f425b`；模块 uuid：`519ecfb5-d78b-4dab-af0d-3fac3c503703`
- 两包 `version` 均为 `[0,0,1]`，`min_engine_version` 均为 `[1,18,0]`。

**做自己的包时这四个 UUID 必须全部换成新生成的值**，不要直接抄，否则平台会判 UUID 重复。

## 4. 复用参考工程时的改名清单

1. 复制 `behavior_pack_xxx` 和 `resource_pack_xxx` 到你的工程目录，文件夹改英文名。
2. 改两个 `manifest.json`：新 UUID、你的 `name`/`description`、版本 `[0,0,1]`、`min_engine_version: [1,18,0]`。
3. 脚本目录改英文名，`modMain.py` 里的 `MOD_NAME`、各 `System` 导入与名称一致。
4. 资源包 `texts/zh_CN.lang` 各包 `pack.name`/`pack.description` 改成你的名字。
5. 删掉不需要的附魔/武器/脚本与对应 JSON、lang、贴图；删完 `Grep` 一遍旧 ID 与旧系统名确认无悬空引用。
6. 先按 `01-beginner-workflow.md` 跑最小闭环，再逐项加内容；不要一次性全量改完才测试。

## 5. 参考模组里的已知限制（别盲目照抄）

- 参考模组是围绕《更好的附魔》单件作品写的，物品 ID、命名空间、脚本系统名都带该项目前缀，不是通用 SDK 封装。
- 富营养化耕地、部分夜晚事件等曾按文档与代码实现，但最后一次交付时未必全部完成实机全量验收；照搬前按你的需求重新测试。
- 参考模组未覆盖：地图/关卡制作、Java 版、SAPI、光影材质包、自定义实体生物 AI、音乐制作、登录支付/联网服、深度性能优化。
- 网易 ModSDK 接口可能随版本变化；参考工程只证明“在这个工程版本上可用”，遇到接口不存在时以官方最新文档和实机日志为准。