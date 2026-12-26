# -*- coding: utf-8 -*-
"""三叉戟附魔「落雷」服务端系统

效果：
- 普通附魔，只能附在三叉戟上，最大 1 级；
- 投出的三叉戟命中生物或落地时，在落点召唤一道落雷（非雷雨天也能触发）；
- 雨天或雷雨天，带「落雷」的三叉戟造成的伤害（投掷命中与近战）×1.5；
- 若三叉戟同时带原版「引雷」，则在雷雨天把雷击交给原版引雷处理，本系统不再额外生成第二道闪电；
  非雷雨天原版引雷不会触发，仍由本系统召唤落雷；雨天/雷雨天的 1.5 倍伤害不受影响。

实现要点：
- ServerItemTryUseEvent / ItemReleaseUsingServerEvent 记录三叉戟附魔快照；
- SpawnProjectileServerEvent 绑定抛射物 id 与投掷者；
- ProjectileDoHitEffectEvent 在第一次命中/落地时召唤 lightning_bolt；
- ActuallyHurtServerEvent 在雨天/雷雨天、高级保护与软弱无力等减伤之后，名刀司命与伤害数字之前，
  把落雷三叉戟的伤害乘以 1.5。
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
LEVEL_ID = serverApi.GetLevelId()

THUNDER_ID = "thunder:thunder_strike"
TRIDENT_ITEM = "minecraft:trident"
LIGHTNING_ENTITY = "minecraft:lightning_bolt"
NATIVE_CHANNELING = 32          # 原版附魔 ID：引雷
DAMAGE_MULTIPLIER = 1.5
PENDING_TTL = 5.0               # 蓄力快照保留时间
TRIDENT_TTL = 20.0              # 抛射物登记超时

try:
    _STRING_TYPES = (basestring,)
except NameError:
    _STRING_TYPES = (str,)
try:
    _INT_TYPES = (int, long)
except NameError:
    _INT_TYPES = (int,)


def _item_name(item):
    if not isinstance(item, dict):
        return ""
    return item.get("newItemName") or item.get("itemName") or ""


def _to_float(value):
    try:
        return float(value)
    except Exception:
        return None


def _norm_mod(value):
    """把 modEnchantData 统一成 [(modId, level)]，兼容 list/tuple/dict。"""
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
    merged = {}
    order = []
    for mid, lvl in out:
        if mid not in merged:
            order.append(mid)
            merged[mid] = lvl
        elif lvl > merged[mid]:
            merged[mid] = lvl
    return [(mid, merged[mid]) for mid in order]


def _norm_native(value):
    """把 enchantData 统一成 [(int enchantType, level)]。"""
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
    merged = {}
    order = []
    for eid, lvl in out:
        if eid not in merged:
            order.append(eid)
            merged[eid] = lvl
        elif lvl > merged[eid]:
            merged[eid] = lvl
    return [(eid, merged[eid]) for eid in order]


class ThunderTridentServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(ThunderTridentServerSystem, self).__init__(namespace, systemName)
        print("===Thunder=== 三叉戟附魔「落雷」服务端系统加载成功")
        self.mPending = {}       # playerId -> {"native", "mod", "has_channeling", "created"}
        self.mTridents = {}      # projectileId -> {"playerId", "has_channeling", "dim", "created", "struck"}
        self._ListenEvents()

    def _ListenEvents(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ServerItemTryUseEvent", self, self.OnServerItemTryUse)
        self.ListenForEvent(ns, sn, "ItemReleaseUsingServerEvent", self, self.OnItemReleaseUsing)
        self.ListenForEvent(ns, sn, "SpawnProjectileServerEvent", self, self.OnSpawnProjectile)
        self.ListenForEvent(ns, sn, "ProjectileDoHitEffectEvent", self, self.OnProjectileDoHitEffect)
        self.ListenForEvent(ns, sn, "ActuallyHurtServerEvent", self, self.OnActuallyHurt)

    # ------------------------------------------------------------------ 工具
    def _GetHeldItem(self, playerId):
        try:
            itemComp = compFactory.CreateItem(playerId)
            carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
            return itemComp.GetEntityItem(carried, 0, True)
        except Exception:
            return None

    def _WeatherFlag(self, names):
        try:
            weather = compFactory.CreateWeather(LEVEL_ID)
            if weather is None:
                return None
            for name in names:
                func = getattr(weather, name, None)
                if func is not None:
                    return bool(func())
        except Exception as e:
            print("===Thunder=== 读取天气异常: %s" % (e,))
        return None

    def _IsThunder(self):
        return bool(self._WeatherFlag(("IsThunder", "isThunder")))

    def _IsRainOrThunder(self):
        """雨天或雷雨天都算（原版引雷仍然只认雷雨天，单独用 _IsThunder）。"""
        if self._WeatherFlag(("IsRaining", "isRaining")):
            return True
        return self._IsThunder()

    def _Snapshot(self, item):
        """读取三叉戟上的附魔；没有「落雷」或不是三叉戟则返回 None。"""
        if _item_name(item) != TRIDENT_ITEM:
            return None
        mod = _norm_mod((item or {}).get("modEnchantData"))
        hasThunder = False
        for mid, lvl in mod:
            if mid == THUNDER_ID and lvl > 0:
                hasThunder = True
                break
        if not hasThunder:
            return None
        native = _norm_native((item or {}).get("enchantData"))
        hasChanneling = False
        for eid, lvl in native:
            if int(eid) == NATIVE_CHANNELING and int(lvl) > 0:
                hasChanneling = True
                break
        return {
            "native": native,
            "mod": mod,
            "has_channeling": hasChanneling,
            "created": time.time(),
        }

    def _PlayerHoldsThunder(self, playerId):
        if not playerId:
            return False
        item = self._GetHeldItem(playerId)
        if _item_name(item) != TRIDENT_ITEM:
            return False
        for mid, lvl in _norm_mod((item or {}).get("modEnchantData")):
            if mid == THUNDER_ID and lvl > 0:
                return True
        return False

    def _EntityDim(self, entityId, fallback=0):
        try:
            dim = compFactory.CreateDimension(entityId).GetEntityDimensionId()
            if dim is not None:
                return int(dim)
        except Exception:
            pass
        try:
            dim = compFactory.CreateDimension(entityId).GetPlayerDimensionId()
            if dim is not None:
                return int(dim)
        except Exception:
            pass
        return int(fallback or 0)

    def _EntityPos(self, entityId, foot=False):
        pos = None
        try:
            posComp = compFactory.CreatePos(entityId)
            if foot:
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

    def _Cleanup(self, now):
        expire = []
        for key, meta in self.mTridents.items():
            if now - float(meta.get("created") or 0) > TRIDENT_TTL:
                expire.append(key)
        for key in expire:
            self.mTridents.pop(key, None)

    # ------------------------------------------------------------------ 记录附魔快照
    def _RememberHeld(self, playerId, itemDict=None, clearIfNone=False):
        if not playerId:
            return
        key = str(playerId)
        snap = self._Snapshot(itemDict)
        if snap is None:
            snap = self._Snapshot(self._GetHeldItem(playerId))
        if snap is None:
            if clearIfNone:
                self.mPending.pop(key, None)
            return
        self.mPending[key] = snap
        print("===Thunder=== 记录落雷三叉戟快照 玩家=%s 引雷=%s"
              % (playerId, snap.get("has_channeling")))

    def OnServerItemTryUse(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        itemDict = args.get("itemDict") or args.get("item")
        self._RememberHeld(playerId, itemDict, clearIfNone=True)

    def OnItemReleaseUsing(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        itemDict = args.get("itemDict")
        self._RememberHeld(playerId, itemDict, clearIfNone=False)

    # ------------------------------------------------------------------ 绑定抛射物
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
        held = self._GetHeldItem(playerId)
        if _item_name(held) == TRIDENT_ITEM:
            fresh = self._Snapshot(held)
            if fresh is None:
                print("===Thunder=== 投出的不是落雷三叉戟，忽略 %s" % pid)
                return
            pending = fresh
        if not pending or now - float(pending.get("created") or 0) > PENDING_TTL:
            pending = self._Snapshot(held)
        if not pending:
            return
        dim = self._EntityDim(pid, self._EntityDim(playerId, 0))
        self.mTridents[str(pid)] = {
            "playerId": playerId,
            "has_channeling": bool(pending.get("has_channeling")),
            "dim": dim,
            "created": now,
            "struck": False,
        }
        print("===Thunder=== 已跟踪落雷三叉戟抛射物 %s 玩家=%s 引雷=%s 维度=%s"
              % (pid, playerId, pending.get("has_channeling"), dim))

    # ------------------------------------------------------------------ 闪电
    def _ImpactPos(self, args):
        x = _to_float(args.get("x"))
        y = _to_float(args.get("y"))
        z = _to_float(args.get("z"))
        if x is not None and y is not None and z is not None:
            if not (x == 0.0 and y == 0.0 and z == 0.0):
                return (x, y, z)
        targetId = args.get("targetId")
        if targetId:
            pos = self._EntityPos(targetId, foot=False)
            if pos:
                return pos
        bx = _to_float(args.get("blockPosX"))
        by = _to_float(args.get("blockPosY"))
        bz = _to_float(args.get("blockPosZ"))
        if bx is not None and by is not None and bz is not None:
            return (bx + 0.5, by + 1.0, bz + 0.5)
        return None

    def _SpawnLightning(self, pos, dim, playerId):
        target = (float(pos[0]), float(pos[1]), float(pos[2]))
        eid = None
        try:
            eid = self.CreateEngineEntityByTypeStr(LIGHTNING_ENTITY, target,
                                                   (0.0, 0.0), int(dim), False)
        except Exception as e:
            print("===Thunder=== CreateEngineEntityByTypeStr 生成闪电异常: %s" % (e,))
        if not eid or str(eid) == "-1":
            try:
                eid = compFactory.CreateGame(LEVEL_ID).CreateEngineEntityByTypeStr(
                    LIGHTNING_ENTITY, target, (0.0, 0.0), int(dim), False)
            except Exception as e:
                print("===Thunder=== Game.CreateEngineEntityByTypeStr 生成闪电异常: %s" % (e,))
        if eid and str(eid) != "-1":
            print("===Thunder=== 落雷生成闪电实体 %s 位置=%s 维度=%s"
                  % (eid, target, dim))
            return eid
        # 实体创建失败时退回原版 summon 指令
        cmd = "/summon lightning_bolt %.2f %.2f %.2f" % (target[0], target[1], target[2])
        try:
            cmdComp = compFactory.CreateCommand(LEVEL_ID)
            try:
                ok = cmdComp.SetCommand(cmd, playerId or "")
            except Exception:
                ok = cmdComp.SetCommand(cmd)
            print("===Thunder=== 落雷兜底指令 %s -> %s" % (cmd, ok))
        except Exception as e:
            print("===Thunder=== 落雷指令生成失败: %s" % (e,))
        return None

    def OnProjectileDoHitEffect(self, args):
        if not isinstance(args, dict):
            return
        pid = args.get("id")
        if not pid:
            return
        key = str(pid)
        meta = self.mTridents.get(key)
        if meta is None:
            return
        now = time.time()
        if now - float(meta.get("created") or 0) > TRIDENT_TTL:
            self.mTridents.pop(key, None)
            return
        if meta.get("struck"):
            return
        meta["struck"] = True
        is_thunder = self._IsThunder()
        if meta.get("has_channeling") and is_thunder:
            print("===Thunder=== 雷雨天且已带原版引雷，跳过额外落雷 %s" % pid)
            return
        impact = self._ImpactPos(args)
        if impact is None:
            impact = self._EntityPos(pid, foot=True)
        if impact is None:
            print("===Thunder=== 无法获取落雷位置，忽略 %s" % pid)
            return
        dim = self._EntityDim(pid, meta.get("dim") or 0)
        self._SpawnLightning(impact, dim, meta.get("playerId"))
        print("===Thunder=== 落雷触发 %s 玩家=%s 位置=%s 维度=%s 雷雨=%s"
              % (pid, meta.get("playerId"), impact, dim, is_thunder))

    # ------------------------------------------------------------------ 伤害 ×1.5
    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        damage = _to_float(args.get("damage"))
        if damage is None or damage <= 0.0:
            return
        if not self._IsRainOrThunder():
            return
        srcId = args.get("srcId")
        projectileId = args.get("projectileId")
        cause = str(args.get("cause") or "").lower()
        hit = False
        reason = ""
        if projectileId is not None and str(projectileId) in self.mTridents:
            hit = True
            reason = "projectileId=%s" % (projectileId,)
        elif srcId is not None and str(srcId) in self.mTridents:
            hit = True
            reason = "srcId=%s" % (srcId,)
        elif cause == "entity_attack" and srcId and self._PlayerHoldsThunder(srcId):
            hit = True
            reason = "melee player=%s" % (srcId,)
        if not hit:
            return
        newDamage = damage * DAMAGE_MULTIPLIER
        args["damage"] = newDamage
        print("===Thunder=== 雨天/雷雨天伤害 x%.1f: %s -> %s (%s, entity=%s)"
              % (DAMAGE_MULTIPLIER, damage, newDamage, reason, args.get("entityId")))