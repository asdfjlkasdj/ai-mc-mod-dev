# -*- coding: utf-8 -*-
"""幸运一直挖（luckymine:lucky_mine）服务端逻辑

- 普通附魔，单级（最高 I 级），只能附在镐子上（JSON primary_slots: ["pickaxe"]）
- 与连锁采集（chainmine:chain_mining）、经验大丰收（harvest:xp_harvest）、原版精准采集互斥
- 用带此附魔的镐子挖掘矿石时：
  - 10% 概率触发持续刷新状态；
  - 触发后 5 秒持续刷新窗口与 5 秒冷却同时开始倒数：
    这 5 秒内只有触发时的那一块矿石被挖掉后会立刻原地重新生成（可以反复挖这一块）；
    其他矿石在冷却期间不触发；5 秒到点后刷新和冷却一起结束，再挖矿重新判定概率
"""
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

ENCHANT_ID = "luckymine:lucky_mine"
CHAIN_ID = "chainmine:chain_mining"
HARVEST_ID = "harvest:xp_harvest"
PRECISION_ENCHANT_ID = 16   # 原版精准采集
TRIGGER_CHANCE = 0.10       # 10% 触发概率
RESPAWN_DELAY = 0.05        # 挖掉后立刻重生（下一帧处理，避免和原方块破碎同帧冲突）
ACTIVE_TIME = 5.0           # 触发后持续 5 秒：期间挖矿一直立刻刷新
COOLDOWN = 5.0              # 触发后冷却 5 秒（和持续刷新同时开始倒数、同时结束）


class LuckyMineServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(LuckyMineServerSystem, self).__init__(namespace, systemName)
        print("===LuckyMine=== 幸运一直挖服务端系统加载成功")
        self.mActive = {}       # playerId -> (刷新结束时间, dim, 触发的矿石坐标)
        self.mCooldown = {}     # playerId -> 冷却结束时间（和持续刷新同时从触发时刻倒数 5 秒）
        self.mPending = []      # [(due_time, dim, pos, blockName, aux)]
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ServerPlayerTryDestroyBlockEvent",
                            self, self.OnTryDestroyBlock)
        self.ListenForEvent(ns, sn, "CraftItemOutputChangeServerEvent",
                            self, self.OnCraftOutput)

    # ------------------------------------------------------------------ 工具
    def _BlockCategory(self, blockName):
        if not blockName:
            return ""
        short = blockName.split(":", 1)[-1]
        if short.endswith("_ore") or short == "ancient_debris":
            return "ore"
        return ""

    def _ModLevel(self, itemDict, enchId):
        if not itemDict:
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == enchId:
                    return int(entry[1]) or 1
            except Exception:
                continue
        return 0

    def _NativeLevel(self, itemDict, enchId):
        if not itemDict:
            return 0
        for entry in itemDict.get("enchantData") or []:
            try:
                if int(entry[0]) == int(enchId):
                    return int(entry[1]) or 1
            except Exception:
                continue
        return 0

    def _HasConflict(self, itemDict):
        if self._ModLevel(itemDict, CHAIN_ID) > 0:
            return CHAIN_ID
        if self._ModLevel(itemDict, HARVEST_ID) > 0:
            return HARVEST_ID
        if self._NativeLevel(itemDict, PRECISION_ENCHANT_ID) > 0:
            return "precision"
        return ""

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

    def _Tip(self, playerId, text):
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

    # ------------------------------------------------------------------ 互斥拦截
    def OnCraftOutput(self, args):
        """同一把镐子上不允许同时存在幸运一直挖和连锁采集 / 精准采集"""
        if not isinstance(args, dict):
            return
        itemDict = args.get("itemDict") or {}
        if not itemDict:
            return
        if self._ModLevel(itemDict, ENCHANT_ID) <= 0:
            return
        conflict = self._HasConflict(itemDict)
        if not conflict:
            return
        args["cancel"] = True
        if conflict == "precision":
            print("===LuckyMine=== 拦截幸运一直挖与精准采集冲突的产出物品")
            self._Tip(args.get("playerId"), u"§c幸运一直挖与精准采集不能共存")
        elif conflict == HARVEST_ID:
            print("===LuckyMine=== 拦截幸运一直挖与经验大丰收冲突的产出物品")
            self._Tip(args.get("playerId"), u"§c幸运一直挖与经验大丰收不能共存")
        else:
            print("===LuckyMine=== 拦截幸运一直挖与连锁采集冲突的产出物品")
            self._Tip(args.get("playerId"), u"§c幸运一直挖与连锁采集不能共存")

    # ------------------------------------------------------------------ 事件
    def OnTryDestroyBlock(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        blockName = args.get("fullName") or args.get("blockName") or ""
        if self._BlockCategory(blockName) != "ore":
            return
        item = self._GetHandItem(playerId)
        if not item:
            return
        toolName = item.get("newItemName") or item.get("itemName") or ""
        if not toolName.split(":", 1)[-1].endswith("_pickaxe"):
            return
        if self._ModLevel(item, ENCHANT_ID) <= 0:
            return
        # 冲突兜底：如果物品同时带着连锁采集或精准采集，不触发幸运一直挖
        if self._HasConflict(item):
            return
        now = time.time()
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
        active = self.mActive.get(playerId)
        activeEnd = active[0] if active else 0.0
        if now < activeEnd:
            # 持续刷新/冷却期间：只有触发的那一块矿石允许继续秒刷新，其他矿石不触发
            if active[1] != dim or active[2] != pos:
                print("===LuckyMine=== 冷却中(还剩%.1fs)，只有触发的那块矿会刷新，其他矿不触发"
                      % (activeEnd - now))
                return
        elif now < self.mCooldown.get(playerId, 0.0):
            print("===LuckyMine=== 冷却中，还剩 %.1f 秒" % (self.mCooldown[playerId] - now))
            return
        # 记下原矿石的名字和 aux，稍后原样放回
        info = None
        try:
            info = compFactory.CreateBlockInfo(levelId).GetBlockNew(pos, dim)
        except Exception:
            info = None
        name = (info.get("name") if isinstance(info, dict) else None) or blockName
        try:
            aux = int(info.get("aux", 0)) if isinstance(info, dict) else 0
        except Exception:
            aux = 0
        if self._BlockCategory(name) != "ore":
            return
        if now < activeEnd:
            # 挖的是触发时那块矿石：立刻原地放回
            self.mPending.append((now + RESPAWN_DELAY, dim, pos, name, aux))
            print("===LuckyMine=== %s 持续刷新中(还剩%.1fs)：%s @ %s"
                  % (playerId, activeEnd - now, name, pos))
            return
        if random.random() >= TRIGGER_CHANCE:
            return
        # 首次触发：记录这块矿石，5 秒持续刷新和 5 秒冷却同时开始倒数
        self.mActive[playerId] = (now + ACTIVE_TIME, dim, pos)
        self.mCooldown[playerId] = now + COOLDOWN
        self.mPending.append((now + RESPAWN_DELAY, dim, pos, name, aux))
        self._Tip(playerId, u"§6幸运一直挖触发！5 秒内这块矿石会持续原地刷新")
        print("===LuckyMine=== %s 触发幸运一直挖：%s @ %s，5 秒持续刷新开始"
              % (playerId, name, pos))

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
        for _due, dim, pos, name, aux in due:
            try:
                cur = blockComp.GetBlockNew(pos, dim)
            except Exception:
                cur = None
            if not isinstance(cur, dict):
                continue
            curName = cur.get("name") or ""
            if curName == name:
                continue           # 触发时矿石还没碎掉就不管了，冷却照常倒数
            if curName != "minecraft:air":
                print("===LuckyMine=== 重生位置被占用(%s)，跳过 %s @ %s"
                      % (curName, name, pos))
                continue
            try:
                ok = blockComp.SetBlockNew(pos, {"name": name, "aux": aux}, 0, dim)
            except Exception as e:
                print("===LuckyMine=== 矿石重生失败 %s @ %s: %s" % (name, pos, e))
                continue
            if ok is False:
                continue
            print("===LuckyMine=== 矿石 %s 已在原位置重生 @ %s" % (name, pos))