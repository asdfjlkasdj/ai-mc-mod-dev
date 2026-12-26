# 03 武器、物品与动作

## 1. 自定义弓/弩需要的文件

以 `metal_bow:iron_bow` 为例：

| 文件 | 作用 |
| --- | --- |
| `behavior_pack/netease_items_beh/iron_bow.json` | 注册物品、可附魔槽位、使用时长、耐久、创造菜单、自定义 tips |
| `resource_pack/netease_items_res/iron_bow.json` | 物品图标与帧动画 |
| `behavior_pack/netease_recipes/iron_bow.json` | 合成配方 |
| `resource_pack/attachables/iron_bow.attachable.json` | 第一/第三人称手持模型与拉弓贴图 |
| `resource_pack/animations/held_weapons.animation.json` | 手持几何/动作定义 |
| `resource_pack/textures/items/...` | 图标、拉弓 0/1/2 帧贴图、满弦帧 |
| `resource_pack/textures/item_texture.json` | 物品图集映射 |

### 行为物品 JSON 关键字段

```json
{
  "format_version": "1.10",
  "minecraft:item": {
    "description": {
      "identifier": "metal_bow:iron_bow",
      "custom_item_type": "ranged_weapon",
      "register_to_create_menu": true,
      "category": "Equipment"
    },
    "components": {
      "minecraft:max_stack_size": 1,
      "minecraft:hand_equipped": true,
      "minecraft:enchantable": {"slot": "bow", "value": 15},
      "minecraft:use_duration": 72000,
      "minecraft:use_animation": "bow",
      "minecraft:max_damage": 384,
      "minecraft:repairable": {"repair_items": [{"items": ["minecraft:iron_ingot"], "repair_amount": 96}]},
      "netease:render_offsets": {"controller_scale": 1.0},
      "netease:customtips": {"value": "§9武器"},
      "netease:frame_animation": {"frame_count": 3, "texture_name": "metal_bow:iron_bow_frame", "animate_in_toolbar": false}
    }
  }
}
```

要点：

- 弓的 `slot` 为 `bow`；弩为 `crossbow`。脚本接管发射不代表引擎删掉原版蓄力，所以仍配 `use_animation`/`use_duration`，并同时用脚本上报真实蓄力时间。
- 自定义弓弩的创造菜单分类用 `Equipment`，记得 `register_to_create_menu: true`，否则创造栏看不到。
- 已上弦的弩单独注册 4 个 `*_charged` 物品 ID（如 `metal_crossbow:iron_crossbow_charged`），资源包对应完整满弦贴图与图标。

### 配方

`minecraft:recipe_shaped`，`tags: ["crafting_table"]`，`pattern` + `key` + `result.item/count`。配方里引用原版物品写 `minecraft:xxx`，引用自定义物品写自己的完整 ID；确保行为包已注册该物品，否则配方静默无效。

## 2. 客户端输入与服务端发射

参考实现：`weaponServerSystem.py`、`enchantClientSystem.py`、`enchantCommon.py`。

### 推荐分工

- **客户端**：
  - 读当前手持物品（`CreateItem(playerId).GetCarriedItem()`，必要时用背包槽位兜底）。
  - `OnItemStartUse`/`OnItemStopUse` 记录按下起始 `time.time()`；松手把真实 `duration` 通过 `NotifyToServer(WEAPON_SHOOT_EVENT, {...})` 发给服务端。
  - 手机端部分事件可能不触发，要加 `Update`/定时器兜底检查蓄力状态并发送。
  - 拉弓时显示自绘准星；松手、短击、切换到非远程武器立即隐藏。
- **服务端**：
  - 校验 `playerId` 是真人、手持确实是对应自定义武器。
  - 按武器表算 `chargeTick`/满蓄力时间与伤害倍率；再 `SpawnItemToPlayerInv`/`ShootArrow` 等引擎接口发射箭矢。
  - 三发弓走 `_ShootTriple` 分支，同样在成功发射后播放 `random.bow`。
  - 所有伤害、附魔效果、耐久消耗、音效请求都由服务端发。

