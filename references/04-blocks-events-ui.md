# 04 自定义方块、事件与图鉴 UI

## 1. 自定义方块：常见两种做法

### 1.1 普通自定义方块 JSON

- 行为包 `netease_blocks/<id>.json`：定义 identifier、基础组件、掉落等。
- 资源包 `blocks.json`：把方块 ID 绑定到 `textures/terrain_texture.json` 的贴图与几何。
- 如果只是“看起来像原版附魔台但改材质”，可复用方块模型并换 `netease:block_geometry` 与贴图。

**坐标坑**：`netease:block_geometry` 的模型坐标按 `0~16` 写；位置偏了用“半格 = 8 单位”整体平移 x/z，先出立体预览再改 JSON，实机反馈后再反向微调。

### 1.2 方块实体 + 悬浮动画（`netease:block_entity`）

高阶附魔台做成“悬浮魔法书 + 金色字形粒子”时：

- 行为包/资源包都需要方块实体声明、动画控制器、模型与粒子。
- `blocks.json` 的 `client_entity` 指向实体定义。
- **踩过的坑**：静态方块模型与实体模型会同时渲染；静态模型只保留台座，实体模型只放悬浮书本/动画部件，否则同一本书叠两层。
- 方块被破坏/替换时清理实体与状态，避免残留。

### 1.3 方块交互

- `ServerBlockUseEvent` 可读到玩家手持物品、方块坐标、面方向。
- 高阶附魔台不弹界面，直接按交互状态机：
  1. 手持物品右键台面 → 从手上拿 1 个，生成不可拾取的展示实体，状态记在 Level ExtraData。
  2. 空手右键 → 把台面物品还回背包。
  3. 手持打火石点击 → 开始 2 秒附魔锁定；期间不能取回；不真的点火（取消原版打火石逻辑）。
  4. 到时间结算：扣经验、生成附魔属性、失败退经验；聊天/屏幕提示。
- 台面展示实体只在有玩家靠近（如 24 格内）时存在，避免存档残留“可被捡走的假物品”。
- 方块状态统一写 `serverApi.GetEngineCompFactory().CreateExtraData(levelId).SetExtraData(key, data)`，不要存内存 dict 后重启丢失。

### 1.4 自定义耕地/富营养化

- 不新增方块、不拦截原版锄地行为：监听 `ServerBlockUseEvent`/相关事件，判断玩家手持锄头是否带附魔，记录被锄成耕地的坐标集合（ExtraData）。
- 监听方块变化/破坏/作物收获事件时校验坐标是否仍在记录里；失效就清理，避免坐标被其他方块复用误触发。
- 收获时生成额外经验球要有冷却/只对成熟作物，否则会刷经验。

## 2. 夜晚事件 / 全局玩法

参考实现有三大夜晚事件（狂欢之夜、畜牧业之夜、丰收夜）：

- 服务端系统维护计时器/当前夜晚状态，用 `AddRepeatedTimer` 或事件驱动；不要每帧全图扫描实体。
- 触发条件与夜晚时间用 `GetTimeOfDay`/世界时间判断，注意只在 `0~` 夜晚区间触发且每天只触发一次状态标记。
- 客户端 HUD 用资源包 UI + `CreateUI` 显示像素横幅；**横幅要硬边像素风、透明底、无外发光**，和游戏 UI 同图层观感。
- 事件之间是否可叠加要在代码里写清楚（参考实现允许畜牧业之夜与丰收夜同晚同时触发），改规则前先问用户。
- 试炼宝库等战利品表改 `loot_tables/chests/trial_chambers/reward.json` 与 `reward_ominous.json`；改完检查 JSON 能解析并在创造/测试世界开箱验证。

## 3. 图鉴 UI：结构与交互

参考实现：`resource_pack_7UflXWBp/ui/enchant_guide_book.json`（左页 4 章、右页原生 `scrolling_panel`）、`enchantGuideBookScreen.py`、`enchantGuideDetailScreen.py`、`guideCommon.py`、`enchantGuideBook.json`、`enchantGuideDetail.json`。

### 3.1 文件与入口

