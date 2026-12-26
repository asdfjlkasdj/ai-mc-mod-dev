# 02 自定义附魔系统

## 1. 一个自定义附魔需要的 5 个落点

| 位置 | 作用 |
| --- | --- |
| `behavior_pack/netease_enchants/<name>.json` | 注册行为包侧的附魔 |
| `resource_pack/netease_enchants/<name>.json` | 资源包侧客户端注册（与行为包一致） |
| `resource_pack/texts/zh_CN.lang` | 附魔名 + 颜色（装备/武器 Tooltip 直接读这里） |
| `Script_xxx/xxxCommon.py` 的 `ENCHANTS` 与 `ENCHANT_RANK_HEX` | 脚本里的图标、等级、介绍、附魔书 customTips 文案 |
| 一个或多个 ServerSystem | 实际玩法效果（监听事件、判定 `modEnchantData`） |

## 2. 附魔注册 JSON 模板

参考实现：`assets/reference_mod/behavior_pack_l2I3h3qP/netease_enchants/double_jump.json`

```json
{
    "netease:enchant": {
        "identifier": "doublejump:double_jump",
        "description": "enchantment.doublejump.double_jump",
        "primary_slots": ["armor_feet"],
        "cost": [5],
        "frequency": "uncommon",
        "is_treasure_only": false,
        "is_discoverable": true,
        "is_lootable": true,
        "is_curse": false,
        "max_level": 1
    }
}
```

要点：

- `identifier` 用 `命名空间:名字`，全局唯一；单级附魔 `max_level: 1`。
- `description` 是本地化 key，必须是 `enchantment.<ns>.<name>`，与 `zh_CN.lang` 对应。
- `primary_slots` 决定能附在什么装备上：靴子 `armor_feet`、头盔 `armor_head`、胸甲 `armor_chest`、护腿 `armor_legs`；弓 `bow`、弩 `crossbow`、剑/斧/锄等按平台可附槽位写。参考模组里 65 条按部位记录就是同一种附魔可能出现在多个槽位。
- `is_treasure_only`: 是否宝藏附魔；`is_curse`: 是否诅咒；`is_lootable`/`is_discoverable` 决定战利品与附魔台可见性。
- 行为包和资源包两份 JSON 保持相同，避免客户端不认。

## 3. 名称颜色：两套链路都要改

### 装备/武器 Tooltip 名称颜色 → 改 `zh_CN.lang`

```text
enchantment.quickdraw.quick_draw=§6快速拉弓
enchantment.quickdraw.bow_power=§f力量
enchantment.endure.brittle=§c易损
enchantment.doublejump.double_jump=§f二段跳
enchantment.disposable.disposable=§f一次性用品
```

- 普通：`§f` 白色
- 宝藏：`§6` 金色
- 诅咒：`§c` 红色

**踩过的坑**：只在 `enchantCommon.py` 把 `ENCHANT_RANK_HEX["common"]` 改成 `§f`，附魔书上的字变白了，但装备/弓弩 Tooltip 的附魔名仍读 `zh_CN.lang`，还是蓝紫色 `§9`。必须同时改 lang 和代码常量。

### 附魔书 Tooltip（`customTips`）→ 代码生成

`enchantCommon.build_book_tips(itemDict)` 读取 `itemDict["modEnchantData"]` 与 `enchantData`，用 `ENCHANT_RANK_HEX` 拼出：

```text
§f二段跳 I
§7靴子
§7在空中可以再跳一次
```

`apply_book_tips(itemDict)` 在发附魔书时立刻写 `customTips`，避免必须移动物品才刷新。

### 图鉴/UI 颜色 → `guideCommon.RANK_COLOR`

`RANK_COLOR` 使用 RGBA 浮点（宝藏 `(1.0,0.84,0.42,1.0)`、普通白色、诅咒红）。和 lang 的 `§` 色码不是一套，三处要人工保持一致。

## 4. 新增一个附魔的步骤

1. **定 ID / 槽位 / 等级 / 稀有度**，写入 `ENCHANTS` 列表：

```python
{"id": "doublejump:double_jump", "name": u"二段跳", "levels": u"I",
 "rank": "common", "where": u"靴子",
 "desc": u"在空中可以再跳一次"}
```

