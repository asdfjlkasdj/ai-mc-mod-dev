# -*- coding: utf-8 -*-
"""淬毒（venom:venom）服务端逻辑

- 普通附魔，单级（最高 I 级），只能附在剑和斧子上（JSON primary_slots: ["sword", "axe"]）
- 玩家手持带淬毒的剑 / 斧命中目标时，给目标附加 5 秒中毒效果（中毒 I）
"""
import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "venom:venom"
EFFECT_NAME = "poison"
EFFECT_DURATION = 5         # 5 秒
EFFECT_AMPLIFIER = 0        # 中毒 I


class PoisonServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(PoisonServerSystem, self).__init__(namespace, systemName)
        print("===Poison=== 淬毒服务端系统加载成功")
        self.mWarnCount = 0
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "DamageEvent",
            self,
            self.OnDamage
        )

    # ------------------------------------------------------------------ 工具
    def _ModLevel(self, itemDict):
        if not itemDict:
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if isinstance(entry, dict):
                    if entry.get("id") == ENCHANT_ID:
                        return int(entry.get("level", 1)) or 1
                elif entry and entry[0] == ENCHANT_ID:
                    return int(entry[1]) or 1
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

    def _IsSwordOrAxe(self, name):
        if not name or not name.startswith("minecraft:"):
            return False
        short = name.split(":", 1)[1].lower()
        return short.endswith("_sword") or short.endswith("_axe")

    def _ApplyPoison(self, entityId):
        try:
            compFactory.CreateEffect(entityId).AddEffectToEntity(
                EFFECT_NAME, EFFECT_DURATION, EFFECT_AMPLIFIER, True)
            return True
        except Exception as e:
            if self.mWarnCount < 3:
                self.mWarnCount += 1
                print("===Poison=== 附加中毒失败 %s: %s" % (entityId, e))
            return False

    # ------------------------------------------------------------------ 命中触发
    def OnDamage(self, args):
        if not isinstance(args, dict):
            return
        srcId = args.get("srcId")
        entityId = args.get("entityId")
        if not srcId or not entityId:
            return
        srcId = str(srcId)
        entityId = str(entityId)
        if srcId == entityId:
            return
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            return
        if srcId not in players:
            return
        item = self._GetHandItem(srcId)
        if not item:
            return
        name = item.get("newItemName") or item.get("itemName") or ""
        if not self._IsSwordOrAxe(name):
            return
        if self._ModLevel(item) <= 0:
            return
        if self._ApplyPoison(entityId):
            print("===Poison=== %s 用淬毒武器命中 %s，附加 5 秒中毒"
                  % (srcId, entityId))