1. 资源包 `ui/_ui_defs.json` 注册所有 UI JSON 文件：
```json
{"ui_defs": ["ui/crosshair_hud.json", "ui/enchant_guide_book.json", "ui/enchant_guide_detail.json"]}
```
2. `guideCommon.py` 定义 `BOOK_UI_KEY`、`BOOK_UI_CLS`、`BOOK_UI_DEF`。
3. 客户端系统监听 `UiInitFinished`，调用 `clientApi.CreateUI(MOD_NAME, key, {"isHud": 0, "screenDef": def})`。
4. `ScreenNode` 子类里 `Create()` 解析控件、绑定按钮、刷新文本。

### 3.2 原生滚动列表

- UI JSON 使用 `scrolling_panel`，内容面板尺寸必须足够大（如附魔页高 1906，双列 29 张卡）。
- 脚本通过 `control.asScrollView().GetScrollViewContentPath()` 拿到真实内容路径；不同版本返回值可能是 `xxx.panel` 或带 `/` 的路径，参考 `_ResolveScrollPath` 准备多候选逐步尝试。
- 面板里根据数据动态设置子控件文本/图标；不要写死 29 份大量重复 UI 代码，能用 `guideCommon` 数据循环刷新就循环。
- `Update` 中可延迟若干帧再渲染图标，防止界面刚创建时物品渲染器尚未就绪。

### 3.3 按钮回调（必看审核坑）

嵌套 lambda 使用外层循环变量会被机审 pylint 判 `Undefined variable 'i'`（E0602）：

```python
# 错误，E0602
self._BindButton(path, (lambda i: (lambda args=None: self.OnItemSlot(i)))(index))
# 正确：默认参数
self._BindButton(path, lambda args=None, i=index: self.OnItemSlot(i))
```

或写四个具名工厂方法绑定。按钮必须用 `common.button`/原生按钮控件，不要自创全屏透明区域；点击热区只覆盖物品方块本身，名字和格子间隙不要包进按钮，否则滑动列表会误触。

### 3.4 详情弹层与文案

- 主界面点条目 → `PushScreen(DETAIL_UI_KEY)` → `node.SetContent(payload)`；payload 只传字符串/数字/数组，别在 UI 里做服务端逻辑。
- 文案集中在 `guideCommon.py`：附魔名/等级/位置来自 `enchantCommon.ENCHANTS`，短介绍与长介绍放 `_ENCHANT_SHORT`/`_ENCHANT_DETAIL`，避免 UI JSON 与脚本两处写死。
- 普通/宝藏/诅咒的颜色在 `RANK_COLOR` 里用 RGBA；如果资源包 lang 改了色码，记得同步图鉴颜色。
- 详情页左上角图标用真实物品渲染（`inventory_item_renderer`），不要为了“统一”换成占位贴图；主界面删旧图不等于详情页也要换。

### 3.5 改 UI 前的预览流程

用户偏好：**调整图鉴/界面布局前，先生成预览图（可以用 PIL 合成近似图或用现有贴图拼布局）给用户确认，确认后再改 UI JSON 与脚本**。不要一上来直接改 400KB 的 UI JSON。

## 4. 粒子与视觉小件

- 金色字形粒子可用资源包 `particles/*.json` + 方块实体/客户端系统周期性 `SpawnParticle` 实现；位置在台心上方，控制生命与速度，避免粒子越积越多。
- 夜晚横幅/像素 UI 贴图存 `textures/ui/`，尺寸固定、透明底；`__init__` 里给客户端 UI 用的贴图名统一注册到 `ui/_ui_defs.json` 或对应 JSON。
- 自定义方块模型/贴图重做时：先给用户确认模型与等轴测/游戏内视角预览，再落盘覆盖工程；用户说重做就全部贴图重画，不沿用旧设计。

## 5. 参考文件

- 图鉴数据：`assets/reference_mod/behavior_pack_l2I3h3qP/Script_BetterEnchant/guideCommon.py`
- 主界面/详情：`.../enchantGuideBookScreen.py`、`.../enchantGuideDetailScreen.py`
- UI JSON：`assets/reference_mod/resource_pack_7UflXWBp/ui/`
- 高阶附魔台/耕地/夜晚事件：`.../tableItemServerSystem.py`、`.../enrichmentSystem.py`、`.../carnivalNightSystem.py`、`.../pastureNightSystem.py`、`.../harvestNightSystem.py`