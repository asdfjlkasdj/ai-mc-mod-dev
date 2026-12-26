# -*- coding: utf-8 -*-
"""弓类武器服务端逻辑

- 三发弓（triple_bow:bow）：一次射 3 支箭，耗 3 支箭
- 进阶金属弓（metal_bow:*）：一次射 1 支箭，伤害按材质加成，金弓满蓄 0.5 秒
- 长按右键蓄力（物品 json 里配了 minecraft:use_duration），松手时按蓄力时长换算
- 每次射击扣 1 点耐久；附魔（快速拉弓/万箭齐发/无尽/力量/冲击/火矢/耐久）通用
"""
import math
import random
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as questCommon
except ImportError:
    import enchantCommon as questCommon

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

TRIPLE_BOW = "triple_bow:bow"
VANILLA_BOW = "minecraft:bow"
ARROW = "minecraft:arrow"
ARROW_COST = 3
QUICK_DRAW_ID = "quickdraw:quick_draw"   # 自定义附魔：快速拉弓
ARROW_RAIN_ID = "quickdraw:arrow_rain"   # 自定义附魔：万箭齐发
INFINITY_ID = "quickdraw:infinity"       # 自定义附魔：无尽
POWER_ID = "quickdraw:bow_power"             # 自定义附魔：力量（复刻原版）
PUNCH_ID = "quickdraw:bow_punch"             # 自定义附魔：冲击（复刻原版）
FLAME_ID = "quickdraw:bow_flame"             # 自定义附魔：火矢（复刻原版）
UNBREAKING_ID = "quickdraw:bow_unbreaking"   # 自定义附魔：耐久（复刻原版）
BURST_ID = "quickdraw:burst"                 # 自定义附魔：连发（弩）
WEAKNESS_ID = "weakness:weakness"             # 自定义诅咒附魔：软弱无力（造成的伤害减半）

# 金属弓：物品 ID -> (伤害加成, 满蓄 tick, 中文名)
METAL_BOWS = questCommon.METAL_BOWS
BOW_ITEM_IDS = questCommon.BOW_ITEM_IDS

# 弩：物品 ID -> (伤害加成, 满装填 tick, 中文名)
CROSSBOWS = questCommon.CROSSBOWS
CROSSBOW_ITEM_IDS = questCommon.CROSSBOW_ITEM_IDS
# 已上弦版本 -> 本体；上弦后手上换成前者，贴图就是满弦那一帧
CROSSBOW_CHARGED = questCommon.CROSSBOW_CHARGED
CROSSBOW_CHARGED_IDS = questCommon.CROSSBOW_CHARGED_IDS
CROSSBOW_CHARGED_OF = questCommon.CROSSBOW_CHARGED_OF
RANGED_ITEM_IDS = BOW_ITEM_IDS + CROSSBOW_ITEM_IDS + CROSSBOW_CHARGED_IDS

# 引擎拿不到真实耐久时的兜底值，必须和物品 json 的 max_damage 一致
DEFAULT_DURABILITY = {
    "triple_bow:bow": 384,
    "metal_bow:iron_bow": 384,
    "metal_bow:gold_bow": 192,
    "metal_bow:diamond_bow": 768,
    "metal_bow:obsidian_bow": 1024,
    "metal_crossbow:iron_crossbow": 512,
    "metal_crossbow:gold_crossbow": 256,
    "metal_crossbow:diamond_crossbow": 896,
    "metal_crossbow:netherite_crossbow": 1152,
    "metal_crossbow:iron_crossbow_charged": 512,
    "metal_crossbow:gold_crossbow_charged": 256,
    "metal_crossbow:diamond_crossbow_charged": 896,
    "metal_crossbow:netherite_crossbow_charged": 1152,
}
# 连发的间隔（秒）：每支之间 0.05 秒，看起来是一支一支连射出去
BURST_INTERVAL = 0.05

MIN_CHARGE_TICK = 0          # 轻点也允许射出（避免判错时完全没反应）
FULL_CHARGE_TICK = 20        # 三发弓满蓄力 1 秒（和原版弓一致）
USE_DURATION = 72000         # 必须和物品 json 的 minecraft:use_duration 一致
SPREAD_PITCH_DEGREE = 2.0    # 上方那支 +2°、下方那支 -2°，中间平射
BASE_SPEED = 1.2             # 未满蓄力的初速（格/tick）
MAX_SPEED = 3.0              # 满蓄力初速


class WeaponServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(WeaponServerSystem, self).__init__(namespace, systemName)
        print("===Weapon=== 三发弓服务端系统加载成功")
        self.mLastShotTick = {}
        self.mLastFireTime = 0.0
        # 箭 id -> (冲击等级, 火矢等级)，命中时用来补击退/点燃
        self.mArrowMeta = {}
        # 万箭齐发 / 补射出来的箭：不许捡，落地几秒后自动销毁
        self.mBonusArrows = set()
        # 弩：已上好弦的玩家 -> (物品名, 上弦时间)
        self.mCharged = {}
        # 弩：上弦/发射动作去重（服务端松手事件和客户端请求可能同时到）
        self.mLastBolt = {}
        # 弩发射去重（客户端请求 + 引擎松手可能各来一次）
        self.mLastFireShot = {}
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ItemReleaseUsingServerEvent",
            self,
            self.OnItemReleaseUsing
        )
        # 已上弦的弩：按下右键立即发射（不依赖松手事件，避免引擎不抛 release）
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ServerItemTryUseEvent",
            self,
            self.OnTryUseItem
        )
        # 手机端引擎的松手事件不一定触发，客户端会直接发这个事件过来
        self.ListenForEvent(
            questCommon.MOD_NAME,
            questCommon.CLIENT_SYSTEM_NAME,
            questCommon.WEAPON_SHOOT_EVENT,
            self,
            self.OnShootRequest
        )
        # 箭命中：冲击补击退、火矢补点燃
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ProjectileDoHitEffectEvent",
            self,
            self.OnProjectileHit
        )
        # 分裂箭落在地上不许捡（否则配『无尽』能无限回收刷箭）
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "PlayerPickupArrowServerEvent",
            self,
            self.OnPickupArrow
        )
        # 弩的上弦状态跟着人走：死亡、下线都要清掉
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "PlayerDieServerEvent",
            self,
            self.OnPlayerDie
        )
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "PlayerLeaveServerEvent",
            self,
            self.OnPlayerLeave
        )

    def OnPickupArrow(self, args):
        if not isinstance(args, dict):
            return
        if str(args.get("arrowId")) in self.mBonusArrows:
            args["cancel"] = True
            args["pickupDelay"] = 97813
            print("===Weapon=== 分裂箭禁止拾取 %s" % (args.get("arrowId"),))

    def _MarkBonusArrow(self, arrowId):
        if len(self.mBonusArrows) > 400:
            self.mBonusArrows.clear()
        self.mBonusArrows.add(str(arrowId))

    def _RegisterArrowOwner(self, arrowId, playerId, crit=False):
        """把自己射出的箭登记到伤害系统，这样箭命中的伤害也能算作玩家自己打的。"""
        try:
            dmgSys = serverApi.GetSystem(questCommon.MOD_NAME,
                                         questCommon.DAMAGE_SERVER_SYSTEM_NAME)
            if dmgSys is not None:
                dmgSys.RememberArrow(str(arrowId), str(playerId), crit)
        except Exception:
            pass

    def _KillArrow(self, arrowId):
        try:
            compFactory.CreateGame(serverApi.GetLevelId()).KillEntity(arrowId)
        except Exception:
            pass
        self.mBonusArrows.discard(str(arrowId))

    def OnProjectileHit(self, args):
        """箭命中实体：按发射时记录的附魔补击退 / 点燃。"""
        if not isinstance(args, dict):
            return
        aid = str(args.get("id"))
        if aid in self.mBonusArrows:
            # 落地后留 3 秒给人看，然后自动消失
            try:
                compFactory.CreateGame(serverApi.GetLevelId()).AddTimer(
                    3.0, self._KillArrow, aid)
            except Exception:
                pass
        meta = self.mArrowMeta.pop(aid, None)
        if not meta:
            return
        if args.get("hitTargetType") != "ENTITY":
            return
        targetId = args.get("targetId")
        if not targetId:
            return
        punchLv, flameLv = meta
        try:
            if flameLv > 0:
                compFactory.CreateAttr(targetId).SetEntityOnFire(5, 1)
                print("===Weapon=== 火矢点燃 %s" % (targetId,))
        except Exception:
            print("===Weapon=== 火矢点燃失败")
        try:
            if punchLv > 0:
                tPos = compFactory.CreatePos(targetId).GetFootPos()
                srcId = args.get("srcId")
                if srcId:
                    sPos = compFactory.CreatePos(srcId).GetFootPos()
                else:
                    sPos = (tPos[0] - 1.0, tPos[1], tPos[2])
                dx = tPos[0] - sPos[0]
                dz = tPos[2] - sPos[2]
                length = math.sqrt(dx * dx + dz * dz)
                if length < 0.001:
                    dx, dz, length = 1.0, 0.0, 1.0
                k = 0.55 * punchLv
                compFactory.CreateActorMotion(targetId).SetMotion(
                    (dx / length * k, 0.36, dz / length * k))
                print("===Weapon=== 冲击击退 lv=%s" % (punchLv,))
        except Exception:
            print("===Weapon=== 冲击击退失败")

    def OnShootRequest(self, args):
        """客户端松手：客户端只报按住多久（秒），蓄满要多久由弓决定。"""
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        # 已上弦弩：客户端在「再次按下使用」时就会发请求（PC 右键/手机使用都走这里），
        # 与按住时长无关，直接扣扳机；发射自身有 0.25 秒去重。
        heldName = self._GetHeldName(playerId)
        if heldName in CROSSBOW_CHARGED_IDS:
            print("===Weapon=== 客户端按下 charged 弩，请求发射")
            self._FireCrossbow(playerId, heldName)
            return
        duration = args.get("duration")
        if duration is None:
            held = self._GetHeldName(playerId)
            duration = float(self._FillTick(held)) / 20.0
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            duration = 1.0
        print("===Weapon=== 客户端请求发射 duration=%.3f" % (duration,))
        self._FireByDuration(playerId, duration)

    # ------------------------------------------------------------------
    # 已上弦弩：按下即射
    # ------------------------------------------------------------------
    def OnTryUseItem(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        itemDict = args.get("itemDict") or {}
        itemName = itemDict.get("itemName") or itemDict.get("newItemName")
        if not itemName:
            itemName = self._GetHeldName(playerId)
        # 只拦截「已上弦」弩的按下；未上弦弩要保留引擎正常蓄力，不能 cancel。
        if itemName in CROSSBOW_CHARGED_IDS:
            try:
                args["cancel"] = True
            except Exception:
                pass
            print("===Weapon=== charged 按下，请求发射 %s" % itemName)
            self._FireCrossbow(playerId, itemName)

    # ------------------------------------------------------------------
    # 松手：判定三连发
    # ------------------------------------------------------------------
    def OnItemReleaseUsing(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        # 官方文档：「如果要在该事件的回调中修改当前使用槽位的物品，需设置 changeItem 为 True，
        # 否则将修改物品失败，例如修改耐久度或者替换成新物品」。以前「拉满换不上带箭贴图」
        # 就是缺了这个开关。
        try:
            args["changeItem"] = True
        except Exception:
            pass

        itemDict = args.get("itemDict") or {}
        if not itemDict:
            itemDict = self._GetHeldItem(playerId) or {}
        itemName = itemDict.get("itemName") or itemDict.get("newItemName")

        # 原版弓：引擎自己射一支，我们只在「万箭齐发」生效时补射分裂的那几支
        if itemName == VANILLA_BOW:
            self._OnVanillaBowRelease(playerId, itemDict, args)
            return

        if itemName not in RANGED_ITEM_IDS:
            return

        # 已上弦弩的松手不发射：发射只由「上弦之后的一次新按下」触发
        # （ServerItemTryUseEvent 或客户端按下上报）。这样拉满上弦那一次按压的
        # 松手无论什么时候松开，都不会把箭带出去，手机端也不会吞掉第一次点击。
        if itemName in CROSSBOW_CHARGED_IDS:
            return

        # 未上弦弩：服务端松手事件按「帧」给出蓄力时长（use_duration/durationLeft
        # 单位都是帧，每秒 20 帧），直接和该弩满蓄帧数比较，作为客户端计时之外的兜底。
        if itemName in CROSSBOW_ITEM_IDS:
            ticks = self._UsedTicks(args)
            if ticks is None:
                return
            chargeTick = CROSSBOWS.get(itemName, (0.0, 25))[1] or 25
            ratio = float(ticks) / float(chargeTick)
            print("===Weapon=== 弩松手 按住 %s 帧 ratio=%.2f" % (ticks, ratio))
            self._CrossbowHandle(playerId, itemName, ratio)
            return

        # 其他自定义弓仍以客户端真实秒计时（WEAPON_SHOOT_EVENT）为准。
        return

    def _UsedTicks(self, args):
        """这一下按住了多少「帧」；拿不到可信值返回 None。

        官方文档：minecraft:use_duration 单位是帧（每秒 20 帧），默认 72000；
        ItemReleaseUsing 里的 durationLeft / maxUseDuration 同为帧，
        maxUseDuration - durationLeft 即已蓄力帧数。物品没配蓄力组件时 left 为负。
        """
        if "durationLeft" not in args:
            return None
        try:
            left = float(args.get("durationLeft"))
        except (TypeError, ValueError):
            return None
        if left < 0.0:
            return None
        try:
            total = float(args.get("maxUseDuration") or 0)
        except (TypeError, ValueError):
            total = 0.0
        if total <= 0.0:
            total = float(USE_DURATION)
        ticks = total - left
        if ticks < 0.0:
            return 0.0
        return ticks

    def _FireByDuration(self, playerId, duration):
        """按「按住多少秒」换算成该弓的蓄力比例：金弓 0.5 秒就满，其余 1 秒。"""
        itemDict = self._GetHeldItem(playerId) or {}
        itemName = itemDict.get("itemName") or itemDict.get("newItemName")
        if itemName in CROSSBOW_ITEM_IDS or itemName in CROSSBOW_CHARGED_IDS:
            self._CrossbowRelease(playerId, itemName, duration)
            return
        chargeTick = FULL_CHARGE_TICK
        if itemName in METAL_BOWS:
            chargeTick = METAL_BOWS[itemName][1]
        fullSeconds = float(chargeTick) / 20.0
        if fullSeconds <= 0.0:
            fullSeconds = 1.0
        rawRatio = float(duration) / fullSeconds
        print("===Weapon=== %s 满蓄 %.2f 秒 raw=%.2f" % (itemName, fullSeconds, rawRatio))
        self._Fire(playerId, rawRatio, itemName)

    def _Fire(self, playerId, rawRatio, itemName=None):
        """真正的发射：查手持、扣箭、发射、扣耐久。两个入口共用，带去重。
        rawRatio 是"实际按住的时长 / 该弓满蓄时长"，附魔会把它放大后再算蓄力。
        """
        now = time.time()
        if now - self.mLastFireTime < 0.25:
            return
        itemDict = self._GetHeldItem(playerId) or {}
        held = itemDict.get("itemName") or itemDict.get("newItemName")
        if itemName is None:
            itemName = held
        if not itemName or itemName != held:
            print("===Weapon=== 手持已变（%s / %s），跳过" % (itemName, held))
            return
        if itemName not in RANGED_ITEM_IDS:
            print("===Weapon=== 手持不是弓/弩，跳过")
            return
        self.mLastFireTime = now

        # 弩不走「松手就射」，而是拉弦 -> 上弦 -> 再点发射
        if itemName in CROSSBOW_ITEM_IDS or itemName in CROSSBOW_CHARGED_IDS:
            self._CrossbowHandle(playerId, itemName, rawRatio)
            return

        isTriple = (itemName == TRIPLE_BOW)
        isCrossbow = itemName in CROSSBOWS
        arrowCost = ARROW_COST if isTriple else 1
        bonus = 0.0
        if itemName in METAL_BOWS:
            bonus = float(METAL_BOWS[itemName][0])
        elif isCrossbow:
            bonus = float(CROSSBOWS[itemName][0])

        try:
            rawRatio = float(rawRatio)
        except (TypeError, ValueError):
            rawRatio = 1.0

        # 快速拉弓：I 级 -30%（0.7s），II 级 -50%（0.5s），III 级 -90%（0.1s）
        lv = self._QuickDrawLevel(playerId)
        reduce = 0.0
        if lv >= 1 and lv <= 3:
            reduce = (0.3, 0.5, 0.9)[lv - 1]
        ratio = rawRatio
        if reduce > 0.0:
            ratio = rawRatio / (1.0 - reduce)
        if ratio > 1.0:
            ratio = 1.0
        if ratio < 0.05:
            ratio = 0.05
        print("===Weapon=== 发射 %s raw=%.2f 附魔lv=%s ratio=%.2f"
              % (itemName, rawRatio, lv, ratio))

        # 箭够不够（创造模式不消耗箭，方便测试）
        # 无限：和原版一样，不消耗箭，但背包里至少要有 1 支才能射
        if not self._IsCreative(playerId):
            if self._ModEnchLevel(playerId, INFINITY_ID) > 0:
                if not self._HasArrows(playerId, 1):
                    self._Tip(playerId, u"§c无限附魔也需要背包里有 1 支箭")
                    print("===Weapon=== 无限但无箭")
                    return
            else:
                if not self._HasArrows(playerId, arrowCost):
                    if isTriple:
                        self._Tip(playerId, u"§c三发弓需要 3 支箭")
                    else:
                        self._Tip(playerId, u"§c背包里没有箭")
                    print("===Weapon=== 箭不足")
                    return
                if not self._TakeArrows(playerId, arrowCost):
                    print("===Weapon=== 扣箭失败")
                    return

        powerLv = self._ModEnchLevel(playerId, POWER_ID)
        punchLv = self._ModEnchLevel(playerId, PUNCH_ID)
        flameLv = self._ModEnchLevel(playerId, FLAME_ID)
        unbLv = self._ModEnchLevel(playerId, UNBREAKING_ID)
        if powerLv or punchLv or flameLv or unbLv:
            print("===Weapon=== 原版系附魔 力量=%s 冲击=%s 火矢=%s 耐久=%s"
                  % (powerLv, punchLv, flameLv, unbLv))
        rainLv = self._ArrowRainLevel(playerId)
        if isTriple:
            self._ShootTriple(playerId, ratio, rainLv, powerLv, punchLv, flameLv)
        elif isCrossbow:
            burstLv = self._BurstLevel(playerId)
            if burstLv:
                print("===Weapon=== 连发 lv=%s" % (burstLv,))
            self._ShootCrossbow(playerId, ratio, burstLv, powerLv, punchLv, flameLv, bonus)
        else:
            self._ShootOne(playerId, ratio, rainLv, powerLv, punchLv, flameLv, bonus)
        if not isCrossbow:
            self._PlaySound(playerId, questCommon.BOW_SOUND)
        self._DamageBow(playerId, unbLv, itemName)

    def _PlaySound(self, playerId, sound):
        try:
            self.NotifyToClient(playerId, questCommon.SOUND_EVENT, {
                "sound": sound,
                "entityId": playerId,
            })
        except Exception as e:
            print("===Weapon=== 播放音效 %s 失败: %s" % (sound, e))

    def _QuickDrawLevel(self, playerId):
        return self._ModEnchLevel(playerId, QUICK_DRAW_ID)

    def _ArrowRainLevel(self, playerId):
        return self._ModEnchLevel(playerId, ARROW_RAIN_ID)

    def _BurstLevel(self, playerId):
        return self._ModEnchLevel(playerId, BURST_ID)

    def _ModEnchLevel(self, playerId, enchId):
        """读主手弓上某个自定义附魔的等级，没有则返回 0。
        实测 itemDict 里的字段是 modEnchantData: [('quickdraw:quick_draw', 3)]
        """
        item = self._GetHeldItem(playerId) or {}
        for key in ("modEnchantData", "modEnch", "mod_ench", "modEnchant", "ench", "enchant"):
            if key in item:
                lv = self._ScanEnch(item.get(key), enchId)
                if lv:
                    print("===Weapon=== 读到附魔 %s lv=%s（来自 %s）" % (enchId, lv, key))
                    return lv
        return 0

    def _ScanEnch(self, container, enchId):
        """兼容 [('id', lvl)] / [{id,lvl}] / {id:lvl} / 单条 dict。"""
        if isinstance(container, (list, tuple)):
            # 形如 ('quickdraw:quick_draw', 3)
            if len(container) == 2 and isinstance(container[0], basestring) \
                    and str(container[0]) == enchId:
                try:
                    return int(container[1])
                except (TypeError, ValueError):
                    return 1
            for ench in container:
                lv = self._ScanEnch(ench, enchId)
                if lv:
                    return lv
            return 0
        if isinstance(container, dict):
            for k, v in container.items():
                if str(k) == enchId:
                    try:
                        return int(v)
                    except (TypeError, ValueError):
                        return 1
            eid = container.get("id") or container.get("identifier") or container.get("modEnchant") or ""
            if eid and enchId in str(eid):
                try:
                    return int(container.get("lvl") or container.get("level") or 1)
                except (TypeError, ValueError):
                    return 1
        return 0

    def _FillTick(self, itemName):
        """这把武器「拉满」要多少 tick。弩要 25，金弩 13，金弓 10，其余弓 20。"""
        if itemName in CROSSBOWS:
            return CROSSBOWS[itemName][1] or 25
        if itemName in METAL_BOWS:
            return METAL_BOWS[itemName][1] or FULL_CHARGE_TICK
        if itemName in CROSSBOW_CHARGED_IDS:
            base = CROSSBOW_CHARGED.get(itemName)
            if base in CROSSBOWS:
                return CROSSBOWS[base][1] or 25
        return FULL_CHARGE_TICK

    def _LegacyUsedTicks(self, args, fallback=None):
        """旧实现，已停用。durationLeft 的单位是秒不是 tick，用它减 USE_DURATION
        会算出小 20 倍的「按住时长」，导致拉满也判成没拉满。
        统一走 _UsedSeconds。"""
        if fallback is None:
            fallback = FULL_CHARGE_TICK
        return fallback

    def _IsCreative(self, playerId):
        try:
            gameType = compFactory.CreatePlayer(playerId).GetPlayerGameType()
        except Exception:
            return False
        return gameType in (1, "1", "creative", "Creative")

    def _GetHeldItem(self, playerId):
        try:
            itemComp = compFactory.CreateItem(playerId)
            carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
            return itemComp.GetEntityItem(carried, 0, True)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # 箭的检查与扣除
    # ------------------------------------------------------------------
    def _CollectArrowSlots(self, playerId):
        """返回 [(slot, count), ...]，只统计背包里的普通箭。"""
        result = []
        try:
            itemComp = compFactory.CreateItem(playerId)
            invType = serverApi.GetMinecraftEnum().ItemPosType.INVENTORY
            for slot in range(36):
                item = itemComp.GetPlayerItem(invType, slot, True)
                if not item:
                    continue
                if (item.get("itemName") or item.get("newItemName")) != ARROW:
                    continue
                try:
                    count = int(item.get("count", 0) or 0)
                except (TypeError, ValueError):
                    count = 0
                if count > 0:
                    result.append((slot, count))
        except Exception:
            pass
        return result

    def _HasArrows(self, playerId, need):
        total = 0
        for _slot, count in self._CollectArrowSlots(playerId):
            total += count
            if total >= need:
                return True
        return False

    def _TakeArrows(self, playerId, need):
        slots = self._CollectArrowSlots(playerId)
        total = sum(count for _slot, count in slots)
        if total < need:
            return False

        plan = []
        left = need
        for slot, count in slots:
            if left <= 0:
                break
            take = min(count, left)
            plan.append((slot, count - take))
            left -= take

        try:
            itemComp = compFactory.CreateItem(playerId)
            for slot, remaining in plan:
                itemComp.SetInvItemNum(slot, remaining)
        except Exception:
            return False
        return True

    # ------------------------------------------------------------------
    # 发射
    # ------------------------------------------------------------------
    def _ShootTriple(self, playerId, ratio, rainLv=0, powerLv=0, punchLv=0, flameLv=0):
        """三发弓：上下各偏 5°，一次三支。"""
        self._ShootVolley(playerId, ratio, (-1, 0, 1), rainLv, powerLv, punchLv, flameLv, 0.0)

    def _ShootOne(self, playerId, ratio, rainLv=0, powerLv=0, punchLv=0, flameLv=0, bonus=0.0):
        """金属弓：只射一支，伤害按材质加成。"""
        self._ShootVolley(playerId, ratio, (0,), rainLv, powerLv, punchLv, flameLv, bonus)

    def _CrossbowRelease(self, playerId, itemName, seconds):
        """弩松手：金弩 0.65 秒满弦，其余 1.25 秒满弦。seconds 是真实按住秒数。"""
        chargeTick = 25
        if itemName in CROSSBOWS:
            chargeTick = CROSSBOWS[itemName][1] or 25
        elif itemName in CROSSBOW_CHARGED_IDS:
            base = CROSSBOW_CHARGED.get(itemName)
            if base in CROSSBOWS:
                chargeTick = CROSSBOWS[base][1] or 25
        fullSeconds = float(chargeTick) / 20.0
        if fullSeconds <= 0.0:
            fullSeconds = 1.25
        rawRatio = float(seconds) / fullSeconds
        self._CrossbowHandle(playerId, itemName, rawRatio)

    def _CrossbowHandle(self, playerId, itemName, rawRatio):
        now = time.time()

        held = self._GetHeldItem(playerId) or {}
        name = held.get("itemName") or held.get("newItemName")
        if not name:
            return
        # 事件里的 itemDict 可能是「按下那一刻」的，跟现在手里的本体/已上弦版可能差一个 ID
        sameFamily = (name == itemName
                      or CROSSBOW_CHARGED.get(name) == itemName
                      or CROSSBOW_CHARGED.get(itemName) == name)
        if not sameFamily:
            return
        itemName = name

        # 已经上弦的弩：若有路径把它送到这里（理论上发射都走 _FireCrossbow），
        # 直接按扣扳机处理，发射自身有 0.25 秒去重。
        if itemName in CROSSBOW_CHARGED_IDS:
            self._FireCrossbow(playerId, itemName)
            return

        # 手里是本体弩：统一走蓄力判定。不再因残留的 mCharged 提前吞操作，
        # 否则一次异常的上弦记录会让这把弩再也拉不满。
        # 还没上弦：要按住到满弦
        lv = self._QuickDrawLevel(playerId)
        reduce = 0.0
        if lv >= 1 and lv <= 3:
            reduce = (0.3, 0.5, 0.9)[lv - 1]
        need = 1.0 - reduce
        try:
            rawRatio = float(rawRatio)
        except (TypeError, ValueError):
            rawRatio = 0.0
        print("===Weapon=== 弩拉弦 raw=%.2f need=%.2f" % (rawRatio, need))
        # 和原版一样：必须真的按到满弦才上弦，差一点都不行。
        if rawRatio < need:
            # 短按/没拉满说明是一次新的空弦操作，清掉可能残留的上弦状态。
            self.mCharged.pop(playerId, None)
            return

        # 上弦去重：客户端松手事件和服务端 release 事件可能先后到达，
        # 0.4 秒内只允许真正上弦一次，否则会扣两次箭、换两次物品。
        if now - self.mLastBolt.get(playerId, 0.0) < 0.4:
            return
        self.mLastBolt[playerId] = now

        if not self._IsCreative(playerId):
            if self._ModEnchLevel(playerId, INFINITY_ID) > 0:
                if not self._HasArrows(playerId, 1):
                    self._Tip(playerId, u"§c无限附魔也需要背包里有 1 支箭")
                    return
            else:
                if not self._HasArrows(playerId, 1):
                    self._Tip(playerId, u"§c背包里没有箭")
                    print("===Weapon=== 弩上弦无箭")
                    return
                if not self._TakeArrows(playerId, 1):
                    print("===Weapon=== 弩上弦扣箭失败")
                    return

        # 上弦先扣 1 点耐久（在普通弩上扣，换物品时耐久会跟着带过去）
        unbLv = self._ModEnchLevel(playerId, UNBREAKING_ID)
        self._DamageBow(playerId, unbLv, itemName)

        # 换上「已上弦」版本：贴图固定显示满弦带箭，再点才发射
        chargedId = CROSSBOW_CHARGED_OF.get(itemName)
        swapped = False
        if chargedId:
            swapped = self._SwapHeld(playerId, chargedId)
        # 是否真正拉满：快速装填会降低「能上弦」的门槛，但暴击仍要求拉满。
        # 留一点计时容差，避免 0.99 这种边界抖动丢掉暴击。
        fullCrit = rawRatio >= 0.98
        # 状态：chargedId、上弦时间、是否满弦暴击。发射只由「之后的新按下」触发。
        self.mCharged[playerId] = (chargedId or itemName, now, fullCrit)
        if not swapped:
            print("===Weapon=== 上弦贴图切换未成功，但状态已记下 %s" % (itemName,))
        print("===Weapon=== 弩已上弦 %s -> %s swapped=%s crit=%s"
              % (itemName, chargedId, swapped, fullCrit))

    def _GetHeldName(self, playerId):
        item = self._GetHeldItem(playerId) or {}
        return item.get("itemName") or item.get("newItemName") or ""

    def _SwapHeld(self, playerId, newName):
        """把手持物品原地换成另一个 ID，耐久/附魔/自定义名都原样带过去。"""
        try:
            itemComp = compFactory.CreateItem(playerId)
            carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
            item = itemComp.GetEntityItem(carried, 0, True)
            if not item:
                return False
            newItem = {}
            for k, v in item.items():
                if k in ("itemName", "newItemName"):
                    continue
                newItem[k] = v
            newItem["newItemName"] = newName
            newItem["count"] = item.get("count", 1) or 1
            # 耐久：把引擎里的真实剩余值换算成「已损耗」，一起带过去
            try:
                cur = int(itemComp.GetItemDurability(carried, 0))
                maxD = int(itemComp.GetItemMaxDurability(carried, 0) or 0)
                if maxD > 0 and 0 <= cur <= maxD:
                    newItem["durability"] = maxD - cur
            except Exception:
                pass

            # 两个入口各试一次，每次试完都回读核对。
            # 注意 SetEntityItem 签名是 (posType, itemDict, slotPos)，
            # 物品字典在槽位前面，且没有第 4 个布尔参数（传了会抛参数数量错误）。
            for mode in ("set", "spawn"):
                try:
                    if mode == "set":
                        itemComp.SetEntityItem(carried, newItem, 0)
                    else:
                        levelItem = compFactory.CreateItem(serverApi.GetLevelId())
                        levelItem.SpawnItemToPlayerCarried(newItem, playerId)
                except Exception as e:
                    print("===Weapon=== 换物品(%s)抛错: %s" % (mode, e))
                    continue
                check = itemComp.GetEntityItem(carried, 0, True) or {}
                nowName = check.get("itemName") or check.get("newItemName")
                if nowName == newName:
                    if bool(check.get("modEnchantData")) != bool(item.get("modEnchantData")):
                        print("===Weapon=== 换物品后附魔丢了 %s" % (check.get("modEnchantData"),))
                    return True
                print("===Weapon=== 换物品(%s)没生效 %s -> %s" % (mode, newName, nowName))
            return False
        except Exception as e:
            print("===Weapon=== 换手持物品失败: %s" % (e,))
            return False

    def _FireCrossbow(self, playerId, itemName):
        """扣扳机：上弦时已经扣过箭和耐久，这里只负责把箭射出去。"""
        # 客户端请求和引擎松手事件可能先后到，0.25 秒内只认一次，防止一次点击射两支
        now = time.time()
        if now - self.mLastFireShot.get(playerId, 0.0) < 0.25:
            return
        self.mLastFireShot[playerId] = now
        fireInfo = self.mCharged.pop(playerId, None)
        # 满弦上弦的弩这一发射击暴击（伤害 ×1.5、金色伤害数字）
        crit = bool(fireInfo and len(fireInfo) >= 3 and fireInfo[2])
        held = self._GetHeldItem(playerId) or {}
        name = held.get("itemName") or held.get("newItemName")
        if not name:
            return
        if not (name == itemName
                or CROSSBOW_CHARGED.get(name) == itemName
                or CROSSBOW_CHARGED.get(itemName) == name):
            print("===Weapon=== 弩发射：手上不是同一把弩了")
            return
        itemName = name
        baseName = CROSSBOW_CHARGED.get(itemName, itemName)
        bonus = 0.0
        if baseName in CROSSBOWS:
            bonus = float(CROSSBOWS[baseName][0])
        powerLv = self._ModEnchLevel(playerId, POWER_ID)
        punchLv = self._ModEnchLevel(playerId, PUNCH_ID)
        flameLv = self._ModEnchLevel(playerId, FLAME_ID)
        burstLv = self._BurstLevel(playerId)
        if burstLv:
            print("===Weapon=== 连发 lv=%s" % (burstLv,))
        self._ShootCrossbow(playerId, 1.0, burstLv, powerLv, punchLv, flameLv, bonus,
                            crit)
        # 射完换回普通版本（贴图回到待发状态，和原版射完一样要重新拉弦）
        if itemName in CROSSBOW_CHARGED_IDS:
            if not self._SwapHeld(playerId, baseName):
                self._ForceHeld(playerId, baseName)
        print("===Weapon=== 弩发射 %s crit=%s" % (itemName, crit))

    def _ForceHeld(self, playerId, newName):
        """最后兜底：塞一个全新的手持物品，只为了保证不会卡在「已上弦」状态。"""
        try:
            levelItem = compFactory.CreateItem(serverApi.GetLevelId())
            levelItem.SpawnItemToPlayerCarried(
                {"newItemName": newName, "count": 1}, playerId)
            print("===Weapon=== 兜底换手持 %s" % (newName,))
            return True
        except Exception as e:
            print("===Weapon=== 兜底换手持失败 %s" % (e,))
        try:
            compFactory.CreateItem(playerId).SetEntityItem(
                serverApi.GetMinecraftEnum().ItemPosType.CARRIED,
                {"newItemName": newName, "count": 1}, 0)
            return True
        except Exception as e:
            print("===Weapon=== 兜底 SetEntityItem 失败 %s" % (e,))
        return False

    def OnPlayerDie(self, args):
        playerId = None
        if isinstance(args, dict):
            playerId = args.get("id") or args.get("playerId")
        if playerId is None:
            return
        self.mCharged.pop(playerId, None)
        self.mLastBolt.pop(playerId, None)

    def OnPlayerLeave(self, args):
        playerId = None
        if isinstance(args, dict):
            playerId = args.get("id") or args.get("playerId")
        elif isinstance(args, str):
            playerId = args
        if playerId is None:
            return
        self.mCharged.pop(playerId, None)
        self.mLastBolt.pop(playerId, None)

    def _ShootCrossbow(self, playerId, ratio, burstLv=0, powerLv=0, punchLv=0, flameLv=0,
                       bonus=0.0, crit=False):
        """弩：先射一支，伤害按材质加成。
        连发附魔有 50% 概率触发：之后每隔 0.05 秒再连射 1 支，共额外 burstLv 支
        （每支都要单独耗 1 支箭，像真的一支一支射出去）。
        crit 表示这一弩是满弦发射，首发和连发追加箭都继承暴击。
        """
        self._ShootVolley(playerId, ratio, (0,), 0, powerLv, punchLv, flameLv, bonus,
                          crit)
        if burstLv <= 0:
            return
        if random.random() >= 0.5:
            print("===Weapon=== 连发 lv=%s 未触发" % (burstLv,))
            return
        print("===Weapon=== 连发 lv=%s 触发，连射 %s 支" % (burstLv, burstLv))
        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
        except Exception:
            return
        for i in range(1, burstLv + 1):
            try:
                gameComp.AddTimer(BURST_INTERVAL * i, self._BurstShot,
                                  playerId, ratio, powerLv, punchLv, flameLv, bonus,
                                  crit)
            except Exception:
                print("===Weapon=== 连发定时器失败")

    def _BurstShot(self, playerId, ratio, powerLv, punchLv, flameLv, bonus, crit=False):
        """连发中的单发：玩家还活着、手上还是这把弩、箭还够，才再射一支。"""
        try:
            if not compFactory.CreatePlayer(playerId).IsAlive():
                return
        except Exception:
            pass
        itemDict = self._GetHeldItem(playerId) or {}
        itemName = itemDict.get("itemName") or itemDict.get("newItemName")
        if itemName not in CROSSBOW_ITEM_IDS and itemName not in CROSSBOW_CHARGED_IDS:
            print("===Weapon=== 连发中断：手上不是弩了")
            return
        if not self._IsCreative(playerId):
            if self._ModEnchLevel(playerId, INFINITY_ID) > 0:
                if not self._HasArrows(playerId, 1):
                    return
            else:
                if not self._TakeArrows(playerId, 1):
                    print("===Weapon=== 连发中断：箭不够")
                    return
        self._ShootVolley(playerId, ratio, (0,), 0, powerLv, punchLv, flameLv, bonus,
                          crit)
        print("===Weapon=== 连发继续")

    def _ShootVolley(self, playerId, ratio, steps, rainLv=0, powerLv=0, punchLv=0,
                     flameLv=0, bonus=0.0, canCrit=True):
        try:
            rotComp = compFactory.CreateRot(playerId)
            rot = rotComp.GetRot()                      # (pitch, yaw) 角度
            pitchDeg = float(rot[0])
            yawDeg = float(rot[1])
            pitch = math.radians(pitchDeg)
            yaw = math.radians(yawDeg)

            dx = -math.sin(yaw) * math.cos(pitch)
            dy = -math.sin(pitch)
            dz = math.cos(yaw) * math.cos(pitch)

            posComp = compFactory.CreatePos(playerId)
            foot = posComp.GetFootPos()
            eye = (foot[0], foot[1] + 1.55, foot[2])

            projComp = compFactory.CreateProjectile(serverApi.GetLevelId())
            # 照抄原版弓的蓄力曲线：power = (f^2 + 2f) / 3
            # 轻点 f≈0.05 → power≈0.03，箭几乎只是从手上掉下去（和原版一样弱）
            power = (ratio * ratio + 2.0 * ratio) / 3.0
            if power > 1.0:
                power = 1.0
            if power < 0.0:
                power = 0.0
            speed = MAX_SPEED * power
            # 金属弓的材质加成是「固定点数」，力量附魔是「按百分比放大基础伤害」
            damage = 1.0 + 5.0 * power + bonus
            # 力量：每级 +25% 伤害（和原版 Power 一致）
            if powerLv > 0:
                damage = damage * (1.0 + 0.25 * powerLv)
            # 满蓄力暴击：弓 ratio>=1 且 canCrit；弩由上弦时是否拉满决定 canCrit，
            # 发射时 ratio 固定为 1。暴击伤害 ×1.5，并把 crit 传给伤害数字系统显示金色。
            crit = bool(canCrit and ratio >= 1.0)
            if crit:
                damage = damage * 1.5
        except Exception:
            import traceback
            print("===Weapon=== 取朝向/位置失败:\n%s" % traceback.format_exc())
            return

        # 三支箭共用同一个「箭尾点」，中间那支顺着视线，上下各偏 5°，
        # 用引擎的 CreateProjectileEntity 发射，表现和原版弓完全一致
        spawn = (eye[0] + dx * 0.6, eye[1] + dy * 0.6, eye[2] + dz * 0.6)
        weakCursed = self._ModEnchLevelFromItem(
            self._GetHeldItem(playerId) or {}, WEAKNESS_ID) > 0

        def fireArrow(pitchD, yawD):
            shootPitch = math.radians(max(-89.0, min(89.0, pitchD)))
            shootYaw = math.radians(yawD)
            direction = (
                -math.sin(shootYaw) * math.cos(shootPitch),
                -math.sin(shootPitch),
                math.cos(shootYaw) * math.cos(shootPitch),
            )
            param = {
                "position": spawn,
                "direction": direction,
                "power": speed,
                "gravity": 0.05,
                "damage": damage,
                "isDamageOwner": False,
                "auxValue": 0,
            }
            try:
                aid = projComp.CreateProjectileEntity(playerId, ARROW, param)
                if aid is not None:
                    self._RegisterArrowOwner(aid, playerId, crit)
                    self._RememberWeaknessArrow(aid, playerId, weakCursed)
                    if punchLv > 0 or flameLv > 0:
                        self._RememberArrow(aid, punchLv, flameLv)
                return aid
            except Exception:
                import traceback
                print("===Weapon=== 创建箭异常:\n%s" % traceback.format_exc())
                return None

        for step in steps:
            basePitch = pitchDeg + SPREAD_PITCH_DEGREE * step
            arrowId = fireArrow(basePitch, yawDeg)
            print("===Weapon=== 发射箭 %s" % (arrowId,))
            # 万箭齐发：每支箭有 50% 概率分裂，分裂出的箭小角度散开
            if rainLv > 0 and random.random() < 0.5:
                for _i in range(rainLv):
                    extraId = fireArrow(basePitch + random.uniform(-8.0, 8.0),
                                        yawDeg + random.uniform(-8.0, 8.0))
                    if extraId is not None:
                        self._MarkBonusArrow(extraId)
                print("===Weapon=== 万箭齐发 lv=%s 分裂 +%s 支" % (rainLv, rainLv))

    # ------------------------------------------------------------------
    # 耐久 / 音效 / 提示
    # ------------------------------------------------------------------
    def _OnVanillaBowRelease(self, playerId, itemDict, args):
        """原版弓：引擎负责射那一支，我们只在万箭齐发触发时补射分裂箭。"""
        lv = self._ModEnchLevelFromItem(itemDict, ARROW_RAIN_ID)
        if lv <= 0:
            return
        if not self._HasArrows(playerId, 1):
            return
        heldTicks = self._UsedTicks(args)
        if heldTicks is None:
            return
        ratio = min(1.0, float(heldTicks) / float(FULL_CHARGE_TICK))
        if ratio <= 0.0:
            ratio = 0.05
        if random.random() >= 0.5:
            print("===Weapon=== 原版弓 万箭齐发 lv=%s 未触发" % (lv,))
            return
        print("===Weapon=== 原版弓 万箭齐发 lv=%s 补射 %s 支" % (lv, lv))
        cursed = self._ModEnchLevelFromItem(itemDict, WEAKNESS_ID) > 0
        if not cursed:
            cursed = self._ModEnchLevel(playerId, WEAKNESS_ID) > 0
        self._ShootExtra(playerId, ratio, lv, cursed)

    def _ShootExtra(self, playerId, ratio, count, cursed=False):
        """只补发箭，不扣箭也不扣耐久（原版弓那一发的消耗由引擎自己处理）。"""
        try:
            rot = compFactory.CreateRot(playerId).GetRot()
            pitchDeg = float(rot[0])
            yawDeg = float(rot[1])
            foot = compFactory.CreatePos(playerId).GetFootPos()
            eye = (foot[0], foot[1] + 1.55, foot[2])
            projComp = compFactory.CreateProjectile(serverApi.GetLevelId())
            power = (ratio * ratio + 2.0 * ratio) / 3.0
            if power > 1.0:
                power = 1.0
            if power < 0.0:
                power = 0.0
            speed = MAX_SPEED * power
            damage = 1.0 + 5.0 * power
            # 原版弓拉满也是暴击，补射的分裂箭跟随本体
            crit = bool(ratio >= 1.0)
            if crit:
                damage = damage * 1.5
        except Exception:
            import traceback
            print("===Weapon=== 取朝向失败:\n%s" % traceback.format_exc())
            return

        p0 = math.radians(pitchDeg)
        y0 = math.radians(yawDeg)
        spawn = (
            eye[0] - math.sin(y0) * math.cos(p0) * 0.6,
            eye[1] - math.sin(p0) * 0.6,
            eye[2] + math.cos(y0) * math.cos(p0) * 0.6,
        )
        for _i in range(count):
            p = math.radians(max(-89.0, min(89.0, pitchDeg + random.uniform(-8.0, 8.0))))
            y = math.radians(yawDeg + random.uniform(-8.0, 8.0))
            param = {
                "position": spawn,
                "direction": (
                    -math.sin(y) * math.cos(p),
                    -math.sin(p),
                    math.cos(y) * math.cos(p),
                ),
                "power": speed,
                "gravity": 0.05,
                "damage": damage,
                "isDamageOwner": False,
                "auxValue": 0,
            }
            try:
                extraId = projComp.CreateProjectileEntity(playerId, ARROW, param)
                if extraId is not None:
                    self._MarkBonusArrow(extraId)
                    self._RegisterArrowOwner(extraId, playerId, crit)
                    self._RememberWeaknessArrow(extraId, playerId, cursed)
            except Exception:
                pass

    def _ModEnchLevelFromItem(self, item, enchId):
        if not isinstance(item, dict):
            return 0
        for key in ("modEnchantData", "modEnch", "mod_ench", "modEnchant", "ench", "enchant"):
            if key in item:
                lv = self._ScanEnch(item.get(key), enchId)
                if lv:
                    return lv
        return 0

    def _RememberArrow(self, arrowId, punchLv, flameLv):
        """记录箭的附魔，命中事件里取用；表太大时清空，避免泄漏。"""
        if len(self.mArrowMeta) > 400:
            self.mArrowMeta.clear()
        self.mArrowMeta[str(arrowId)] = (punchLv, flameLv)

    def _RememberWeaknessArrow(self, arrowId, playerId, cursed):
        """把自己射出的箭与「是否带软弱无力诅咒」登记给诅咒系统，命中时精确减半。"""
        if arrowId is None:
            return
        try:
            weakSys = serverApi.GetSystem(questCommon.MOD_NAME, "WeaknessServerSystem")
            if weakSys is not None:
                weakSys.RememberArrow(str(arrowId), str(playerId), bool(cursed))
        except Exception:
            pass

    def _DamageBow(self, playerId, unbLv=0, itemName=None):
        # 耐久：每级有 lv/(lv+1) 概率不消耗，和原版 Unbreaking 一致
        if unbLv > 0 and random.random() < float(unbLv) / float(unbLv + 1):
            print("===Weapon=== 耐久附魔免消耗 lv=%s" % (unbLv,))
            return
        try:
            itemComp = compFactory.CreateItem(playerId)
            carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
            item = itemComp.GetEntityItem(carried, 0, True)
            if not item:
                return
            name = item.get("itemName") or item.get("newItemName")
            if name not in RANGED_ITEM_IDS:
                return
            # 优先用引擎接口拿真实耐久，拿不到再退回默认值
            maxD = DEFAULT_DURABILITY.get(name, 384)
            try:
                realMax = int(itemComp.GetItemMaxDurability(carried, 0) or 0)
                if realMax > 0:
                    maxD = realMax
            except Exception:
                pass
            cur = None
            try:
                cur = int(itemComp.GetItemDurability(carried, 0))
            except Exception:
                cur = None
            if cur is None or cur > maxD:
                lost = int(item.get("durability", 0) or 0)
                cur = maxD - lost
            itemComp.SetItemDurability(carried, 0, max(0, cur - 1))
        except Exception:
            print("===Weapon=== 扣耐久失败")

    def _Tip(self, playerId, text):
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass
