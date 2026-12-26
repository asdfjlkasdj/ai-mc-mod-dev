# -*- coding: utf-8 -*-
"""经验大丰收（harvest:xp_harvest）普通附魔服务端逻辑

- 最高 III 级，只能附在镐子上
- 挖掘会掉落经验的矿石时，额外获得 基础经验 × 20% × 等级 的经验
- 与「幸运一直挖」（luckymine:lucky_mine）冲突；与原版精准采集不叠加
- 引擎没有直接修改方块掉落经验的事件，这里在方块被挖掉后按基础经验补发专属经验球
- 用小数累加器记录不足 1 点的部分，保证长期收益精确等于 20% × 等级
"""
import math
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

ENCHANT_ID = "harvest:xp_harvest"
LUCKY_ID = "luckymine:lucky_mine"
PRECISION_ENCHANT_ID = 16   # 原版精准采集
XP_RATE_PER_LEVEL = 0.20
DROP_DELAY = 0.05

# 方块短名 -> (最小基础经验, 最大基础经验)
BLOCK_XP = {
    "coal_ore": (0, 2), "deepslate_coal_ore": (0, 2),
    "diamond_ore": (3, 7), "deepslate_diamond_ore": (3, 7),
    "emerald_ore": (3, 7), "deepslate_emerald_ore": (3, 7),
    "lapis_ore": (2, 5), "deepslate_lapis_ore": (2, 5),
    "redstone_ore": (1, 5), "deepslate_redstone_ore": (1, 5),
    "lit_redstone_ore": (1, 5), "lit_deepslate_redstone_ore": (1, 5),
    "nether_quartz_ore": (2, 5), "quartz_ore": (2, 5),
    "nether_gold_ore": (0, 1),
    "spawner": (15, 43), "mob_spawner": (15, 43),
}


class XpHarvestServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(XpHarvestServerSystem, self).__init__(namespace, systemName)
        print("===XpHarvest=== 经验大丰收服务端系统加载成功")
        self.mPending = []      # [(due_time, dim, pos, blockName, playerId, lv, base)]
        self.mAccum = {}        # playerId -> 未满 1 点的小数经验
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ServerPlayerTryDestroyBlockEvent",
                            self, self.OnTryDestroyBlock)
        self.ListenForEvent(ns, sn, "PlayerLeaveServerEvent",
                            self, self.OnPlayerLeave)

    # ------------------------------------------------------------------ 工具
    def _ShortName(self, name):
        if not name:
            return ""
        raw = str(name).lower()
        return raw.split(":", 1)[1] if ":" in raw else raw

    def _BlockXpRange(self, blockName):
        return BLOCK_XP.get(self._ShortName(blockName))

    def _ModLevel(self, itemDict, enchId):
        if not isinstance(itemDict, dict):
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == enchId:
                    return max(0, int(entry[1]))
            except Exception:
                continue
        return 0

    def _NativeLevel(self, itemDict, enchId):
        if not isinstance(itemDict, dict):
            return 0
        for entry in itemDict.get("enchantData") or []:
            try:
                if int(entry[0]) == int(enchId):
                    return max(0, int(entry[1]))
            except Exception:
                continue
        return 0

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

    def _OnlinePlayers(self):
        try:
            return [str(p) for p in (serverApi.GetPlayerList() or [])]
        except Exception:
            return []

    # ------------------------------------------------------------------ 事件
    def OnPlayerLeave(self, args):
        pid = None
        if isinstance(args, dict):
            pid = args.get("playerId") or args.get("id")
        elif args is not None:
            pid = args
        if pid is not None:
            self.mAccum.pop(str(pid), None)

    def OnTryDestroyBlock(self, args):
        if not isinstance(args, dict):
            return
        if args.get("cancel"):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        playerId = str(playerId)
        blockName = args.get("fullName") or args.get("blockName") or ""
        xpRange = self._BlockXpRange(blockName)
        if not xpRange:
            return
        item = self._GetHandItem(playerId)
        if not item:
            return
        toolName = self._ShortName(item.get("newItemName") or item.get("itemName") or "")
        if not toolName.endswith("_pickaxe"):
            return
        lv = self._ModLevel(item, ENCHANT_ID)
        if lv <= 0:
            return
        # 冲突兜底：同时带幸运一直挖时不触发；精准采集挖矿不给经验
        if self._ModLevel(item, LUCKY_ID) > 0:
            return
        if self._NativeLevel(item, PRECISION_ENCHANT_ID) > 0:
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
        try:
            base = random.randint(int(xpRange[0]), int(xpRange[1]))
        except Exception:
            base = int(xpRange[1])
        if base <= 0:
            return
        self.mPending.append((time.time() + DROP_DELAY, dim, pos,
                              str(blockName), playerId, lv, base))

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
            blockComp = None
        online = self._OnlinePlayers()

        for _due, dim, pos, blockName, playerId, lv, base in due:
            if online and playerId not in online:
                continue
            # 确认方块确实已经被挖掉，避免取消挖掘也补经验
            if blockComp is not None:
                try:
                    cur = blockComp.GetBlockNew(pos, dim)
                except Exception:
                    cur = None
                if isinstance(cur, dict):
                    curName = cur.get("name") or ""
                    if curName == blockName:
                        continue
            gain = float(base) * XP_RATE_PER_LEVEL * float(lv)
            acc = float(self.mAccum.get(playerId, 0.0)) + gain
            extra = int(math.floor(acc + 1e-9))
            self.mAccum[playerId] = acc - float(extra)
            if extra <= 0:
                continue
            spawnPos = (pos[0] + 0.5, pos[1] + 0.5, pos[2] + 0.5)
            ok = False
            try:
                expComp = compFactory.CreateExp(playerId)
                ok = bool(expComp.CreateExperienceOrb(extra, spawnPos, True))
            except Exception as e:
                print("===XpHarvest=== 生成额外经验球异常: %s" % (e,))
            print("===XpHarvest=== %s 挖掉 %s，基础经验=%d 等级=%d 额外经验=%d ok=%s"
                  % (playerId, blockName, base, lv, extra, ok))