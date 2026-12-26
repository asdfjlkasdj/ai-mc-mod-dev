# -*- coding: utf-8 -*-
"""净化（purify:purify）宝藏附魔服务端逻辑

最高 III 级，可附在头盔 / 胸甲 / 护腿 / 靴子，四个部位的等级相加后统一计算：
- 每级减少负面效果时间 20%（可叠加）。
- 负面减免达到 100% 及以上：直接免疫负面效果（WillAddEffect 里 cancel）。
- 超出 100% 的部分转为增加正面效果时间：每超出 10% 就把新获得的正面效果时长 +10%。
  例：两件 III 级 = 120% 负面减免，免疫负面，同时正面效果时间 +20%；
      四件 III 级 = 240% 负面减免，免疫负面，同时正面效果时间 +140%。
- 正面效果在每次「即将获得」时判定一次（WillAddEffectServerEvent），不持续修改剩余时间。

实现说明：
- 主路径：在 WillAddEffectServerEvent 中直接改 effectDuration / cancel；
- 兜底：若引擎没有采纳改后的 effectDuration（AddEffectServerEvent 里读到的实际时长
  仍等于原始时长），则移除后按目标时长 AddEffectToEntity 一次，保证数值正确。
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

MOD_NAME = "Script_BetterEnchant"
ENCHANT_ID = "purify:purify"
REDUCTION_PER_LEVEL = 0.2
MAX_LEVEL = 3
PENDING_TTL = 0.6
BYPASS_TTL = 0.3

# 归一化后的效果名（小写并去掉下划线/空格/连字符/命名空间）
NEGATIVE_EFFECTS = set([
    "slowness", "moveslowdown", "miningfatigue", "digslowdown",
    "instantdamage", "harm", "nausea", "confusion", "blindness",
    "hunger", "weakness", "poison", "wither", "fatalpoison",
    "levitation", "unluck", "badluck", "badomen", "darkness",
    "trialomen", "raidomen", "windcharged", "weaving", "oozing",
    "infested",
])
POSITIVE_EFFECTS = set([
    "speed", "movespeed", "haste", "digspeed", "strength", "damageboost",
    "instanthealth", "heal", "jumpboost", "jump", "regeneration",
    "resistance", "damageresistance", "fireresistance", "waterbreathing",
    "invisibility", "nightvision", "healthboost", "absorption", "saturation",
    "luck", "slowfalling", "conduitpower", "dolphinsgrace",
    "villagehero", "heroofthevillage",
])


class PurifyServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(PurifyServerSystem, self).__init__(namespace, systemName)
        print("===Purify=== 净化宝藏附魔服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorPosType = enum.ItemPosType.ARMOR
        self.mArmorSlots = (
            enum.ArmorSlotType.HEAD,
            enum.ArmorSlotType.BODY,
            enum.ArmorSlotType.LEG,
            enum.ArmorSlotType.FOOT,
        )
        self.mPending = {}   # (entityId, effectName) -> 期望时长记录
        self.mBypass = {}    # (entityId, effectName) -> 兜底重加时允许一次的截止时间
        self.mApplying = False
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "WillAddEffectServerEvent", self, self.OnWillAddEffect)
        self.ListenForEvent(ns, sn, "AddEffectServerEvent", self, self.OnAddEffect)
        self.ListenForEvent(ns, sn, "PlayerLeaveServerEvent", self, self.OnPlayerLeave)

    # ------------------------------------------------------------------ 附魔等级读取
    def _ScanEnchant(self, container):
        if isinstance(container, (list, tuple)):
            if len(container) == 2 and isinstance(container[0], basestring) \
                    and str(container[0]) == ENCHANT_ID:
                try:
                    return int(container[1])
                except (TypeError, ValueError):
                    return 1
            for entry in container:
                lv = self._ScanEnchant(entry)
                if lv:
                    return lv
            return 0
        if isinstance(container, dict):
            for key, value in container.items():
                if str(key) == ENCHANT_ID:
                    try:
                        return int(value)
                    except (TypeError, ValueError):
                        return 1
            eid = container.get("id") or container.get("identifier") \
                or container.get("modEnchant") or ""
            if eid and ENCHANT_ID in str(eid):
                try:
                    return int(container.get("lvl") or container.get("level") or 1)
                except (TypeError, ValueError):
                    return 1
        return 0

    def _EnchantLevel(self, item):
        if not isinstance(item, dict):
            return 0
        for key in ("modEnchantData", "modEnch", "mod_ench",
                    "modEnchant", "ench", "enchant"):
            if key in item:
                lv = self._ScanEnchant(item.get(key))
                if lv:
                    return lv
        return 0

    def _GetTotalReduction(self, playerId):
        total_lv = 0
        for slot in self.mArmorSlots:
            try:
                item = compFactory.CreateItem(playerId).GetEntityItem(
                    self.mArmorPosType, slot, True)
            except Exception:
                continue
            if not item:
                continue
            lv = self._EnchantLevel(item)
            if lv <= 0:
                continue
            total_lv += max(0, min(MAX_LEVEL, lv))
        return total_lv * REDUCTION_PER_LEVEL

    # ------------------------------------------------------------------ 效果分类
    def _NormalizeEffect(self, effectName):
        raw = str(effectName or "").strip().lower()
        if ":" in raw:
            raw = raw.split(":", 1)[1]
        for ch in ("_", "-", " ", "."):
            raw = raw.replace(ch, "")
        return raw

    def _EffectKind(self, effectName):
        key = self._NormalizeEffect(effectName)
        if key in NEGATIVE_EFFECTS:
            return -1
        if key in POSITIVE_EFFECTS:
            return 1
        return 0

    def _PendingKey(self, entityId, effectName):
        return (str(entityId), str(effectName or "").lower())

    def _IsBypassed(self, key):
        expire = self.mBypass.pop(key, None)
        if expire is None:
            return False
        return time.time() <= expire

    def _RememberPending(self, entityId, effectName, desired, original, amplifier, kind):
        now = time.time()
        if len(self.mPending) > 200:
            for k in list(self.mPending.keys()):
                info = self.mPending.get(k)
                if not info or now > info.get("expire", 0):
                    self.mPending.pop(k, None)
        key = self._PendingKey(entityId, effectName)
        self.mPending[key] = {
            "desired": float(desired),
            "original": float(original),
            "amplifier": int(amplifier),
            "kind": kind,
            "expire": now + PENDING_TTL,
        }

    # ------------------------------------------------------------------ 效果获得前：改时长 / 免疫
    def OnWillAddEffect(self, args):
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId")
        effectName = args.get("effectName")
        if not entityId or not effectName:
            return
        if self.mApplying:
            return
        key = self._PendingKey(entityId, effectName)
        if self._IsBypassed(key):
            return

        entityKey = str(entityId)
        try:
            players = [str(p) for p in (serverApi.GetPlayerList() or [])]
        except Exception:
            return
        if entityKey not in players:
            return

        kind = self._EffectKind(effectName)
        if kind == 0:
            return
        reduction = self._GetTotalReduction(entityKey)
        if reduction <= 0:
            return

        try:
            duration = float(args.get("effectDuration") or 0)
        except (TypeError, ValueError):
            duration = 0.0
        try:
            amplifier = int(args.get("effectAmplifier") or 0)
        except (TypeError, ValueError):
            amplifier = 0

        if kind < 0:
            # 负面效果
            if reduction >= 1.0 - 1e-6:
                args["cancel"] = True
                print("===Purify=== %s 免疫负面效果 %s（总减免 %d%%）"
                      % (entityKey, effectName, int(round(reduction * 100))))
                return
            remaining = 1.0 - reduction
            if duration > 0:
                desired = round(max(0.05, duration * remaining), 3)
                args["effectDuration"] = desired
                self._RememberPending(entityKey, effectName, desired,
                                      duration, amplifier, kind)
                print("===Purify=== %s 负面效果 %s 时长 %s -> %.2f 秒（减免 %d%%）"
                      % (entityKey, effectName, str(duration), desired,
                         int(round(reduction * 100))))
            else:
                # 瞬时负面效果（如瞬间伤害）：按剩余比例削伤害
                try:
                    dmg = float(args.get("damage") or 0)
                except (TypeError, ValueError):
                    dmg = 0.0
                if dmg > 0:
                    args["damage"] = dmg * remaining
                    print("===Purify=== %s 瞬时负面 %s 伤害 %.2f -> %.2f"
                          % (entityKey, effectName, dmg, dmg * remaining))
            return

        # 正面效果：只有减免超过 100% 的溢出部分才加时长
        excess = reduction - 1.0
        if excess <= 1e-6:
            return
        if duration <= 0:
            return
        desired = round(duration * (1.0 + excess), 3)
        args["effectDuration"] = desired
        self._RememberPending(entityKey, effectName, desired,
                              duration, amplifier, kind)
        print("===Purify=== %s 正面效果 %s 时长 %s -> %.2f 秒（溢出 +%d%%）"
              % (entityKey, effectName, str(duration), desired,
                 int(round(excess * 100))))

    # ------------------------------------------------------------------ 获得后：校验是否生效
    def OnAddEffect(self, args):
        if not isinstance(args, dict):
            return
        if self.mApplying:
            return
        entityId = args.get("entityId")
        effectName = args.get("effectName")
        if not entityId or not effectName:
            return
        key = self._PendingKey(entityId, effectName)
        info = self.mPending.pop(key, None)
        if not info:
            return
        if time.time() > info.get("expire", 0):
            return
        try:
            actual = float(args.get("effectDuration") or 0)
        except (TypeError, ValueError):
            actual = 0.0
        desired = info["desired"]
        original = info["original"]
        # 改动幅度太小（小于 1 秒）时整数秒读数无法分辨，按已生效处理
        if abs(desired - original) < 1.1:
            return
        if abs(actual - desired) <= max(0.75, abs(desired) * 0.08):
            return
        if abs(actual - original) <= max(0.75, abs(original) * 0.05) \
                and abs(actual - desired) > 0.9:
            print("===Purify=== 引擎未采纳直接改时长（%s 实际 %.2f，期望 %.2f），改走移除后重加"
                  % (effectName, actual, desired))
            self._ForceDuration(entityId, effectName, desired, info["amplifier"])

    def _ForceDuration(self, entityId, effectName, desired, amplifier):
        entityKey = str(entityId)
        key = self._PendingKey(entityKey, effectName)

        def _Apply():
            try:
                comp = compFactory.CreateEffect(entityKey)
                comp.RemoveEffectFromEntity(effectName)
                self.mBypass[key] = time.time() + BYPASS_TTL
                self.mApplying = True
                try:
                    comp.AddEffectToEntity(effectName, float(desired),
                                           int(amplifier), True)
                finally:
                    self.mApplying = False
                print("===Purify=== 兜底重加 %s 时长 %.2f 秒成功" % (effectName, desired))
            except Exception as e:
                print("===Purify=== 兜底重加 %s 失败: %s" % (effectName, e))

        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
            gameComp.AddTimer(0.05, _Apply)
        except Exception:
            _Apply()

    def OnPlayerLeave(self, args):
        pid = None
        if isinstance(args, str):
            pid = args
        elif isinstance(args, dict):
            pid = args.get("id") or args.get("playerId") or args.get("entityId")
        if not pid:
            return
        pid = str(pid)
        for key in list(self.mPending.keys()):
            if key[0] == pid:
                self.mPending.pop(key, None)
        for key in list(self.mBypass.keys()):
            if key[0] == pid:
                self.mBypass.pop(key, None)