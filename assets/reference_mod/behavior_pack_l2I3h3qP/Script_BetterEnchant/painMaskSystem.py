# -*- coding: utf-8 -*-
"""痛苦面具（painmask:pain_mask）服务端逻辑

- 普通附魔，最高 I 级，只能附在头盔（JSON primary_slots: ["armor_head"]）
- 效果：戴着头盔受到伤害时，周围 5 格内的所有其他生物受到等量伤害
- 接入口：ActuallyHurtServerEvent（护甲/保护/软弱无力/落雷结算后的本次实际伤害）
- 扩散伤害用 "override" 结算（无视目标护甲/抗性/无敌帧），并对目标本次 ActuallyHurt
  校正为与来源相同的数值（避免高级保护等把伤害再缩小）；
  同时跳过 override / thorns 来源，并记录正在结算的目标，避免循环触发。
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "painmask:pain_mask"
RADIUS = 5.0                 # 周围 5 格内的其他生物
KEEP_TAG = "pain_mask"
KEEP_SECONDS = 0.3
SKIP_CAUSES = ("override", "thorns")

try:
    _STRING_TYPES = (basestring,)
except NameError:
    _STRING_TYPES = (str,)


def _to_float(value):
    try:
        return float(value)
    except Exception:
        return None


class PainMaskServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(PainMaskServerSystem, self).__init__(namespace, systemName)
        print("===PainMask=== 痛苦面具服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorPosType = enum.ItemPosType.ARMOR
        self.mHeadSlot = enum.ArmorSlotType.HEAD
        self.mSpreading = {}     # str(entityId) -> 过期时间，防止自己扩散的伤害再触发
        self.mSpreadDamage = {}  # str(entityId) -> (过期时间, 本次应承受的等量伤害)
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ActuallyHurtServerEvent", self, self.OnActuallyHurt)

    # ------------------------------------------------------------------ 工具
    def _ScanModEnchant(self, entries):
        if not entries:
            return 0
        if isinstance(entries, dict):
            for k, v in entries.items():
                try:
                    if str(k) == ENCHANT_ID and int(v) > 0:
                        return int(v) or 1
                except Exception:
                    pass
            return 0
        for entry in entries:
            try:
                if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                    if str(entry[0]) == ENCHANT_ID and int(entry[1]) > 0:
                        return int(entry[1]) or 1
                elif isinstance(entry, dict):
                    mid = entry.get("id") or entry.get("enchId") or entry.get("name")
                    if str(mid) == ENCHANT_ID:
                        lv = entry.get("level") or entry.get("lv") or 1
                        if int(lv) > 0:
                            return int(lv) or 1
            except Exception:
                continue
        return 0

    def _HelmetLevel(self, entityId):
        # 优先直接读头盔附魔列表
        try:
            data = compFactory.CreateItem(entityId).GetEquItemModEnchant(self.mHeadSlot)
            lv = self._ScanModEnchant(data)
            if lv > 0:
                return lv
        except Exception:
            pass
        # 兜底：读头盔 itemDict
        try:
            item = compFactory.CreateItem(entityId).GetEntityItem(
                self.mArmorPosType, self.mHeadSlot, True)
        except Exception:
            item = None
        if not item:
            return 0
        return self._ScanModEnchant(item.get("modEnchantData"))

    def _EntityPos(self, entityId):
        try:
            posComp = compFactory.CreatePos(entityId)
            pos = None
            try:
                pos = posComp.GetFootPos()
            except Exception:
                pos = None
            if pos is None:
                pos = posComp.GetPos()
        except Exception:
            pos = None
        if pos is None:
            return None
        try:
            return (float(pos[0]), float(pos[1]), float(pos[2]))
        except Exception:
            return None

    def _EntityDim(self, entityId, fallback=0):
        try:
            dim = compFactory.CreateDimension(entityId).GetEntityDimensionId()
            if dim is not None:
                return int(dim)
        except Exception:
            pass
        return int(fallback or 0)

    def _IsLiving(self, entityId):
        try:
            attr = compFactory.CreateAttr(entityId)
            health = attr.GetAttrValue(serverApi.GetMinecraftEnum().AttrType.HEALTH)
            if health is None:
                return False
            return float(health) > 0.0
        except Exception:
            return False

    def _IsSpreading(self, entityId):
        key = str(entityId)
        expiry = self.mSpreading.get(key)
        if expiry is None:
            return False
        now = time.time()
        if now > expiry:
            self.mSpreading.pop(key, None)
            self.mSpreadDamage.pop(key, None)
            return False
        return True

    def _ConsumeSpreadDamage(self, entityId):
        key = str(entityId)
        item = self.mSpreadDamage.pop(key, None)
        self.mSpreading.pop(key, None)
        if item is None:
            return None
        expiry, damage = item
        if time.time() > expiry:
            return None
        return damage

    # ------------------------------------------------------------------ 扩散伤害
    def _Spread(self, victimId, damage, pos, dim):
        start = (pos[0] - RADIUS, pos[1] - RADIUS, pos[2] - RADIUS)
        end = (pos[0] + RADIUS, pos[1] + RADIUS, pos[2] + RADIUS)
        ents = []
        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
            try:
                ents = gameComp.GetEntitiesInSquareArea(None, start, end, dim) or []
            except TypeError:
                ents = gameComp.GetEntitiesInSquareArea(None, start, end) or []
        except Exception as e:
            print("===PainMask=== 获取周围实体失败: %s" % (e,))
            ents = []
        now = time.time()
        hitCount = 0
        for eid in ents:
            if not eid or str(eid) == str(victimId):
                continue
            if not self._IsLiving(eid):
                continue
            tpos = self._EntityPos(eid)
            if tpos is not None:
                dx = tpos[0] - pos[0]
                dy = tpos[1] - pos[1]
                dz = tpos[2] - pos[2]
                if dx * dx + dy * dy + dz * dz > RADIUS * RADIUS:
                    continue
            key = str(eid)
            self.mSpreading[key] = now + KEEP_SECONDS
            self.mSpreadDamage[key] = (now + KEEP_SECONDS, float(damage))
            try:
                res = compFactory.CreateHurt(eid).Hurt(
                    float(damage), "override", None, None, False)
                ok = True if res is None else bool(res)
            except Exception as e:
                print("===PainMask=== override 伤害失败 %s: %s" % (eid, e))
                ok = False
            if not ok:
                try:
                    # 兜底：部分环境要求非 None 来源；用 custom + tag，伤害数值仍由回调校正
                    res = compFactory.CreateHurt(eid).Hurt(
                        float(damage), "custom", victimId, None, False, KEEP_TAG)
                    ok = True if res is None else bool(res)
                except Exception as e:
                    print("===PainMask=== custom 伤害兜底失败 %s: %s" % (eid, e))
                    ok = False
            if ok:
                hitCount += 1
            else:
                self.mSpreading.pop(key, None)
                self.mSpreadDamage.pop(key, None)
        return hitCount

    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        victimId = args.get("entityId")
        if not victimId:
            return
        # 先处理自己扩散出去的伤害：把它校正成与来源相同的数值，并且不再向外扩散
        if self._IsSpreading(victimId):
            expected = self._ConsumeSpreadDamage(victimId)
            if expected is not None:
                try:
                    args["damage"] = expected
                except Exception:
                    pass
                print("===PainMask=== 校正扩散伤害 %s -> %.2f"
                      % (victimId, expected))
            return
        cause = str(args.get("cause") or "").lower()
        if cause in SKIP_CAUSES:
            return
        damage = _to_float(args.get("damage"))
        if damage is None or damage <= 0.0:
            return
        lv = self._HelmetLevel(victimId)
        if lv <= 0:
            return
        pos = self._EntityPos(victimId)
        if pos is None:
            return
        dim = self._EntityDim(victimId, 0)
        count = self._Spread(victimId, damage, pos, dim)
        if count > 0:
            print("===PainMask=== %s 受到 %.2f 伤害，周围 %d 个生物承受等量伤害"
                  % (victimId, damage, count))