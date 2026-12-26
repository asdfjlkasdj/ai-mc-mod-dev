# -*- coding: utf-8 -*-
"""高级荆棘（endure:greater_thorns）服务端逻辑

- 普通附魔，最高 3 级，只能附在头盔 / 胸甲 / 护腿 / 靴子
- 受到近战伤害时按等级概率反弹伤害
- 触发概率沿用原版荆棘：15% x 等级（15% / 30% / 45%）
- 反弹伤害 = 普通荆棘对应等级的 2 倍（1/2/3 级 -> 2/4/6 点）
- 反弹伤害自身的 cause 为 thorns，不会再次触发，避免互相弹死循环
"""
import random

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "endure:greater_thorns"
PROC_PER_LEVEL = 0.15          # 每级 15% 触发概率，和原版荆棘一致
DAMAGE_PER_LEVEL = 2.0         # 反弹伤害 = 等级 x 2
NATIVE_THORNS = 5              # 基岩版 EnchantType.Thorns


class ThornsServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(ThornsServerSystem, self).__init__(namespace, systemName)
        print("===Thorns=== 高级荆棘服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorSlots = (
            enum.ArmorSlotType.HEAD,
            enum.ArmorSlotType.BODY,
            enum.ArmorSlotType.LEG,
            enum.ArmorSlotType.FOOT,
        )
        try:
            self.mNativeThorns = int(getattr(enum.EnchantType, "Thorns", NATIVE_THORNS))
        except Exception:
            self.mNativeThorns = NATIVE_THORNS
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ActuallyHurtServerEvent",
            self,
            self.OnActuallyHurt
        )
        # 与原版荆棘互斥：铁砧 / 附魔台 / 工作台取出结果时拦截
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "CraftItemOutputChangeServerEvent",
            self,
            self.OnCraftOutput
        )

    def _ItemLevel(self, itemDict, enchId):
        if not itemDict:
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == enchId:
                    return int(entry[1]) or 1
            except Exception:
                continue
        return 0

    def _HasNativeThorns(self, itemDict):
        if not itemDict:
            return False
        for entry in itemDict.get("enchantData") or []:
            try:
                if int(entry[0]) == self.mNativeThorns:
                    return True
            except Exception:
                continue
        return False

    def _Tip(self, playerId, text):
        if not playerId:
            return
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

    def OnCraftOutput(self, args):
        """同一件装备上不允许同时存在原版荆棘和高级荆棘"""
        if not isinstance(args, dict):
            return
        itemDict = args.get("itemDict") or {}
        if not itemDict:
            return
        if self._ItemLevel(itemDict, ENCHANT_ID) <= 0:
            return
        if not self._HasNativeThorns(itemDict):
            return
        args["cancel"] = True
        print("===Thorns=== 拦截与原版荆棘冲突的产出物品")
        self._Tip(args.get("playerId"), u"§c高级荆棘与原版荆棘不能共存")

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
                continue
        return 0

    def _ThornsLevel(self, playerId):
        best = 0
        for slotPos in self.mArmorSlots:
            lv = self._SlotLevel(playerId, slotPos)
            if lv > best:
                best = lv
        return best

    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        victimId = args.get("entityId")
        srcId = args.get("srcId")
        cause = str(args.get("cause") or "").lower()
        if not victimId or not srcId or srcId == victimId:
            return
        # 反弹伤害自己不再触发，防止互相反弹
        if cause == "thorns":
            return
        try:
            damage = float(args.get("damage") or 0)
        except Exception:
            return
        if damage <= 0:
            return

        lv = self._ThornsLevel(victimId)
        if lv <= 0:
            return
        if random.random() >= PROC_PER_LEVEL * lv:
            return

        reflect = DAMAGE_PER_LEVEL * lv
        try:
            hurtComp = compFactory.CreateHurt(srcId)
            hurtComp.Hurt(reflect, "thorns", victimId)
            print("===Thorns=== %s 反弹 %.1f 点给 %s（Lv%d）" % (victimId, reflect, srcId, lv))
        except Exception as e:
            print("===Thorns=== 反弹失败: %s" % (e,))
