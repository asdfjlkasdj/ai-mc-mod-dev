# -*- coding: utf-8 -*-
"""连锁采集（chainmine:chain_mining）服务端逻辑

- 普通附魔，最高 3 级，只能附在镐子 / 斧子上（JSON primary_slots: ["axe", "pickaxe"]）
- 镐子只连锁各种矿石，斧头只连锁各种原木
- 连锁总数 = 2 + 2 × 等级（含玩家亲手挖掉的那一块）：
  Lv1 = 4 块（额外 3 块），Lv2 = 6 块（额外 5 块），Lv3 = 8 块（额外 7 块）
- 额外破坏的方块按原版掉落给玩家（时运/精准采集未额外放大，精准采集会掉方块本身）
- 若工具同时带有“自动冶炼”（autosmelt:auto_smelt），连锁挖掉的矿石/原木也会一起冶炼
"""
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

ENCHANT_ID = "chainmine:chain_mining"
AUTO_SMELT_ID = "autosmelt:auto_smelt"
NATIVE_SILK_TOUCH = 16
NATIVE_FORTUNE = 18
MAX_LEVEL = 3
DELAY = 0.12                       # 等玩家亲手挖的那一块先碎掉，再炸连锁

# 受时运影响掉落数量的矿石（先按原版掉几个，再等量换金属锭）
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

# 自动冶炼：方块短名 -> (冶炼产物, 最少数量, 最多数量)
SMELT_ORES = {
    "iron_ore": ("minecraft:iron_ingot", 1, 1),
    "deepslate_iron_ore": ("minecraft:iron_ingot", 1, 1),
    "gold_ore": ("minecraft:gold_ingot", 1, 1),
    "deepslate_gold_ore": ("minecraft:gold_ingot", 1, 1),
    "nether_gold_ore": ("minecraft:gold_ingot", 1, 1),
    "copper_ore": ("minecraft:copper_ingot", 2, 5),
    "deepslate_copper_ore": ("minecraft:copper_ingot", 2, 5),
    "ancient_debris": ("minecraft:netherite_scrap", 1, 1),
}

DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))

# 矿石 -> (掉落物, 最少数量, 最多数量)
ORE_DROPS = {
    "coal_ore": ("minecraft:coal", 1, 1),
    "deepslate_coal_ore": ("minecraft:coal", 1, 1),
    "iron_ore": ("minecraft:raw_iron", 1, 1),
    "deepslate_iron_ore": ("minecraft:raw_iron", 1, 1),
    "copper_ore": ("minecraft:raw_copper", 2, 5),
    "deepslate_copper_ore": ("minecraft:raw_copper", 2, 5),
    "gold_ore": ("minecraft:raw_gold", 1, 1),
    "deepslate_gold_ore": ("minecraft:raw_gold", 1, 1),
    "redstone_ore": ("minecraft:redstone", 4, 5),
    "deepslate_redstone_ore": ("minecraft:redstone", 4, 5),
    "emerald_ore": ("minecraft:emerald", 1, 1),
    "deepslate_emerald_ore": ("minecraft:emerald", 1, 1),
    "lapis_ore": ("minecraft:lapis_lazuli", 4, 9),
    "deepslate_lapis_ore": ("minecraft:lapis_lazuli", 4, 9),
    "diamond_ore": ("minecraft:diamond", 1, 1),
    "deepslate_diamond_ore": ("minecraft:diamond", 1, 1),
    "nether_gold_ore": ("minecraft:gold_nugget", 2, 6),
    "quartz_ore": ("minecraft:quartz", 1, 1),
    "ancient_debris": ("minecraft:ancient_debris", 1, 1),
}


class ChainMineServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(ChainMineServerSystem, self).__init__(namespace, systemName)
        print("===ChainMine=== 连锁采集服务端系统加载成功")
        self.mPending = []         # [(due_time, dim, [(pos, info)], silk, autoSmelt, fortune)]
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
    def _BlockCategory(self, blockName):
        if not blockName:
            return ""
        short = blockName.split(":", 1)[-1]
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

    def _HasNativeSilk(self, itemDict):
        return self._NativeLevel(itemDict, NATIVE_SILK_TOUCH) > 0

    def _FortuneMultiplier(self, fortune):
        if fortune <= 0:
            return 1
        roll = random.randint(0, fortune + 1) - 1
        if roll < 0:
            roll = 0
        return roll + 1

    def _HasAutoSmelt(self, itemDict):
        if not itemDict:
            return False
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == AUTO_SMELT_ID and (int(entry[1]) or 1) > 0:
                    return True
            except Exception:
                continue
        return False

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

    def _DropCount(self, short, mn, mx, fortune):
        count = random.randint(mn, mx) if mx > mn else mn
        if short in FORTUNE_ORES and fortune > 0:
            count *= self._FortuneMultiplier(fortune)
        return count

    def _DropBlock(self, dim, pos, blockInfo, silk, autoSmelt=False, fortune=0):
        blockName = blockInfo.get("name") or ""
        if not blockName:
            return
        short = blockName.split(":", 1)[-1]
        if short.endswith("_log") or short.endswith("_wood"):
            # 斧头带自动冶炼：连锁的原木直接掉木炭
            if autoSmelt:
                drops = [("minecraft:charcoal", 0, 1)]
            else:
                drops = [(blockName, 0, 1)]
        elif autoSmelt and SMELT_ORES.get(short):
            # 镐子带自动冶炼：先按原版矿石掉几个（含时运），再等量换成锭/碎片
            smelted = SMELT_ORES.get(short)
            drops = [(smelted[0], 0, self._DropCount(short, smelted[1], smelted[2], fortune))]
        elif silk:
            drops = [(blockName, 0, 1)]
        else:
            found = ORE_DROPS.get(short)
            if found:
                drops = [(found[0], 0, self._DropCount(short, found[1], found[2], fortune))]
            else:
                # 没收录的自定义矿石：直接掉方块本身，至少不丢东西
                drops = [(blockName, 0, 1)]
        try:
            itemComp = compFactory.CreateItem(levelId)
        except Exception:
            return
        spawnPos = (pos[0] + 0.5, pos[1] + 0.5, pos[2] + 0.5)
        for itemName, aux, count in drops:
            try:
                itemComp.SpawnItemToLevel({"newItemName": itemName,
                                           "newAuxValue": aux,
                                           "count": count}, dim, spawnPos)
            except Exception as e:
                print("===ChainMine=== 掉落生成失败 %s: %s" % (itemName, e))

    # ------------------------------------------------------------------ 事件
    def OnTryDestroyBlock(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        blockName = args.get("fullName") or args.get("blockName") or ""
        category = self._BlockCategory(blockName)
        if not category:
            return
        item = self._GetHandItem(playerId)
        if not item:
            return
        toolName = item.get("newItemName") or item.get("itemName") or ""
        shortTool = toolName.split(":", 1)[-1]
        if category == "ore" and not shortTool.endswith("_pickaxe"):
            return
        if category == "log" and not shortTool.endswith("_axe"):
            return
        lv = self._ModLevel(item)
        if lv <= 0:
            return
        lv = min(MAX_LEVEL, max(1, lv))
        extraLimit = 2 + 2 * lv - 1       # 总数 2+2x 含玩家挖的那一块
        try:
            origin = (int(args.get("x")), int(args.get("y")), int(args.get("z")))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                dim = 0
        try:
            blockComp = compFactory.CreateBlockInfo(levelId)
        except Exception:
            return

        # 从被挖方块出发 6 方向 BFS，只连锁同属“矿石/原木”的连通方块，按距离由近到远
        visited = set([origin])
        frontier = [origin]
        index = 0
        targets = []
        while index < len(frontier) and len(targets) < extraLimit:
            cur = frontier[index]
            index += 1
            for dx, dy, dz in DIRS:
                nb = (cur[0] + dx, cur[1] + dy, cur[2] + dz)
                if nb in visited:
                    continue
                visited.add(nb)
                try:
                    info = blockComp.GetBlockNew(nb, dim)
                except Exception:
                    continue
                if not isinstance(info, dict):
                    continue
                nbName = info.get("name") or ""
                if self._BlockCategory(nbName) != category:
                    continue
                targets.append((nb, info))
                frontier.append(nb)
                if len(targets) >= extraLimit:
                    break
        if not targets:
            return
        silk = self._HasNativeSilk(item)
        fortune = 0 if silk else self._NativeLevel(item, NATIVE_FORTUNE)
        self.mPending.append((time.time() + DELAY, dim, targets,
                              silk, self._HasAutoSmelt(item), fortune))
        print("===ChainMine=== %s Lv%d 触发连锁：%s，额外 %d 块（总共 %d 块）"
              % (playerId, lv, blockName, len(targets), len(targets) + 1))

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
            blockComp = compFactory.CreateBlockInfo(levelId)
        except Exception:
            return
        for _due, dim, targets, silk, autoSmelt, fortune in due:
            for pos, info in targets:
                try:
                    cur = blockComp.GetBlockNew(pos, dim)
                except Exception:
                    continue
                if not isinstance(cur, dict):
                    continue
                curName = cur.get("name") or ""
                if self._BlockCategory(curName) != self._BlockCategory(info.get("name") or ""):
                    continue
                try:
                    ok = blockComp.SetBlockNew(pos, {"name": "minecraft:air", "aux": 0}, 0, dim)
                except Exception:
                    continue
                if ok is False:
                    continue
                self._DropBlock(dim, pos, cur, silk, autoSmelt, fortune)