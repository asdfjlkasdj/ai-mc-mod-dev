# -*- coding: utf-8 -*-
"""高级保护（endure:advanced_protection）服务端逻辑

- 普通附魔，最高 3 级，可附在头盔 / 胸甲 / 护腿 / 靴子
- 与原版保护（EnchantType.Protection，ID 0）互斥：
  JSON incompatible + 高级附魔台双向拦截 + 铁砧/工作台产出兜底
- 自定义 EPF 突破原版 20 点 / 80% 上限：
  单件 EPF = 4.0 / 4.8 / 5.6（1 / 2 / 3 级），四件累加
  减伤 = min(90%, 总EPF × 4%)
  四件 1 级 64%，2 级 76.8%，3 级 89.6%
- 减伤接入口：
  ActuallyHurtServerEvent：护甲/原版附魔结算后的真实伤害
  ActorHurtServerEvent：magic / wither / poison 状态伤害兜底
  过滤虚空 / /kill / 自杀 / 饥饿 / 监守者音波等无视保护伤害
- 注册顺序需早于名刀司命与伤害数字系统，确保它们读到减伤后的最终伤害
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "endure:advanced_protection"
NATIVE_PROTECTION_ID = 0
EPF_BASE = 4.0
EPF_STEP = 0.8                 # 每升 1 级 +0.8 EPF：4.0 / 4.8 / 5.6
EPF_TO_REDUCTION = 0.04        # 每点 EPF 4% 减伤
MAX_REDUCTION = 0.90           # 四件合计自定义上限 90%
DEDUPE_SECONDS = 0.1
MAGIC_CAUSES = ("magic", "wither", "poison")
# 这些伤害无视保护：虚空、击杀指令、自杀、饥饿、监守者音波
SKIP_CAUSES = ("void", "kill", "suicide", "hunger", "starve", "sonic")


class AdvancedProtectionServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(AdvancedProtectionServerSystem, self).__init__(namespace, systemName)
        print("===AdvProt=== 高级保护服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorSlots = (
            enum.ArmorSlotType.HEAD,
            enum.ArmorSlotType.BODY,
            enum.ArmorSlotType.LEG,
            enum.ArmorSlotType.FOOT,
        )
        self.mLastApply = {}
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ActuallyHurtServerEvent", self, self.OnActuallyHurt)
        self.ListenForEvent(ns, sn, "ActorHurtServerEvent", self, self.OnActorHurt)
        self.ListenForEvent(ns, sn, "CraftItemOutputChangeServerEvent", self, self.OnCraftOutput)

    # ---------------- 冲突拦截 ----------------

    def _ItemModLevel(self, itemDict, enchId):
        if not itemDict:
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == enchId:
                    return int(entry[1]) or 1
            except Exception:
                pass
            try:
                if isinstance(entry, dict) and entry.get("id") == enchId:
                    return int(entry.get("level", 1)) or 1
            except Exception:
                pass
        return 0

    def _HasNativeProtection(self, itemDict):
        if not itemDict:
            return False
        for entry in itemDict.get("enchantData") or []:
            try:
                if int(entry[0]) == NATIVE_PROTECTION_ID and int(entry[1]) > 0:
                    return True
            except Exception:
                pass
        return False

    def _Tip(self, playerId, text):
        if not playerId:
            return
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

    def OnCraftOutput(self, args):
        """同一件装备上不允许同时存在原版保护和高级保护"""
        if not isinstance(args, dict):
            return
        itemDict = args.get("itemDict") or {}
        if not itemDict:
            return
        if self._ItemModLevel(itemDict, ENCHANT_ID) <= 0:
            return
        if not self._HasNativeProtection(itemDict):
            return
        args["cancel"] = True
        print("===AdvProt=== 拦截与原版保护冲突的产出物品")
        self._Tip(args.get("playerId"), u"§c高级保护与原版保护不能共存")

    # ---------------- 减伤计算 ----------------

    def _SlotLevel(self, playerId, slotPos):
        try:
            data = compFactory.CreateItem(playerId).GetEquItemModEnchant(slotPos)
        except Exception:
            return 0
        if not data:
            return 0
        for entry in data:
            try:
                if entry[0] == ENCHANT_ID:
                    return int(entry[1]) or 1
            except Exception:
                pass
            try:
                if isinstance(entry, dict) and entry.get("id") == ENCHANT_ID:
                    return int(entry.get("level", 1)) or 1
            except Exception:
                pass
        return 0

    def _Reduction(self, entityId):
        totalEpf = 0.0
        for slotPos in self.mArmorSlots:
            lv = self._SlotLevel(entityId, slotPos)
            if lv <= 0:
                continue
            if lv > 3:
                lv = 3
            totalEpf += EPF_BASE + EPF_STEP * (lv - 1)
        if totalEpf <= 0:
            return 0.0
        return min(MAX_REDUCTION, totalEpf * EPF_TO_REDUCTION)

    def _ShouldSkip(self, cause):
        c = str(cause or "").lower()
        if not c:
            return False
        for key in SKIP_CAUSES:
            if c == key or c.startswith(key):
                return True
        return False

    def _IsPlayer(self, entityId):
        try:
            return entityId in (serverApi.GetPlayerList() or [])
        except Exception:
            return False

    def _Apply(self, entityId, damage, now, channel):
        reduction = self._Reduction(entityId)
        if reduction <= 0:
            return None
        newDamage = damage * (1.0 - reduction)
        if newDamage < 0.0:
            newDamage = 0.0
        self.mLastApply[entityId] = (now, channel)
        print("===AdvProt=== %s 高级保护减伤 %.1f%% -> %.2f（原 %.2f）"
              % (entityId, reduction * 100.0, newDamage, damage))
        return newDamage

    def _AppliedByOtherChannel(self, entityId, now, channel):
        """同一击可能同时进 ActorHurt / ActuallyHurt：只拦另一条通道，避免重复减伤"""
        last = self.mLastApply.get(entityId)
        if not last:
            return False
        return last[1] != channel and now - last[0] < DEDUPE_SECONDS

    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        try:
            entityId = args.get("entityId")
            damage = float(args.get("damage") or 0)
        except Exception:
            return
        if not entityId or damage <= 0:
            return
        if self._ShouldSkip(args.get("cause")):
            return
        if not self._IsPlayer(entityId):
            return
        now = time.time()
        if self._AppliedByOtherChannel(entityId, now, "actually"):
            return
        newDamage = self._Apply(entityId, damage, now, "actually")
        if newDamage is not None:
            args["damage"] = newDamage

    def OnActorHurt(self, args):
        """药水与状态效果伤害（中毒、凋零、瞬间伤害）兜底通道"""
        if not isinstance(args, dict):
            return
        cause = str(args.get("cause") or "").lower()
        if cause not in MAGIC_CAUSES:
            return
        try:
            entityId = args.get("entityId")
            damage = float(args.get("damage") or 0)
        except Exception:
            return
        if not entityId or damage <= 0:
            return
        if not self._IsPlayer(entityId):
            return
        now = time.time()
        if self._AppliedByOtherChannel(entityId, now, "actor"):
            return
        newDamage = self._Apply(entityId, damage, now, "actor")
        if newDamage is not None:
            args["damage"] = newDamage