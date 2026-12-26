# -*- coding: utf-8 -*-
"""斩首（beheading:beheading）服务端逻辑

- 宝藏附魔，最高 3 级，可附在斧子和三叉戟上（JSON primary_slots: ["axe", "spear"]）
- 与抢夺（Looting）互斥
- 手持带斩首的斧子/三叉戟近战击杀，或投出的带斩首三叉戟击杀对应生物时，
  按 25% + 5% × 等级 概率掉落对应头颅：
  Lv1 = 30%，Lv2 = 35%，Lv3 = 40%
- 如果三叉戟同时带原版「引雷」或自定义「落雷」，斩首判定与头颅掉落延迟到雷击结束后
  （约 1.5 秒），避免刚掉出的头颅被闪电打掉。
- 击杀闪电苦力怕（charged creeper）有 10% 基础概率掉落「闪电苦力怕模型」；
  用斩首击杀闪电苦力怕时也改为掉落该模型，不再掉普通苦力怕头颅。
"""
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
LEVEL_ID = serverApi.GetLevelId()

ENCHANT_ID = "beheading:beheading"
BASE_CHANCE = 0.25          # 基础 25%
PER_LEVEL = 0.05            # 每级 +5%
NATIVE_LOOTING = 14         # 原版附魔 ID：抢夺
NATIVE_CHANNELING = 32      # 原版附魔 ID：引雷
THUNDER_ID = "thunder:thunder_strike"
TRIDENT_ITEM = "minecraft:trident"
LIGHTNING_CREEPER_MODEL = "mymod:lightning_creeper_model"
CHARGED_DROP_CHANCE = 0.10   # 闪电苦力怕基础掉落概率 10%
PENDING_TTL = 5.0           # 蓄力快照保留时间
TRIDENT_TTL = 20.0          # 投掷三叉戟登记超时
LIGHTNING_HEAD_DELAY = 1.5  # 等雷击结束后再判定/掉头颅

try:
    _STRING_TYPES = (basestring,)
except NameError:
    _STRING_TYPES = (str,)
try:
    _INT_TYPES = (int, long)
except NameError:
    _INT_TYPES = (int,)

# 生物类型 -> 对应头颅物品 ID（1.21 版本各头颅已拆成独立物品）
HEAD_ITEMS = {
    "minecraft:skeleton": "minecraft:skeleton_skull",
    "minecraft:stray": "minecraft:skeleton_skull",
    "minecraft:bogged": "minecraft:skeleton_skull",
    "minecraft:swamp_skeleton": "minecraft:skeleton_skull",
    "minecraft:wither_skeleton": "minecraft:wither_skeleton_skull",
    "minecraft:zombie": "minecraft:zombie_head",
    "minecraft:husk": "minecraft:zombie_head",
    "minecraft:drowned": "minecraft:zombie_head",
    "minecraft:zombie_villager": "minecraft:zombie_head",
    "minecraft:zombie_villager_v2": "minecraft:zombie_head",
    "minecraft:creeper": "minecraft:creeper_head",
    "minecraft:piglin": "minecraft:piglin_head",
    "minecraft:piglin_brute": "minecraft:piglin_head",
    "minecraft:ender_dragon": "minecraft:dragon_head",
}


def _item_name(item):
    if not isinstance(item, dict):
        return ""
    return item.get("newItemName") or item.get("itemName") or ""


def _norm_mod(value):
    out = []
    if not value:
        return out
    entries = value
    if isinstance(value, dict):
        for k, v in value.items():
            try:
                out.append((str(k), int(v) or 1))
            except Exception:
                pass
        return out
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and isinstance(value[0], _STRING_TYPES) \
                and not isinstance(value[1], (list, tuple, dict)):
            entries = [value]
        for entry in entries:
            mid = None
            lvl = 1
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                mid = entry[0]
                lvl = entry[1]
            elif isinstance(entry, dict):
                mid = entry.get("id") or entry.get("enchId") or entry.get("name")
                lvl = entry.get("level") or entry.get("lv") or 1
            if mid is None:
                continue
            try:
                lvl = int(lvl) or 1
            except Exception:
                lvl = 1
            out.append((str(mid), lvl))
    return out


