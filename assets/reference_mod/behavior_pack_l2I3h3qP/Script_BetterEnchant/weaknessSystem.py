# -*- coding: utf-8 -*-
"""软弱无力（weakness:weakness）诅咒附魔服务端逻辑

诅咒附魔，最高 I 级，可附在剑 / 弓 / 斧 / 锄 / 弩 上。
效果：拿着带此附魔的武器造成的伤害减半。

接入口（ActuallyHurtServerEvent，护甲与状态结算后的最终伤害）：
- 近战：按造成伤害的实体当前手持物判断，直接 ×0.5。
- 箭矢：自定义弓弩射出的箭在 WeaponServerSystem 创建时登记箭 id 与是否带诅咒，
  命中时精确取用；原版弓弩在放箭时记录最近一次射击是否带诅咒，再用
  CreateBulletAttributes(箭id).GetSourceEntityId() 反查发射者。
- 注册顺序放在高级保护之后、名刀司命和伤害数字之前，保证后续系统读到减半后的伤害。
"""
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as common
except ImportError:
    try:
        import enchantCommon as common
    except Exception:
        common = None

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

MOD_NAME = "Script_BetterEnchant"
DAMAGE_SYSTEM_NAME = "DamageServerSystem"
ENCHANT_ID = "weakness:weakness"
DAMAGE_SCALE = 0.5
ARROW_TTL = 15.0
SHOT_TTL = 8.0
MAX_ARROWS = 1000

MELEE_SUFFIXES = ("_sword", "_axe", "_hoe")
RANGED_NATIVE_NAMES = ("minecraft:bow", "minecraft:crossbow")
FALLBACK_RANGED_IDS = set([
    "triple_bow:bow",
    "metal_bow:iron_bow", "metal_bow:gold_bow",
    "metal_bow:diamond_bow", "metal_bow:obsidian_bow",
    "metal_crossbow:iron_crossbow", "metal_crossbow:gold_crossbow",
    "metal_crossbow:diamond_crossbow", "metal_crossbow:netherite_crossbow",
    "metal_crossbow:iron_crossbow_charged",
    "metal_crossbow:gold_crossbow_charged",
    "metal_crossbow:diamond_crossbow_charged",
    "metal_crossbow:netherite_crossbow_charged",
])
FALLBACK_CHARGED_IDS = set([
    "metal_crossbow:iron_crossbow_charged",
    "metal_crossbow:gold_crossbow_charged",
    "metal_crossbow:diamond_crossbow_charged",
    "metal_crossbow:netherite_crossbow_charged",
])


class WeaknessServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(WeaknessServerSystem, self).__init__(namespace, systemName)
        print("===Weakness=== 软弱无力诅咒服务端系统加载成功")
        self.mArrowCursed = {}   # str(arrowId) -> (是否带诅咒, 登记时间)
        self.mLastShot = {}      # str(ownerId) -> (时间, 是否带诅咒)
        self.mRangedIds = set(FALLBACK_RANGED_IDS)
        self.mChargedIds = set(FALLBACK_CHARGED_IDS)
        if common is not None:
            for attr in ("RANGED_ITEM_IDS", "BOW_ITEM_IDS",
                         "CROSSBOW_ITEM_IDS", "CROSSBOW_CHARGED_IDS"):
                try:
                    self.mRangedIds.update(getattr(common, attr, ()) or ())
                except Exception:
                    pass
            try:
                self.mChargedIds.update(getattr(common, "CROSSBOW_CHARGED_IDS", ()) or ())
            except Exception:
                pass
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ActuallyHurtServerEvent", self, self.OnActuallyHurt)
        self.ListenForEvent(ns, sn, "ItemReleaseUsingServerEvent", self, self.OnItemReleaseUsing)
        self.ListenForEvent(ns, sn, "ServerItemTryUseEvent", self, self.OnServerItemTryUse)
        self.ListenForEvent(ns, sn, "PlayerDieServerEvent", self, self.OnPlayerDie)
        self.ListenForEvent(ns, sn, "PlayerLeaveServerEvent", self, self.OnPlayerLeave)

    # ------------------------------------------------------------------ 对外登记
    def RememberArrow(self, arrowId, ownerId=None, cursed=False):
        """供 WeaponServerSystem 调用：登记一支自定义弓弩射出的箭是否来自诅咒武器。"""
        if arrowId is None:
            return
        key = str(arrowId)
        if key in ("", "-1", "None"):
            return
        now = time.time()
        if len(self.mArrowCursed) > MAX_ARROWS:
            self._PruneArrows(now)
            if len(self.mArrowCursed) > MAX_ARROWS:
                self.mArrowCursed.clear()
        self.mArrowCursed[key] = (bool(cursed), now)

    def _PruneArrows(self, now):
        for key in list(self.mArrowCursed.keys()):
            info = self.mArrowCursed.get(key)
            if not info or now - info[1] > ARROW_TTL:
                self.mArrowCursed.pop(key, None)

    def _PopArrowFlag(self, arrowId):
        if not arrowId:
            return None
        key = str(arrowId)
        if key in ("", "-1", "None"):
            return None
        info = self.mArrowCursed.pop(key, None)
        if not info:
            return None
        if time.time() - info[1] > ARROW_TTL:
            return None
        return bool(info[0])

    # ------------------------------------------------------------------ 物品与附魔读取
    def _ItemName(self, item):
        if not isinstance(item, dict):
            return ""
        name = item.get("newItemName") or item.get("itemName") or ""
        if name == "minecraft:air":
            return ""
        return str(name)

    def _HeldItem(self, entityId):
        try:
            carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
            return compFactory.CreateItem(entityId).GetEntityItem(carried, 0, True)
        except Exception:
            return None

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

    def _IsRanged(self, name):
        if not name:
            return False
        if name.lower() in RANGED_NATIVE_NAMES:
            return True
        return name in self.mRangedIds

    def _IsMelee(self, name):
        if not name:
            return False
        low = name.lower()
        for suffix in MELEE_SUFFIXES:
            if low.endswith(suffix):
                return True
        return False

    def _IsEligibleWeapon(self, name):
        return self._IsMelee(name) or self._IsRanged(name)

    def _HasCurse(self, item):
        return self._EnchantLevel(item) > 0

    def _OwnerHasCurse(self, ownerId, rangedOnly=False):
        item = self._HeldItem(ownerId)
        if not item:
            return False
        name = self._ItemName(item)
        if rangedOnly:
            if not self._IsRanged(name):
                return False
        elif not self._IsEligibleWeapon(name):
            return False
        return self._HasCurse(item)

    # ------------------------------------------------------------------ 抛射物归属解析
    def _CleanId(self, value):
        if value is None:
            return None
        if isinstance(value, bool):
            return None
        key = str(value)
        if key in ("", "-1", "None", "none", "nil"):
            return None
        return key

    def _SourceOf(self, entityId):
        """用引擎接口反查抛射物发射者。"""
        key = self._CleanId(entityId)
        if not key:
            return None
        try:
            src = compFactory.CreateBulletAttributes(key).GetSourceEntityId()
            src = self._CleanId(src)
            if src:
                return src
        except Exception:
            pass
        try:
            src = compFactory.CreateEntity(key).GetEntityOwner()
            src = self._CleanId(src)
            if src:
                return src
        except Exception:
            pass
        return None

    def _ResolveOwner(self, projectileId, sourceId):
        for pid in (projectileId, sourceId):
            owner = self._SourceOf(pid)
            if owner:
                return owner
        key = self._CleanId(sourceId)
        if key:
            return key
        return self._CleanId(projectileId)

    # ------------------------------------------------------------------ 射击记录
    def _RecordShot(self, ownerId, itemDict, name, allowHeldFallback=True):
        owner = self._CleanId(ownerId)
        if not owner or not self._IsRanged(name):
            return
        cursed = self._HasCurse(itemDict)
        if (not cursed) and allowHeldFallback:
            held = self._HeldItem(owner)
            if self._ItemName(held) == name:
                cursed = self._HasCurse(held)
        self.mLastShot[owner] = (time.time(), bool(cursed))

    def OnItemReleaseUsing(self, args):
        """原版弓 / 弩以及自定义弓放箭时，记录这一发是否来自带诅咒的武器。"""
        if not isinstance(args, dict):
            return
        ownerId = args.get("playerId") or args.get("entityId")
        if not ownerId:
            return
        itemDict = args.get("itemDict")
        if not isinstance(itemDict, dict):
            itemDict = {}
        name = self._ItemName(itemDict)
        if not name:
            name = self._ItemName(self._HeldItem(ownerId))
        self._RecordShot(ownerId, itemDict, name)

    def OnServerItemTryUse(self, args):
        """已上弦自定义弩按下扳机时记录；原版未上弦弩不使用这条。"""
        if not isinstance(args, dict):
            return
        ownerId = args.get("playerId")
        if not ownerId:
            return
        itemDict = args.get("itemDict")
        if not isinstance(itemDict, dict):
            itemDict = {}
        name = self._ItemName(itemDict)
        if not name:
            name = self._ItemName(self._HeldItem(ownerId))
        if name not in self.mChargedIds:
            return
        self._RecordShot(ownerId, itemDict, name)

    def _RecentShotFlag(self, ownerId):
        owner = self._CleanId(ownerId)
        if not owner:
            return None
        info = self.mLastShot.get(owner)
        if not info:
            return None
        if time.time() - info[0] > SHOT_TTL:
            self.mLastShot.pop(owner, None)
            return None
        return bool(info[1])

    def OnPlayerDie(self, args):
        self._CleanupPlayer(args, ("id", "playerId", "entityId"))

    def OnPlayerLeave(self, args):
        if isinstance(args, str):
            self.mLastShot.pop(args, None)
            return
        self._CleanupPlayer(args, ("id", "playerId", "entityId"))

    def _CleanupPlayer(self, args, keys):
        if not isinstance(args, dict):
            return
        for key in keys:
            pid = self._CleanId(args.get(key))
            if pid:
                self.mLastShot.pop(pid, None)
                return

    # ------------------------------------------------------------------ 伤害减半
    def _Halve(self, args, damage, entityId, ownerId, via):
        newDamage = damage * DAMAGE_SCALE
        if newDamage < 0.0:
            newDamage = 0.0
        try:
            args["damage"] = newDamage
        except Exception:
            return
        print("===Weakness=== %s 软弱无力伤害减半 %.2f -> %.2f（来源 %s 途径 %s）"
              % (entityId, damage, newDamage, ownerId, via))

    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId")
        if not entityId:
            return
        try:
            damage = float(args.get("damage") or 0)
        except (TypeError, ValueError):
            return
        if damage <= 0:
            return

        cause = str(args.get("cause") or "").lower()
        projKey = self._CleanId(args.get("projectileId"))
        srcKey = self._CleanId(args.get("srcId") or args.get("attacker")
                               or args.get("damageSrcId"))

        # 1) 自定义弓弩射出的箭：按登记时记录的准确结果处理
        for key in (projKey, srcKey):
            if not key:
                continue
            flag = self._PopArrowFlag(key)
            if flag is not None:
                if flag:
                    self._Halve(args, damage, entityId, key, "custom_arrow")
                return

        owner = self._ResolveOwner(projKey, srcKey)
        if not owner:
            return
        if str(owner) == str(entityId):
            return

        isProjectile = bool(projKey) or bool(srcKey and str(srcKey) != str(owner))
        if isProjectile:
            if cause and cause != "projectile":
                return
            recent = self._RecentShotFlag(owner)
            if recent is not None:
                if recent:
                    self._Halve(args, damage, entityId, owner, "vanilla_arrow")
                return
            # 兜底：发射者手里还拿着带诅咒的弓 / 弩
            if self._OwnerHasCurse(owner, True):
                self._Halve(args, damage, entityId, owner, "held_ranged")
            return

        # 近战 / 持武器直接造成伤害
        if cause and cause != "entity_attack":
            return
        if self._OwnerHasCurse(owner, False):
            self._Halve(args, damage, entityId, owner, "melee")