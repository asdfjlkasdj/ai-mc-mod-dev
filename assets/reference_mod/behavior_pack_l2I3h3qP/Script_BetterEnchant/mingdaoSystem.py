# -*- coding: utf-8 -*-
"""名刀司命（mingdao:last_stand）服务端逻辑

- 宝藏附魔，可附在头盔 / 胸甲 / 护腿 / 靴子（原版与自定义护甲都行）
- 受到会让血量归零的伤害时锁血到 1 点，并获得无敌时间
- 每个部位的时长独立计算后再叠加：0.5 + 0.5 * 等级（秒）
- 无敌期间受到的伤害直接改成 0
- 每个部位的冷却 60 秒，从无敌结束时开始算；玩家死亡清空冷却
- 检索顺序固定：头盔 -> 胸甲 -> 护腿 -> 靴子

两条伤害通道都要接：
- ActuallyHurtServerEvent：护甲/buff 结算后的真实伤害，绝大多数伤害走这里
- ActorHurtServerEvent：药水与状态效果伤害（凋零、中毒、瞬间伤害）不会触发
  ActuallyHurt，官方文档明确说明，只能在这里兜底
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "mingdao:last_stand"
COOLDOWN_SECONDS = 60.0
DEDUPE_SECONDS = 0.1          # 两条事件通道对同一次伤害的去重窗口
# 按需求固定顺序：头 -> 胸 -> 腿 -> 脚
SLOT_NAMES = ("HEAD", "BODY", "LEG", "FOOT")
# 状态效果 / 药水类伤害的 cause，只有这些在 ActorHurt 里单独判定
MAGIC_CAUSES = ("magic", "wither", "poison")


class MingdaoServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(MingdaoServerSystem, self).__init__(namespace, systemName)
        print("===Mingdao=== 名刀司命服务端系统加载成功")
        # playerId -> {slotName: 冷却到期时间戳}
        self.mSlotCd = {}
        # playerId -> 无敌到期时间戳
        self.mInvincibleUntil = {}
        # playerId -> 上次触发锁血的时间戳（两条事件通道去重）
        self.mLastTrigger = {}
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ActuallyHurtServerEvent",
            self,
            self.OnActuallyHurt
        )
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ActorHurtServerEvent",
            self,
            self.OnActorHurt
        )
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "PlayerDieEvent",
            self,
            self.OnPlayerDie
        )

    def OnPlayerDie(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("id") or args.get("playerId")
        if not playerId:
            return
        self.mSlotCd.pop(playerId, None)
        self.mInvincibleUntil.pop(playerId, None)
        self.mLastTrigger.pop(playerId, None)
        print("===Mingdao=== 玩家死亡，清空名刀冷却 %s" % (playerId,))

    def _SlotLevel(self, playerId, slotName):
        """读某个护甲槽上的名刀司命等级，没有返回 0"""
        try:
            slotEnum = getattr(serverApi.GetMinecraftEnum().ArmorSlotType, slotName)
            itemComp = compFactory.CreateItem(playerId)
            data = itemComp.GetEquItemModEnchant(slotEnum)
        except Exception as e:
            print("===Mingdao=== 读取槽位附魔失败 %s: %s" % (slotName, e))
            return 0
        if not data:
            return 0
        for entry in data:
            try:
                enchId = entry[0]
                lv = int(entry[1])
            except Exception:
                continue
            if enchId == ENCHANT_ID and lv > 0:
                return lv
        return 0

    def _IsInvincible(self, entityId, now):
        return now < self.mInvincibleUntil.get(entityId, 0)

    def _TryTrigger(self, entityId, damage, now):
        """伤害会致死就锁血并给无敌；返回锁血后的伤害值，未触发返回 None"""
        if damage <= 0:
            return None
        try:
            attr = compFactory.CreateAttr(entityId)
            health = attr.GetAttrValue(serverApi.GetMinecraftEnum().AttrType.HEALTH)
        except Exception:
            return None
        if health is None:
            return None
        health = float(health)
        if damage < health:
            return None

        cds = self.mSlotCd.get(entityId)
        if cds is None:
            cds = {}
            self.mSlotCd[entityId] = cds

        total = 0.0
        detail = []
        for slotName in SLOT_NAMES:
            lv = self._SlotLevel(entityId, slotName)
            if lv <= 0:
                continue
            if cds.get(slotName, 0) > now:
                continue
            add = 0.5 + 0.5 * lv
            total += add
            # 冷却从无敌结束那一刻开始算
            cds[slotName] = now + add + COOLDOWN_SECONDS
            detail.append("%s Lv%d +%.1fs" % (slotName, lv, add))
        if total <= 0:
            return None

        # 锁血：伤害改成「刚好剩 1 点」
        newDamage = health - 1.0
        if newDamage < 0.0:
            newDamage = 0.0
        if abs(newDamage - damage) < 0.001:
            newDamage = damage - 0.5
            if newDamage < 0.0:
                newDamage = 0.0

        self.mInvincibleUntil[entityId] = now + total
        self.mLastTrigger[entityId] = now
        print("===Mingdao=== 触发 %s 伤害 %.1f -> %.1f 无敌 +%.1fs [%s]"
              % (entityId, damage, newDamage, total, " | ".join(detail)))
        return newDamage

    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        try:
            entityId = args.get("entityId")
            damage = float(args.get("damage") or 0)
        except Exception:
            return
        if not entityId:
            return
        now = time.time()

        # 无敌期间：伤害清零
        if self._IsInvincible(entityId, now):
            if damage > 0:
                args["damage"] = 0
                print("===Mingdao=== 无敌中，伤害 %.1f -> 0 (%s)" % (damage, entityId))
            return

        # 同一击已经被 ActorHurt 通道处理过
        if now - self.mLastTrigger.get(entityId, 0) < DEDUPE_SECONDS:
            return

        newDamage = self._TryTrigger(entityId, damage, now)
        if newDamage is not None:
            args["damage"] = newDamage

    def OnActorHurt(self, args):
        """药水与状态效果伤害不会进 ActuallyHurt，这里兜底"""
        if not isinstance(args, dict):
            return
        try:
            entityId = args.get("entityId")
            damage = float(args.get("damage") or 0)
        except Exception:
            return
        if not entityId:
            return
        now = time.time()

        # 无敌期间：状态效果伤害同样清零
        if self._IsInvincible(entityId, now):
            if damage > 0:
                args["damage"] = 0
                print("===Mingdao=== 无敌中（状态效果），伤害 %.1f -> 0" % (damage,))
            return

        cause = str(args.get("cause") or "").lower()
        if cause not in MAGIC_CAUSES:
            # 普通攻击/爆炸/摔落等走 ActuallyHurt，这里不重复处理
            return
        if now - self.mLastTrigger.get(entityId, 0) < DEDUPE_SECONDS:
            return

        newDamage = self._TryTrigger(entityId, damage, now)
        if newDamage is None:
            return
        try:
            args["damage"] = int(newDamage)
        except Exception:
            args["damage"] = newDamage