def _norm_native(value):
    out = []
    if not value:
        return out
    entries = value
    if isinstance(value, dict):
        for k, v in value.items():
            try:
                out.append((int(k), int(v) or 1))
            except Exception:
                pass
        return out
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and isinstance(value[0], _INT_TYPES) \
                and not isinstance(value[1], (list, tuple, dict)):
            entries = [value]
        for entry in entries:
            eid = None
            lvl = 1
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                eid = entry[0]
                lvl = entry[1]
            elif isinstance(entry, dict):
                eid = entry.get("id") or entry.get("enchantType") or entry.get("name")
                lvl = entry.get("level") or entry.get("lv") or 1
            if eid is None:
                continue
            try:
                eid = int(eid)
                lvl = int(lvl) or 1
            except Exception:
                continue
            out.append((eid, lvl))
    return out


def _mod_level(itemDict, enchId):
    for mid, lvl in _norm_mod((itemDict or {}).get("modEnchantData")):
        if mid == enchId and lvl > 0:
            return lvl
    return 0


def _has_lightning(itemDict):
    """三叉戟是否带原版引雷或自定义落雷。"""
    for mid, lvl in _norm_mod((itemDict or {}).get("modEnchantData")):
        if mid == THUNDER_ID and lvl > 0:
            return True
    for eid, lvl in _norm_native((itemDict or {}).get("enchantData")):
        if int(eid) == NATIVE_CHANNELING and lvl > 0:
            return True
    return False


class BeheadingServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(BeheadingServerSystem, self).__init__(namespace, systemName)
        print("===Beheading=== 斩首服务端系统加载成功")
        self.mPending = {}          # playerId -> {"lv", "has_lightning", "created"}
        self.mTridents = {}         # projectileId -> {"playerId", "lv", "has_lightning", "created"}
        self.mRecentByPlayer = {}   # playerId -> 最近一次投出的带斩首三叉戟 projectileId
        self.mChargedIds = {}       # 受伤时确认过的闪电苦力怕 entityId -> 时间戳
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        # 生物死亡时触发（id=死亡生物，attacker=伤害来源）
        self.ListenForEvent(ns, sn, "MobDieEvent", self, self.OnMobDie)
        # 受伤时先记下闪电苦力怕，避免死亡事件里实体已移除导致查不到 charged 状态
        self.ListenForEvent(ns, sn, "DamageEvent", self, self.OnDamage)
        # 铁砧 / 附魔台 / 工作台产出时兜底拦截：斩首与抢夺不能共存
        self.ListenForEvent(ns, sn, "CraftItemOutputChangeServerEvent", self, self.OnCraftOutput)
        # 投掷三叉戟：记录附魔快照并绑定抛射物，用于投掷击杀的斩首判定
        self.ListenForEvent(ns, sn, "ServerItemTryUseEvent", self, self.OnServerItemTryUse)
        self.ListenForEvent(ns, sn, "ItemReleaseUsingServerEvent", self, self.OnItemReleaseUsing)
        self.ListenForEvent(ns, sn, "SpawnProjectileServerEvent", self, self.OnSpawnProjectile)

    # ------------------------------------------------------------------ 工具
    def _ModLevel(self, itemDict, enchId):
        return _mod_level(itemDict, enchId)

    def _HasNativeLooting(self, itemDict):
        for eid, lvl in _norm_native((itemDict or {}).get("enchantData")):
            if int(eid) == NATIVE_LOOTING and lvl > 0:
                return True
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

    def _TypeName(self, entityId):
        try:
            comp = compFactory.CreateEngineType(entityId)
            return comp.GetEngineTypeStr() if comp else ""
        except Exception:
            return ""

    def _IsChargedCreeper(self, entityId, mobType):
        """判断死亡生物是否为闪电苦力怕（charged creeper）。"""
        mt = str(mobType or "").lower()
        if "charged_creeper" in mt or "lightning_creeper" in mt:
            return True
        if mt != "minecraft:creeper":
            return False
        # 原版定义组件群：闪电苦力怕会带有 minecraft:charged_creeper 组
        try:
            defs = compFactory.CreateEntityDefinitions(entityId).GetEntityDefinitions() or []
            if isinstance(defs, dict):
                defs = list(defs.values())
            joined = " ".join(str(d) for d in defs).lower()
            if "charged" in joined or "powered" in joined:
                return True
        except Exception:
            pass
        try:
            names = compFactory.CreateEntityComponent(entityId).GetAllComponentsName() or []
            joined = " ".join(str(n) for n in names).lower()
            if "is_charged" in joined or "charged" in joined or "powered" in joined:
                return True
        except Exception:
            pass
        try:
            nbt = compFactory.CreateEntityDefinitions(entityId).GetEntityNBTTags() or {}
            for key in ("powered", "is_charged", "charged", "minecraft:is_charged"):
                if key in nbt:
                    val = nbt.get(key)
                    if val is True or val in (1, "1", "1b", "true", "True"):
                        return True
        except Exception:
            pass
        return False

    def _KillerHasLightningWeapon(self, playerId, now):
        """投掷者/击杀者手里或刚投出的三叉戟是否带引雷/落雷。"""
        if not playerId:
            return False
        try:
            held = self._GetHandItem(playerId)
            if held and _has_lightning(held):
                return True
        except Exception:
            pass
        key = self.mRecentByPlayer.get(str(playerId))
        meta = self.mTridents.get(key) if key else None
        if meta and now - float(meta.get("created") or 0) <= TRIDENT_TTL:
            return bool(meta.get("has_lightning"))
        return False

    def _Tip(self, playerId, text):
        if not playerId:
            return
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

    def _Cleanup(self, now):
        for key in list(self.mTridents.keys()):
            meta = self.mTridents.get(key)
            if not meta or now - float(meta.get("created") or 0) > TRIDENT_TTL:
                self.mTridents.pop(key, None)

    def _Snapshot(self, item, now=None):
        if _item_name(item) != TRIDENT_ITEM:
            return None
        lv = _mod_level(item, ENCHANT_ID)
        if lv <= 0:
            return None
        return {
            "lv": lv,
            "has_lightning": _has_lightning(item),
            "created": now if now is not None else time.time(),
        }

    # ------------------------------------------------------------------ 投掷三叉戟追踪
    def _RememberHeld(self, playerId, itemDict=None, clearIfNone=False):
        if not playerId:
            return
        key = str(playerId)
        snap = self._Snapshot(itemDict)
        if snap is None:
            snap = self._Snapshot(self._GetHandItem(playerId))
        if snap is None:
            if clearIfNone:
                self.mPending.pop(key, None)
            return
        self.mPending[key] = snap
        print("===Beheading=== 记录斩首三叉戟快照 玩家=%s 等级=%d 引雷/落雷=%s"
              % (playerId, snap.get("lv"), snap.get("has_lightning")))

    def OnServerItemTryUse(self, args):
        if not isinstance(args, dict):
            return
        self._RememberHeld(args.get("playerId"),
                           args.get("itemDict") or args.get("item"), clearIfNone=True)

    def OnItemReleaseUsing(self, args):
        if not isinstance(args, dict):
            return
        self._RememberHeld(args.get("playerId"), args.get("itemDict"), clearIfNone=False)

    def OnSpawnProjectile(self, args):
        if not isinstance(args, dict):
            return
        pid = args.get("projectileId")
        if not pid:
            return
        protocol = str(args.get("projectileIdentifier") or "").lower()
        if "trident" not in protocol:
            return
        now = time.time()
        self._Cleanup(now)
        playerId = args.get("spawnerId") or args.get("spawner")
        pending = None
        if playerId:
            playerId = str(playerId)
            pending = self.mPending.pop(playerId, None)
        elif len(self.mPending) == 1:
            playerId, pending = self.mPending.popitem()
        else:
            return
        held = self._GetHandItem(playerId)
        if _item_name(held) == TRIDENT_ITEM:
            fresh = self._Snapshot(held, now)
            if fresh is None:
                # 本次投出的不是带斩首的三叉戟，清掉旧记录，避免误判
                self.mRecentByPlayer.pop(playerId, None)
                print("===Beheading=== 投出的不是斩首三叉戟，忽略 %s" % pid)
                return
            pending = fresh
        if not pending or now - float(pending.get("created") or 0) > PENDING_TTL:
            pending = self._Snapshot(held, now)
        if not pending:
            self.mRecentByPlayer.pop(playerId, None)
            return
        self.mTridents[str(pid)] = {
            "playerId": playerId,
            "lv": int(pending.get("lv") or 0),
            "has_lightning": bool(pending.get("has_lightning")),
            "created": now,
        }
        self.mRecentByPlayer[playerId] = str(pid)
        print("===Beheading=== 已跟踪斩首三叉戟抛射物 %s 玩家=%s 等级=%s 引雷/落雷=%s"
              % (pid, playerId, pending.get("lv"), pending.get("has_lightning")))

    # ------------------------------------------------------------------ 互斥拦截
    def OnCraftOutput(self, args):
        """同一把武器上不允许同时存在斩首和抢夺"""
        if not isinstance(args, dict):
            return
        itemDict = args.get("itemDict") or {}
        if not itemDict:
            return
        if self._ModLevel(itemDict, ENCHANT_ID) <= 0:
            return
        if not self._HasNativeLooting(itemDict):
            return
        args["cancel"] = True
        print("===Beheading=== 拦截斩首与抢夺冲突的产出物品")
        self._Tip(args.get("playerId"), u"§c斩首与抢夺不能共存")

    # ------------------------------------------------------------------ 击杀触发
    def _HeldWeaponInfo(self, playerId):
        """返回 (等级, 是否有引雷/落雷)；只认斧子或三叉戟。"""
        item = self._GetHandItem(playerId)
        if not item:
            return 0, False
        name = _item_name(item)
        isAxe = name.startswith("minecraft:") and name.split(":", 1)[1].endswith("_axe")
        isTrident = name == TRIDENT_ITEM
        if not (isAxe or isTrident):
            return 0, False
        lv = self._ModLevel(item, ENCHANT_ID)
        if lv <= 0:
            return 0, False
        return lv, (_has_lightning(item) if isTrident else False)

    def _ResolveKiller(self, attacker, cause, now):
        """解析击杀者玩家、斩首等级、是否带引雷/落雷。"""
        if not attacker:
            return None, 0, False, ""
        attacker = str(attacker)
        meta = self.mTridents.get(attacker)
        if meta and now - float(meta.get("created") or 0) <= TRIDENT_TTL:
            return (str(meta.get("playerId")), int(meta.get("lv") or 0),
                    bool(meta.get("has_lightning")), "thrown")
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            players = []
        if attacker not in players:
            return None, 0, False, ""
        # 投射物/落雷击杀时事件可能把 attacker 报成投掷者，优先找最近投出的斩首三叉戟
        if cause in ("projectile", "lightning", "thrown"):
            key = self.mRecentByPlayer.get(attacker)
            meta = self.mTridents.get(key) if key else None
            if meta and now - float(meta.get("created") or 0) <= TRIDENT_TTL:
                return (str(meta.get("playerId")), int(meta.get("lv") or 0),
                        bool(meta.get("has_lightning")), "thrown")
        lv, hasLightning = self._HeldWeaponInfo(attacker)
        if lv > 0:
            return attacker, lv, hasLightning, "melee"
        # 兜底：有些投掷击杀 cause 不是 projectile，但手里已经空了的最近斩首三叉戟
        if cause not in ("entity_attack",):
            key = self.mRecentByPlayer.get(attacker)
            meta = self.mTridents.get(key) if key else None
            if meta and now - float(meta.get("created") or 0) <= TRIDENT_TTL:
                return (str(meta.get("playerId")), int(meta.get("lv") or 0),
                        bool(meta.get("has_lightning")), "thrown")
        return None, 0, False, ""

    def OnDamage(self, args):
        """受伤时记录闪电苦力怕，供 MobDieEvent 查询。"""
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId")
        if not entityId:
            return
        entityId = str(entityId)
        now = time.time()
        if len(self.mChargedIds) > 200:
            for key in list(self.mChargedIds.keys()):
                if now - float(self.mChargedIds.get(key) or 0) > 10.0:
                    self.mChargedIds.pop(key, None)
        try:
            mobType = self._TypeName(entityId)
            if str(mobType).lower() == "minecraft:creeper" \
                    and self._IsChargedCreeper(entityId, mobType):
                self.mChargedIds[entityId] = now
                print("===Beheading=== 记录闪电苦力怕 %s" % entityId)
        except Exception:
            pass

    def OnMobDie(self, args):
        if not isinstance(args, dict):
            return
        mobId = args.get("id")
        attacker = args.get("attacker")
        if not mobId:
            return
        mobId = str(mobId)
        now = time.time()
        cause = str(args.get("cause") or "").lower()
        mobType = self._TypeName(mobId)
        isCharged = self._IsChargedCreeper(mobId, mobType)
        savedAt = self.mChargedIds.pop(mobId, None)
        if not isCharged and savedAt and now - float(savedAt) <= 10.0:
            isCharged = True
        playerId = None
        lv = 0
        hasLightning = False
        sourceKind = ""
        if attacker:
            playerId, lv, hasLightning, sourceKind = self._ResolveKiller(attacker, cause, now)
        if lv <= 0:
            # 引雷/落雷导致的死亡事件可能不带 attacker：仅当 3 秒内恰有一把带斩首三叉戟在空中时兜底
            if not attacker and cause in ("lightning", "projectile"):
                recent = []
                for meta in self.mTridents.values():
                    if now - float(meta.get("created") or 0) <= 3.0:
                        recent.append(meta)
                if len(recent) == 1:
                    meta = recent[0]
                    playerId = str(meta.get("playerId"))
                    lv = int(meta.get("lv") or 0)
                    hasLightning = bool(meta.get("has_lightning"))
                    sourceKind = "thrown"

        # 闪电苦力怕：独立 10% 基础掉落「闪电苦力怕模型」
        baseDrop = False
        if isCharged:
            baseDrop = random.random() < CHARGED_DROP_CHANCE
            print("===Beheading=== 检测到闪电苦力怕，基础掉落=%s (%.0f%%)"
                  % (baseDrop, CHARGED_DROP_CHANCE * 100.0))
            if not hasLightning and playerId:
                hasLightning = self._KillerHasLightningWeapon(playerId, now)

        if not baseDrop and (lv <= 0 or not playerId):
            return
        if not baseDrop and not attacker and sourceKind != "thrown":
            return
        if attacker and str(attacker) == mobId:
            return
        if isCharged:
            headItem = LIGHTNING_CREEPER_MODEL
        else:
            headItem = HEAD_ITEMS.get(mobType) or HEAD_ITEMS.get(str(mobType).lower())
        if not headItem:
            return
        if baseDrop:
            chance = 1.0
            lv = max(lv, 0)
        else:
            chance = BASE_CHANCE + PER_LEVEL * lv
        # 掉落位置：死亡生物脚下，取不到就用玩家脚下
        pos = None
        try:
            posComp = compFactory.CreatePos(mobId)
            pos = posComp.GetFootPos() or posComp.GetPos()
        except Exception:
            pos = None
        if not pos:
            if not playerId:
                return
            try:
                pos = compFactory.CreatePos(playerId).GetFootPos()
            except Exception:
                return
        try:
            dim = compFactory.CreateDimension(mobId).GetEntityDimensionId()
        except Exception:
            if not playerId:
                return
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                dim = 0
        drop = {"newItemName": headItem, "newAuxValue": 0, "count": 1}
        spawnPos = (pos[0], pos[1] + 0.4, pos[2])
        if hasLightning:
            # 带引雷/落雷：等雷击完全结束后再判定/掉落，否则掉落物会被闪电打掉
            print("===Beheading=== %s 击杀 %s 时带引雷/落雷，延迟 %.1f 秒等雷击结束再判定"
                  % (playerId, mobType, LIGHTNING_HEAD_DELAY))
            try:
                ok = compFactory.CreateGame(LEVEL_ID).AddTimer(
                    LIGHTNING_HEAD_DELAY, self._DelayedHeadDrop,
                    drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind)
                if ok is False:
                    self._DropHead(drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind)
            except Exception as e:
                print("===Beheading=== 延迟掉落定时器失败，改为立即判定: %s" % (e,))
                self._DropHead(drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind)
            return
        self._DropHead(drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind)

    def _DelayedHeadDrop(self, drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind):
        print("===Beheading=== 雷击结束，开始判定斩首 %s (Lv%d)" % (mobType, lv))
        self._DropHead(drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind)

    def _DropHead(self, drop, dim, spawnPos, playerId, mobType, lv, chance, sourceKind):
        if chance < 1.0 and random.random() >= chance:
            print("===Beheading=== %s 用 Lv%d 击杀 %s 未触发斩首(%.0f%%)"
                  % (playerId, lv, mobType, chance * 100.0))
            return
        eid = None
        try:
            eid = self.CreateEngineItemEntity(drop, dim, spawnPos)
        except Exception as e:
            print("===Beheading=== 生成头颅实体失败: %s" % (e,))
        if not eid:
            try:
                layout = compFactory.CreateItem(LEVEL_ID)
                try:
                    layout.SpawnItemToPos(drop, spawnPos)
                except Exception:
                    layout.SpawnItemToPos(drop, spawnPos, dim)
            except Exception as e:
                print("===Beheading=== 头颅掉落兜底也失败: %s" % (e,))
        print("===Beheading=== %s 用 Lv%d %s击杀 %s 触发斩首(%.0f%%)，掉落 %s"
              % (playerId, lv, "投掷" if sourceKind == "thrown" else "", mobType,
                 chance * 100.0, drop.get("newItemName")))