### 弩拉满换 `_charged` 物品

- 拉弦满后把本体 ID 替换成 `_charged` 物品（`CROSSBOW_CHARGED_OF[body]`）。
- `charged` 状态下一次“按下使用”是发射；上弦瞬间同步物品可能引发一次连锁 `StartUsing`，客户端要用 `mLastReleaseAt` 的 0.25s 保护期忽略假按压，否则“一上弦就自动射”。
- 发射后服务端返还本体弩或按耐久决定是否损坏。

### 三发弓 / 蓄力手感

- 三发弓 ID 是 `triple_bow:bow`；在服务端发射逻辑里要确保走与普通弓同一套音效与冷却。
- 倍率/蓄力时间集中在 `enchantCommon.METAL_BOWS`、`CROSSBOWS` 或 `BOWS` 表里，别散落在客户端和服务端两份硬编码。

## 3. 手持模型与动作（attachable）

### attachable 结构

```json
{
  "format_version": "1.10.0",
  "minecraft:attachable": {
    "description": {
      "identifier": "metal_bow:iron_bow",
      "materials": {"default": "entity_alphatest", "enchanted": "entity_alphatest_glint"},
      "textures": {
        "default": "textures/items/iron_bow",
        "pulling_0": "textures/items/iron_bow_pulling_0",
        "pulling_1": "textures/items/iron_bow_pulling_1",
        "pulling_2": "textures/items/iron_bow_pulling_2",
        "enchanted": "textures/misc/enchanted_item_glint"
      },
      "geometry": {
        "default": "geometry.held_bow_standby",
        "pulling_0": "geometry.held_bow_pulling_0",
        "pulling_1": "geometry.held_bow_pulling_1",
        "pulling_2": "geometry.held_bow_pulling_2"
      },
      "animations": {"wield": "animation.held_bow.wield", "pull": "animation.held_bow.wield_first_person_pull"},
      "scripts": {"animate": ["wield", {"pull": "query.mod.be_bow_using > 0.0"}]},
      "render_controllers": ["controller.render.held_bow_frames"]
    }
  }
}
```

### 玩家第三人称拉弓/举弩动画注入

原版 `root` 控制器只在手持 `minecraft:bow` / `minecraft:crossbow` 时播放拉弓/举弩动画；自定义武器名不是 `bow`/`crossbow`，所以需要脚本注入。参考 `heldRenderClientSystem.py`：

1. 给玩家创建自定义 Molang 变量：
   `CreateQueryVariable(playerId).Register("query.mod.be_bow_using", 0.0)` 等，先 `Register` 再 `Set`。
2. 在每帧/定时器更新 `mUsing`、`mHeld` 状态，写入变量值（`VAR_BOW`、`VAR_XBOW`、`VAR_HOLD`、`VAR_FRAME`）。
3. 等真正进入世界（`GetLocalPlayerId()` 返回正常 ID；初始化阶段的 `-4294967295` 是占位）再注入。
4. 用 `CreateActorRender(playerId)`：
   - 先 `AddPlayerAnimation(animKey, "animation.xxx")` 登记关键帧动画。
   - 再 `AddPlayerAnimationIntoState("root", "third_person", animKey, cond)`；若失败再试完整控制器名 `"controller.animation.player.root"`。
   - 最后 `RebuildPlayerRender()`。
5. **只注入 root/third_person 状态，不要同时 `AddPlayerScriptAnimate`**，否则同一段手臂动画叠加两遍会扭曲。
6. `Update` / `OnScriptTick` 在客户端系统不一定稳定触发；用 `CreateGame(levelId).AddRepeatedTimer(0.05, ...)` 兜底。
7. 条件字符串示例：`"query.mod.be_bow_using > 0.0 && !variable.is_first_person"`；原版动画名可从资源包 `animations/player_editor_4d.animation.json` 与官方示例找。

### 手持模型常见坑

