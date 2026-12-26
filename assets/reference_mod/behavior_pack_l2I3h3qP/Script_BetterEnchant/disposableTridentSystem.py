# -*- coding: utf-8 -*-
"""三叉戟附魔「一次性用品？」服务端系统

效果：
- 普通附魔，只能附在三叉戟上，与激流互斥；
- 投出后落地方块或命中实体时：
  1. 对落点附近 3×3×3 范围内的其他生物造成 30 点无视护甲伤害（不会伤到投掷者）；
  2. 投出的三叉戟直接消失（不留下可拾取的原三叉戟）；
  3. 原地留下一本附魔书，记录原三叉戟上的全部原版附魔与自定义附魔；
  4. 如果原三叉戟带「忠诚」，这本附魔书会飞向投掷者并自动被拾取；背包满时留在脚边；
     飞回的附魔书实体设置为无敌（ImmuneDamage），不会被引雷、闪电或火焰损坏；
  5. 如果原三叉戟带原版「引雷」或自定义「落雷」，等雷击结束约 1.5 秒后再在落点生成附魔书，
     避免附魔书刚生成就被闪电打掉。

实现要点：
- ServerItemTryUseEvent / ItemReleaseUsingServerEvent 记录按右键蓄力时三叉戟的附魔快照；
- SpawnProjectileServerEvent 把快照和投出的三叉戟抛射物 id 绑定；
- ProjectileDoHitEffectEvent 在第一次命中/落地时结算一次；
- 伤害用 ActorDamageCause.Override（"override"，穿护甲、穿抗性、无视无敌帧），
  并在 ActuallyHurtServerEvent 里把本次伤害强制校正为 30，避免高级保护/软弱无力等再次改动；
- 附魔书通过 CreateEngineItemEntity 生成（带 enchantData + modEnchantData），
  忠诚时按 0.05s 间隔把附魔书实体移向投掷者，靠近后贴着玩家等待原版拾取。
"""
import math
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as common
except Exception:
    try:
        import enchantCommon as common
    except Exception:
        common = None

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
LEVEL_ID = serverApi.GetLevelId()

DISPOSABLE_ID = "disposable:disposable"
TRIDENT_ITEM = "minecraft:trident"
ENCHANTED_BOOK = "minecraft:enchanted_book"
NATIVE_LOYALTY = 31            # 原版附魔 ID：忠诚
NATIVE_CHANNELING = 32         # 原版附魔 ID：引雷
THUNDER_ID = "thunder:thunder_strike"
AOE_DAMAGE = 30.0
AOE_RADIUS = 1.5               # 3×3：中心 ±1.5 格
PENDING_TTL = 5.0              # 蓄力快照保留时间
TRIDENT_TTL = 20.0             # 抛射物登记超时，防止异常残留
FORCE_DAMAGE_WINDOW = 0.2      # 「强制 30 点」校正窗口（秒）
FORCE_TAG = "disposable_trident"
FLY_INTERVAL = 0.05
LIGHTNING_BOOK_DELAY = 1.5     # 带引雷/落雷时，等雷击结束后再生成附魔书
FLY_SPEED = 0.55               # 每 0.05s 移动 0.55 格（约 11 格/秒）
FLY_CATCH_DIST = 1.15
FLY_PICKUP_HOLD = 0.9          # 贴住玩家等待原版拾取的时间
FLY_TIMEOUT = 10.0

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


class DisposableTridentServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(DisposableTridentServerSystem, self).__init__(namespace, systemName)
        print("===Disposable=== 三叉戟附魔「一次性用品？」服务端系统加载成功")
        self.mPending = {}       # playerId -> {"native", "mod", "created"}
        self.mTridents = {}      # projectileId -> {"playerId", "native", "mod", "dim", "created"}
        self.mForce30 = {}       # entityId -> 过期时间
        self.mFlyingBooks = {}   # bookEntityId -> 飞行信息
        self.mTimerRunning = False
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

    def _Snapshot(self, item):
        """读取三叉戟上的全部附魔；没有「一次性用品？」或不是三叉戟则返回 None。"""
        if _item_name(item) != TRIDENT_ITEM:
            return None
        mod = _norm_mod((item or {}).get("modEnchantData"))
        hasDisposable = False
        for mid, lvl in mod:
            if mid == DISPOSABLE_ID and lvl > 0:
                hasDisposable = True
                break
        if not hasDisposable:
            return None
        native = _norm_native((item or {}).get("enchantData"))
        return {"native": native, "mod": mod, "created": time.time()}

    def _HasLoyalty(self, native):
        for eid, lvl in (native or []):
            if int(eid) == NATIVE_LOYALTY and int(lvl) > 0:
                return True
        return False

    def _HasLightning(self, native, mod):
        for eid, lvl in (native or []):
            if int(eid) == NATIVE_CHANNELING and int(lvl) > 0:
                return True
        for mid, lvl in (mod or []):
            if mid == THUNDER_ID and int(lvl) > 0:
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

    def _SetPos(self, entityId, pos):
        try:
            compFactory.CreatePos(entityId).SetPos((float(pos[0]), float(pos[1]), float(pos[2])))
            return True
        except Exception:
            return False

    def _EntityAlive(self, entityId):
        try:
            return compFactory.CreatePos(entityId).GetPos() is not None
        except Exception:
            return False

    def _IsLiving(self, entityId):
        try:
            attr = compFactory.CreateAttr(entityId)
            health = attr.GetAttrValue(serverApi.GetMinecraftEnum().AttrType.HEALTH)
            if health is None:
                return False
            return float(health) > 0.0
        except Exception:
            return False

    def _KillEntity(self, entityId):
        if not entityId:
            return False
        try:
            if self.DestroyEntity(entityId):
                return True
        except Exception:
            pass
        try:
            compFactory.CreateGame(LEVEL_ID).KillEntity(entityId)
            return True
        except Exception as e:
            print("===Disposable=== 移除实体失败 %s: %s" % (entityId, e))
            return False

    def _SetInvincible(self, entityId):
        """给飞回玩家的附魔书实体设置无敌，避免引雷/闪电/火焰把书毁掉。"""
        if not entityId:
            return False
        try:
            res = compFactory.CreateHurt(entityId).ImmuneDamage(True)
            ok = True if res is None else bool(res)
            if ok:
                print("===Disposable=== 附魔书已设置无敌 %s" % entityId)
            return ok
        except Exception as e:
            print("===Disposable=== 设置附魔书无敌失败 %s: %s" % (entityId, e))
            return False

    def _Tip(self, playerId, text):
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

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
                # 又按右键使用别的物品/普通三叉戟：清掉上一次残留的快照
                self.mPending.pop(key, None)
            return
        self.mPending[key] = snap
        print("===Disposable=== 记录三叉戟附魔快照 玩家=%s native=%s mod=%s"
              % (playerId, snap.get("native"), snap.get("mod")))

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
        # 松手时物品可能已被引擎扣掉，itemDict/held 缺附魔时保留 TryUse 的快照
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
        playerId = args.get("spawnerId") or args.get("spawner")
        pending = None
        if playerId:
            playerId = str(playerId)
            pending = self.mPending.pop(playerId, None)
        elif len(self.mPending) == 1:
            # 某些版本事件不带 spawnerId 时，用唯一的蓄力快照兜底
            playerId, pending = self.mPending.popitem()
        else:
            return
        now = time.time()
        # 事件触发时手上还是普通三叉戟（或普通三叉戟已扣完但按过右键）则不能套旧快照
        held = self._GetHeldItem(playerId)
        if _item_name(held) == TRIDENT_ITEM:
            fresh = self._Snapshot(held)
            if fresh is None:
                print("===Disposable=== 投出的不是一次性用品三叉戟，忽略 %s" % pid)
                return
            pending = fresh
        if not pending or now - float(pending.get("created") or 0) > PENDING_TTL:
            pending = self._Snapshot(held)
        if not pending:
            return
        dim = self._EntityDim(pid, self._EntityDim(playerId, 0))
        self.mTridents[str(pid)] = {
            "playerId": playerId,
            "native": pending.get("native") or [],
            "mod": pending.get("mod") or [],
            "dim": dim,
            "created": now,
        }
        print("===Disposable=== 已跟踪附魔三叉戟抛射物 %s 玩家=%s 维度=%s"
              % (pid, playerId, dim))

    # ------------------------------------------------------------------ 命中 / 落地结算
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

    def OnProjectileDoHitEffect(self, args):
        if not isinstance(args, dict):
            return
        pid = args.get("id")
        if not pid:
            return
        key = str(pid)
        meta = self.mTridents.pop(key, None)
        if meta is None:
            return
        now = time.time()
        if now - float(meta.get("created") or 0) > TRIDENT_TTL:
            print("===Disposable=== 三叉戟抛射物登记超时，忽略 %s" % pid)
            return
        impact = self._ImpactPos(args)
        if impact is None:
            impact = self._EntityPos(pid, foot=True)
        if impact is None:
            print("===Disposable=== 无法获取落点，忽略 %s" % pid)
            return
        playerId = meta.get("playerId")
        dim = self._EntityDim(pid, meta.get("dim") or 0)

        # 1) 让投出的三叉戟本体直接消失（连带阻止它变成可拾取状态）
        self._KillEntity(pid)
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(0.12, self._KillEntity, pid)
        except Exception:
            pass

        # 2) 范围真实伤害
        hitCount = self._AoeDamage(impact, playerId, pid, dim)

        # 3) 原地生成写有全部附魔的附魔书
        book = self._BuildBook(meta.get("native") or [], meta.get("mod") or [])
        loyal = self._HasLoyalty(meta.get("native") or [])
        hasLightning = self._HasLightning(meta.get("native") or [], meta.get("mod") or [])
        if hasLightning:
            # 带引雷/落雷时不能立刻生成附魔书，否则会被雷击打掉；等雷击结束再掉书
            print("===Disposable=== 三叉戟带引雷/落雷，%.1f 秒雷击结束后再掉落附魔书 %s"
                  % (LIGHTNING_BOOK_DELAY, pid))
            try:
                ok = compFactory.CreateGame(LEVEL_ID).AddTimer(
                    LIGHTNING_BOOK_DELAY, self._DelayedBookSpawn,
                    book, loyal, impact, dim, playerId, pid)
                if ok is False:
                    self._SpawnBook(book, loyal, impact, dim, playerId, pid)
            except Exception as e:
                print("===Disposable=== 延迟掉落附魔书定时器失败，改为立即生成: %s" % (e,))
                self._SpawnBook(book, loyal, impact, dim, playerId, pid)
        else:
            self._SpawnBook(book, loyal, impact, dim, playerId, pid)
        print("===Disposable=== 三叉戟命中/落地 %s 玩家=%s 落点=%s 范围伤害目标数=%d 忠诚=%s 引雷/落雷=%s"
              % (pid, playerId, impact, hitCount, loyal, hasLightning))

    def _DelayedBookSpawn(self, book, loyal, impact, dim, playerId, pid):
        print("===Disposable=== 雷击结束，开始掉落附魔书 %s" % pid)
        self._SpawnBook(book, loyal, impact, dim, playerId, pid)

    def _SpawnBook(self, book, loyal, impact, dim, playerId, pid):
        now = time.time()
        # 忠诚但实体创建失败时不先掉地上，避免兜底发放到背包时出现两本
        eid = self._SpawnBookEntity(book, impact, dim, not loyal)
        if loyal:
            if eid:
                invincible = self._SetInvincible(eid)
                self.mFlyingBooks[str(eid)] = {
                    "eid": eid,
                    "playerId": playerId,
                    "book": book,
                    "dim": dim,
                    "spawn": now,
                    "nearSince": 0.0,
                    "invincible": invincible,
                }
                self._EnsureTimer()
            else:
                self._GiveBookFallback(playerId, book, impact, dim)
        print("===Disposable=== 已掉落附魔书 %s 实体=%s 忠诚=%s 玩家=%s"
              % (pid, eid, loyal, playerId))

    def _AoeDamage(self, pos, playerId, pid, dim):
        ents = []
        start = (pos[0] - AOE_RADIUS, pos[1] - AOE_RADIUS, pos[2] - AOE_RADIUS)
        end = (pos[0] + AOE_RADIUS, pos[1] + AOE_RADIUS, pos[2] + AOE_RADIUS)
        try:
            gameComp = compFactory.CreateGame(LEVEL_ID)
            try:
                ents = gameComp.GetEntitiesInSquareArea(None, start, end, dim) or []
            except TypeError:
                ents = gameComp.GetEntitiesInSquareArea(None, start, end) or []
        except Exception as e:
            print("===Disposable=== 获取范围实体失败: %s" % (e,))
            ents = []
        hitCount = 0
        for eid in ents:
            if not eid:
                continue
            if str(eid) == str(playerId) or str(eid) == str(pid):
                continue
            if not self._IsLiving(eid):
                continue
            if self._DealTrueDamage(eid, playerId):
                hitCount += 1
        return hitCount

    def _DealTrueDamage(self, entityId, playerId):
        now = time.time()
        key = str(entityId)
        self.mForce30[key] = now + FORCE_DAMAGE_WINDOW
        ok = False
        try:
            # "override"：非正常伤害，穿护甲/抗性/无敌帧
            res = compFactory.CreateHurt(entityId).Hurt(
                AOE_DAMAGE, "override", playerId, None, False)
            ok = True if res is None else bool(res)
        except Exception as e:
            print("===Disposable=== override 伤害失败 %s: %s" % (entityId, e))
            ok = False
        if not ok:
            try:
                compFactory.CreateHurt(entityId).Hurt(
                    AOE_DAMAGE, "custom", playerId, None, False, FORCE_TAG)
            except Exception as e:
                print("===Disposable=== custom 伤害兜底失败 %s: %s" % (entityId, e))
                self.mForce30.pop(key, None)
                return False
        print("===Disposable=== 范围真实伤害 %s -> %s 点（来源玩家 %s）"
              % (entityId, AOE_DAMAGE, playerId))
        return True

    def OnActuallyHurt(self, args):
        """把本次范围伤害校正为固定 30 点，避免高级保护/软弱无力等再次缩放。"""
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId")
        if entityId is None:
            return
        key = str(entityId)
        expiry = self.mForce30.get(key)
        if expiry is None:
            return
        now = time.time()
        if now > expiry:
            self.mForce30.pop(key, None)
            return
        cause = str(args.get("cause") or "").lower()
        if cause not in ("override", "custom"):
            return
        self.mForce30.pop(key, None)
        try:
            args["damage"] = AOE_DAMAGE
            print("===Disposable=== ActuallyHurt 校正 %s 实际伤害为 %s"
                  % (entityId, AOE_DAMAGE))
        except Exception:
            pass

    # ------------------------------------------------------------------ 附魔书
    def _BuildBook(self, native, mod):
        book = {
            "newItemName": ENCHANTED_BOOK,
            "newItemAuxValue": 0,
            "count": 1,
        }
        if native:
            book["enchantData"] = [(int(eid), int(lvl)) for eid, lvl in native]
        if mod:
            book["modEnchantData"] = [(str(mid), int(lvl)) for mid, lvl in mod]
        if common:
            common.apply_book_tips(book)
        return book

    def _SpawnBookEntity(self, book, impact, dim, allowLevelFallback=True):
        spawnPos = (float(impact[0]), float(impact[1]) + 0.35, float(impact[2]))
        eid = None
        try:
            eid = self.CreateEngineItemEntity(book, dim, spawnPos)
        except Exception as e:
            print("===Disposable=== 生成附魔书实体异常: %s" % (e,))
        if eid:
            print("===Disposable=== 生成附魔书实体 %s 位置=%s 内容=%s"
                  % (eid, spawnPos, book))
            return eid
        if not allowLevelFallback:
            return None
        try:
            ok = compFactory.CreateItem(LEVEL_ID).SpawnItemToLevel(book, dim, spawnPos)
            print("===Disposable=== 附魔书兜底掉落 %s -> %s" % (book, ok))
        except Exception as e:
            print("===Disposable=== 附魔书掉落兜底失败: %s" % (e,))
        return None

    def _GiveBookFallback(self, playerId, book, impact, dim):
        """忠诚附魔书实体创建失败时：优先直接发进背包，不行再掉在玩家脚边。"""
        try:
            ok = compFactory.CreateItem(playerId).SpawnItemToPlayerInv(book, playerId)
            if ok:
                print("===Disposable=== 忠诚附魔书直接发放背包 玩家=%s" % playerId)
                return
        except Exception:
            pass
        pos = self._EntityPos(playerId, foot=True) or impact
        try:
            compFactory.CreateItem(LEVEL_ID).SpawnItemToLevel(book, dim, pos)
        except Exception:
            pass

    # ------------------------------------------------------------------ 忠诚附魔书飞回玩家
    def _PlayerPos(self, playerId):
        if not playerId:
            return None
        return self._EntityPos(playerId, foot=True)

    def _EnsureTimer(self):
        if self.mTimerRunning:
            return
        self.mTimerRunning = True
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(FLY_INTERVAL, self._Tick)
        except Exception as e:
            self.mTimerRunning = False
            print("===Disposable=== 飞行定时器启动失败: %s" % (e,))

    def _Tick(self):
        self.mTimerRunning = False
        now = time.time()
        for key in list(self.mFlyingBooks.keys()):
            info = self.mFlyingBooks.get(key)
            if not info:
                continue
            eid = info.get("eid")
            if not self._EntityAlive(eid):
                # 已经被玩家/其他方式拾取，停止跟踪，绝不重复发放
                print("===Disposable=== 忠诚附魔书已被拾取/消失 %s" % eid)
                self.mFlyingBooks.pop(key, None)
                continue
            if not info.get("invincible"):
                info["invincible"] = self._SetInvincible(eid)
            if now - float(info.get("spawn") or now) > FLY_TIMEOUT:
                print("===Disposable=== 忠诚附魔书飞行超时，留在原地 %s" % eid)
                self.mFlyingBooks.pop(key, None)
                continue
            ppos = self._PlayerPos(info.get("playerId"))
            if not ppos:
                self.mFlyingBooks.pop(key, None)
                continue
            epos = self._EntityPos(eid, foot=False)
            if not epos:
                self.mFlyingBooks.pop(key, None)
                continue
            tx = ppos[0]
            ty = ppos[1] + 0.8
            tz = ppos[2]
            dx = tx - epos[0]
            dy = ty - epos[1]
            dz = tz - epos[2]
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
            if dist <= FLY_CATCH_DIST:
                if not info.get("nearSince"):
                    info["nearSince"] = now
                if now - float(info.get("nearSince") or now) > FLY_PICKUP_HOLD:
                    # 玩家背包满了，原版拾取不了：留在玩家脚边
                    self._SetPos(eid, (ppos[0], ppos[1] + 0.5, ppos[2]))
                    print("===Disposable=== 忠诚附魔书无法被拾取，留在玩家脚边 %s" % eid)
                    self.mFlyingBooks.pop(key, None)
                    continue
                self._SetPos(eid, (ppos[0], ppos[1] + 0.6, ppos[2]))
                try:
                    compFactory.CreateActorMotion(eid).SetMotion((0.0, 0.0, 0.0))
                except Exception:
                    pass
                continue
            step = FLY_SPEED
            if dist < step:
                step = dist
            nx = epos[0] + dx / dist * step
            ny = epos[1] + dy / dist * step
            nz = epos[2] + dz / dist * step
            self._SetPos(eid, (nx, ny, nz))
            try:
                compFactory.CreateActorMotion(eid).SetMotion((0.0, 0.0, 0.0))
            except Exception:
                pass
        if self.mFlyingBooks:
            self._EnsureTimer()