2. **复制两份 JSON** 到行为包和资源包 `netease_enchants/`，改 `identifier`、`description`、`primary_slots`、`max_level`、`is_treasure_only`、`is_curse`。
3. **加 lang 行**：`enchantment.<ns>.<name>=§f<中文名>`（普通白/宝藏金/诅咒红）。
4. **实现服务端系统**：在 `modMain.py` 的 `OnServerInit` 注册；用事件判断玩家、物品/装备是否带此附魔。
5. **补画面/交互**：客户端按键上报、粒子、HUD、音效等。
6. **刷新 Tooltip**：新增附魔若走附魔书路线，确认 `build_book_tips` 的 `ENCHANTS` 数据能查到；若走装备路线，确认 lang 正确；若物品 `customTips` 被旧缓存覆盖，重启或通过 `ChangePlayerItemTipsAndExtraId` 重新写入。
7. **测试清单**：创造模式获取附魔书 → 看 Tooltip 名字颜色/等级/位置/介绍 → 给装备附魔 → 看装备 Tooltip → 触发效果 → 联机/重进世界仍有效。

## 5. 如何判定物品带了某附魔

参考 `doubleJumpSystem.py` 的 `_HasDoubleJumpBoots`：

```python
item = compFactory.CreateItem(playerId).GetEntityItem(
    enum.ItemPosType.ARMOR, enum.ArmorSlotType.FOOT, True)
for entry in item.get("modEnchantData") or []:
    if isinstance(entry, dict):
        if entry.get("id") == ENCHANT_ID and int(entry.get("level", 1)) > 0:
            return True
    elif entry and entry[0] == ENCHANT_ID and int(entry[1]) > 0:
        return True
```

注意：

- 服务端读装备用 `GetEntityItem(ARMOR, FOOT, True)`；读背包用 `GetPlayerItem(ItemPosType.INVENTORY, slot, True)`；不同事件给的数据结构可能不同。
- `modEnchantData` 可能是列表套 dict（`{"id": ..., "level": ...}`）或列表套 tuple/list（`(id, level)`），两种都兼容最稳。
- 附魔名颜色/图标/名称都在资源包；脚本只认 ID。

## 6. 附魔书生成与 `customTips`

- 生成附魔书：给 `minecraft:enchanted_book` 设置 `modEnchantData`，调用 `common.apply_book_tips(itemDict)` 写入完整 `customTips`，再作为 `newItemName` 返回/掉落。
- 给自定义武器生成时，武器固定提示可用 `common.build_weapon_tips()`，返回 `u"§9武器%enchanting%"`，让引擎接附魔名（只显示名字）。
- 物品提示刷新：`enchantTipsSystem.py` 监听 `InventoryItemChangedServerEvent`、`ActorAcquiredItemServerEvent`、`OnCarriedNewItemChangedServerEvent`、`PlayerInventoryOpenScriptServerEvent`，延迟 0.08s 用 `ChangePlayerItemTipsAndExtraId` 只更新 tips，不改物品数据。
- 附魔书被洗掉自定义附魔后，要清掉旧的 `customTips`（返回 `u""`），否则会残留介绍。
- 提示里的中文在 Python 2 `print` 前要 `.encode("utf-8")`，否则日志本身会抛 `UnicodeDecodeError`。

## 7. 附魔台 / 附魔强度相关坑

- 原版附魔台对自定义附魔的等级计算、战利品池、附魔书产出，与 `is_treasure_only`、`cost`、`frequency`、槽位有关。修改附魔台概率/等级时，先实际用 `/enchant` 或台子测试不同书架数量（0/15 书架）。
- 高阶附魔台（`mymod:high_enchanting_table`）是自定义方块 + 服务端状态记录：放书/放装备、点打火石、2 秒后结算、扣经验、失败退经验。参考 `tableItemServerSystem.py` 与 `badEnd`/冷却保护；不要在客户端直接改物品。
- 附魔台完成音效用原版 `block.enchanting_table.use`，由服务端 `NotifyToClient` 通知客户端用 `PlayCustomMusic` 播放（见 `03-weapons-items-actions.md` 音效章节）。
- 洗附魔/砂轮/铁砧等可能清掉 `modEnchantData`，需要监听物品变化重新计算 tips；测试时务必用“洗掉自定义附魔后的书”验证不会残留旧提示。

## 8. 参考文件

- 数据结构与 30 个附魔定义：`assets/reference_mod/behavior_pack_l2I3h3qP/Script_BetterEnchant/enchantCommon.py`
- 提示刷新：`.../enchantTipsSystem.py`
- 图鉴文案：`.../guideCommon.py`
- 一个最小实现：`.../doubleJumpSystem.py`
- 附魔 JSON 样例：`.../netease_enchants/*.json`（行为包与资源包各一套）
- 名称与颜色：`assets/reference_mod/resource_pack_7UflXWBp/texts/zh_CN.lang`