- 几何体尺寸单位与 Blockbench 导出一致，不要随手放大到 16 倍；第一人称和第三人称使用不同 offset/rotation 调整。
- `render_controllers` 里按 `query.mod.be_bow_frame` 选 `pulling_0/1/2` 贴图时，资源包 `textures/item_texture.json` 也要注册对应的帧贴图；否则显示紫黑块。
- 切换第一/第三人称或换手持物品后若模型残留，先确认状态变量已归零，再检查 `RebuildPlayerRender()` 是否在切换后调用。

## 4. 二段跳：照抄“更多饰品”腾云之靴

不要自己调参或发明客户端 `SetMotion` 方案。参考 `doubleJumpSystem.py`（完整 106 行）与“更多饰品”的 `CLOUD_BOOTS_JUMP_VELOCITY = 0.48`：

- **客户端**：判定“角色在空中、这次跳跃还没用掉、离地时间够、请求间隔够”，只 `NotifyToServer(DOUBLE_JUMP_EVENT, {"playerId": ...})`。
- **服务端**：
  1. 校验玩家在线。
  2. 校验脚部装备 `modEnchantData` 含 `doublejump:double_jump`。
  3. 0.2s 冷却。
  4. 读取 `CreateActorMotion(playerId).GetMotion()`，保留水平 `vx/vz`，调用 `SetPlayerMotion((vx, 0.48, vz))`。
  5. 异常回退 `SetMotion((0.0, 0.48, 0.0))`。

**踩过的坑**：

- 服务端直接固定设 0.42 或 0.32 会“顶头/手感怪”；必须和“更多饰品”一模一样读取当前水平速度再写 0.48。
- 客户端本地 `ActorMotion.SetMotion(0.42)` 会被服务端同步覆盖，表现不稳定。
- 客户端不能读 `GetEntityItem` 判断靴子（客户端 API 不可用），判定放服务端。
- 客户端 `OnJumpButtonPressed` 的冷却/离地阈值太严会导致“二段跳不了了”；请求间隔保持 0.12~0.2s，服务端 0.2s 冷却防刷。

## 5. 自绘准星与 HUD

- 准星是独立 UI：`resource_pack/ui/crosshair_hud.json`，客户端 `CreateUI(MOD_NAME, CROSSHAIR_UI_KEY, ...)` 创建。
- 是否显示由 `mCrosshairOn` 单一状态控制；不要在 `_BeginUse` 直接 `SetVisible(True)` 而不改状态，否则松手后 Tick 认为状态没变不会隐藏 → “射完弓箭后准星一直出现”。
- 封装 `_ApplyCrosshair(on)` 统一设置标记 + UI 可见性；松手/短击/切换物品立即调用。
- 伤害数字 HUD 同理，服务端 `NotifyToClient` 发伤害与位置，客户端只渲染；不要每次攻击都打印日志刷屏。

## 6. 原版音效

- 客户端播放接口：`clientApi.GetEngineCompFactory().CreateCustomAudio(clientApi.GetLevelId()).PlayCustomMusic(sound, (0, 0, 0), 1.0, 1.0, False, entityId)`。
- 服务端不要直接播，发事件 `SOUND_EVENT` 给对应客户端，载荷 `{"sound": sound, "entityId": playerId}`。
- 常用原版音效 ID：
  - 弓射击：`random.bow`（三发弓也走这个分支）
  - 附魔台完成：`block.enchanting_table.use`
- 弩目前参考实现未加音效；要加先查对应原版音效 ID 并实机验证。
- 若自己带 `.ogg` 音频：平台要求 `.ogg` 且码率 ≤128kbps，否则可能报错误码 33。

## 7. 参考文件

- 物品/配方/attachable：`assets/reference_mod/.../netease_items_beh/`、`netease_items_res/`、`netease_recipes/`、`attachables/`
- 发射逻辑：`weaponServerSystem.py`
- 客户端输入/准星/音效：`enchantClientSystem.py`
- 手持与玩家动画：`heldRenderClientSystem.py`
- 二段跳：`doubleJumpSystem.py`
- 动作/渲染定义：`animations/held_weapons.animation.json`、`render_controllers/held_weapons.render_controllers.json`