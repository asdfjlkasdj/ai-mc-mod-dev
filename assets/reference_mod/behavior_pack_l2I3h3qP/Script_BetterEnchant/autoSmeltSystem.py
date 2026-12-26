# -*- coding: utf-8 -*-
"""自动冶炼（autosmelt:auto_smelt）服务端逻辑

- 普通附魔，单级（最高 I 级），只能附在镐子 / 斧子上（JSON primary_slots: ["axe", "pickaxe"]）
- 镐子：挖矿石时直接掉冶炼产物（铁/金/铜矿 -> 锭，远古残骸 -> 下界合金碎片，
        下界金矿 -> 金锭）；按原版熔炉配方自动冶炼其他镐类方块：
        圆石（原石）-> 石头、石头 -> 平滑石头、砂岩 -> 平滑砂岩、红砂岩 -> 平滑红砂岩、
        石英块 -> 平滑石英、玄武岩 -> 平滑玄武岩；不可冶炼的方块照常掉落
- 时运生效：先按原版规则算出矿石本来掉几个（受时运加成），再等量换成金属锭/碎片
- 斧头：挖原木 / 木头（含去皮）直接掉木炭
- 与连锁采集可共存：连锁采集额外挖掉的方块也会按此规则一起冶炼
- 通过 ServerPlayerTryDestroyBlockEvent 的 spawnResources=False 取消原版掉落，再自己发冶炼产物
"""
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

ENCHANT_ID = "autosmelt:auto_smelt"
NATIVE_SILK_TOUCH = 16
NATIVE_FORTUNE = 18
DROP_DELAY = 0.05

# 受时运影响掉落数量的矿石（先按原版掉几个，再等量换成金属锭）
FORTUNE_ORES = set([
    "coal_ore", "deepslate_coal_ore",
    "iron_ore", "deepslate_iron_ore",
    "copper_ore", "deepslate_copper_ore",
    "gold_ore", "deepslate_gold_ore",
    "redstone_ore", "deepslate_redstone_ore",
    "emerald_ore", "deepslate_emerald_ore",
    "lapis_ore", "deepslate_lapis_ore",
    "diamond_ore", "deepslate_diamond_ore",
    "quartz_ore",
])

# 方块短名 -> (冶炼产物, 最少数量, 最多数量)
SMELT_ORES = {
    "iron_ore": ("minecraft:iron_ingot", 1, 1),
    "deepslate_iron_ore": ("minecraft:iron_ingot", 1, 1),
    "gold_ore": ("minecraft:gold_ingot", 1, 1),
    "deepslate_gold_ore": ("minecraft:gold_ingot", 1, 1),
    "nether_gold_ore": ("minecraft:gold_ingot", 1, 1),
    "copper_ore": ("minecraft:copper_ingot", 2, 5),
    "deepslate_copper_ore": ("minecraft:copper_ingot", 2, 5),
    "ancient_debris": ("minecraft:netherite_scrap", 1, 1),
    # 圆石（原石）-> 石头，石头 -> 平滑石头，以及其他可熔炼的镐类方块
    "cobblestone": ("minecraft:stone", 1, 1),
    "stone": ("minecraft:smooth_stone", 1, 1),
    "sandstone": ("minecraft:smooth_sandstone", 1, 1),
    "red_sandstone": ("minecraft:smooth_red_sandstone", 1, 1),
    "quartz_block": ("minecraft:smooth_quartz", 1, 1),
    "basalt": ("minecraft:smooth_basalt", 1, 1),
}


class AutoSmeltServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(AutoSmeltServerSystem, self).__init__(namespace, systemName)
        print("===AutoSmelt=== 自动冶炼服务端系统加载成功")
        self.mPending = []      # [(due_time, dim, pos, itemName, count)]
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ServerPlayerTryDestroyBlockEvent",
            self,
            self.OnTryDestroyBlock
        )

    # ------------------------------------------------------------------ 工具
    def _Short(self, name):
        return (name or "").split(":", 1)[-1]

    def _BlockCategory(self, blockName):
        if not blockName:
            return ""
        short = self._Short(blockName)
        if short.endswith("_ore") or short == "ancient_debris":
            return "ore"
        if short.endswith("_log") or short.endswith("_wood"):
            return "log"
        return ""

    def _ModLevel(self, itemDict):
        if not itemDict:
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == ENCHANT_ID:
                    return int(entry[1]) or 1
            except Exception:
                continue
        return 0

    def _NativeLevel(self, itemDict, enchId):
        if not itemDict:
            return 0
        for entry in itemDict.get("enchantData") or []:
            try:
                if int(entry[0]) == enchId:
                    return int(entry[1]) or 0
            except Exception:
                continue
        return 0

    def _FortuneMultiplier(self, fortune):
        """原版矿石时运倍率：1 + max(0, random(0..fortune+1)-1)"""
        if fortune <= 0:
            return 1
        roll = random.randint(0, fortune + 1) - 1
        if roll < 0:
            roll = 0
        return roll + 1

    def _GetHandItem(self, playerId):
        try:
            comp = compFactory.CreateItem(playerId)
        except Exception:
            return None
        carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
        try:
            item = comp.GetEntityItem(carried, 0, True)
            if item:
                return item
        except Exception:
            pass
        try:
            return comp.GetPlayerItem(carried, 0, True)
        except Exception:
            return None

    def _SmeltResult(self, blockName, toolShort):
        """返回 (产物名, 最少数量, 最多数量)；不该自动冶炼则返回 None"""
        short = self._Short(blockName)
        category = self._BlockCategory(blockName)
        if category == "ore":
            if not toolShort.endswith("_pickaxe"):
                return None
            return SMELT_ORES.get(short)
        if category == "log":
            if not toolShort.endswith("_axe"):
                return None
            return ("minecraft:charcoal", 1, 1)
        # 其他镐类方块：按原版熔炉配方自动冶炼（圆石->石头、石头->平滑石头等）
        if toolShort.endswith("_pickaxe"):
            return SMELT_ORES.get(short)
        return None

    # ------------------------------------------------------------------ 事件
    def OnTryDestroyBlock(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        blockName = args.get("fullName") or args.get("blockName") or ""
        item = self._GetHandItem(playerId)
        if not item:
            return
        if self._ModLevel(item) <= 0:
            return
        toolName = item.get("newItemName") or item.get("itemName") or ""
        toolShort = self._Short(toolName)
        result = self._SmeltResult(blockName, toolShort)
        if not result:
            return
        try:
            pos = (int(args.get("x")), int(args.get("y")), int(args.get("z")))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                dim = 0
        # 取消原版掉落物，改成掉冶炼产物（方块仍正常破坏、正常扣耐久）
        args["spawnResources"] = False
        itemName, mn, mx = result
        short = self._Short(blockName)
        count = random.randint(mn, mx) if mx > mn else mn
        # 先按原版矿石该掉几个（含时运），再等量换成金属锭/碎片
        if short in FORTUNE_ORES and toolShort.endswith("_pickaxe"):
            if self._NativeLevel(item, NATIVE_SILK_TOUCH) <= 0:
                fortune = self._NativeLevel(item, NATIVE_FORTUNE)
                if fortune > 0:
                    count *= self._FortuneMultiplier(fortune)
        self.mPending.append((time.time() + DROP_DELAY, dim, pos, itemName, count))
        print("===AutoSmelt=== %s 自动冶炼 %s -> %s x%d @ %s"
              % (playerId, blockName, itemName, count, pos))

    # ------------------------------------------------------------------ 主循环
    def Update(self):
        pending = getattr(self, "mPending", None)
        if not pending:
            return
        now = time.time()
        due = [e for e in pending if e[0] <= now]
        if not due:
            return
        self.mPending = [e for e in pending if e[0] > now]
        try:
            itemComp = compFactory.CreateItem(levelId)
        except Exception:
            return
        for _due, dim, pos, itemName, count in due:
            spawnPos = (pos[0] + 0.5, pos[1] + 0.5, pos[2] + 0.5)
            try:
                itemComp.SpawnItemToLevel({"newItemName": itemName,
                                           "newAuxValue": 0,
                                           "count": count}, dim, spawnPos)
            except Exception as e:
                print("===AutoSmelt=== 产物生成失败 %s: %s" % (itemName, e))