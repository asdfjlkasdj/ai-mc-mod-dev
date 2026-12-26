# -*- coding: utf-8 -*-
"""狂欢之夜 —— 服务端事件系统（更好的附魔）

机制：
- 每天晚上（世界时间 13000~23000）判定一次，5% 概率触发
- 触发时全服玩家屏幕正上方弹出「狂欢之夜」标题 3 秒（客户端 HUD）
- 在每个主世界玩家附近 7~22 格生成 18 只怪物（不含苦力怕），全部锁定并持续追击该玩家
- 怪物高概率穿盔甲（78% 至少一件，护甲件 82% 逐件判定），每件装备至少 1 条附魔
- 下界合金装备概率压低（普通怪 5%，精英怪 18%），武器/护甲附魔池覆盖原版 + 模组全部附魔
- 同时在首个主世界玩家附近生成 1 只精英怪（僵尸 / 骷髅 / 凋灵骷髅）
  - 四件盔甲 + 主手武器全满，全部附魔，且至少一件带宝藏附魔
  - 客户端围绕其身体渲染蓝紫色光环粒子
  - 死亡必掉 1 本宝藏附魔书 + 2~5 本普通附魔书
  - 普通怪掉落经验为平常的 1.5 倍，精英怪为平常的 3 倍（额外补发普通经验球）
- 狂欢之夜期间玩家无法右键床 / 睡觉
"""
import json
import math
import random
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as common
except Exception:
    try:
        import enchantCommon as common
    except Exception:
        common = None

try:
    from Script_BetterEnchant.wisdomSystem import BASE_XP as _MOB_BASE_XP, DEFAULT_XP as _DEFAULT_MOB_XP
except Exception:
    try:
        from wisdomSystem import BASE_XP as _MOB_BASE_XP, DEFAULT_XP as _DEFAULT_MOB_XP
    except Exception:
        _MOB_BASE_XP = {}
        _DEFAULT_MOB_XP = 2

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

MOD_NAME = "Script_BetterEnchant"
SAVE_KEY = "better_enchant_carnival_night"
EVENT_TITLE = "CarnivalNightUI"
EVENT_AURA = "CarnivalAuraState"
EVENT_SLEEP_TIP = "CarnivalSleepTip"

TRIGGER_CHANCE = 0.05   # 每晚 5% 概率触发
NIGHT_START = 13000
NIGHT_END = 23000
POLL_INTERVAL = 0.5
TITLE_SECONDS = 3.0

ORDINARY_COUNT = 25
ORDINARY_XP_MULT = 1.5   # 狂欢之夜普通怪经验倍率
ELITE_XP_MULT = 3.0      # 狂欢之夜精英怪经验倍率
SPAWN_MIN_R = 7.0
SPAWN_MAX_R = 22.0
ELITE_MIN_R = 11.0
ELITE_MAX_R = 16.0

SLOT_GEAR_CHANCE = 0.5   # 普通怪每个装备部位独立 50% 概率有装备
BED_TIP = u"狂欢之夜：现在不能睡觉！"
BED_TIP_COLORED = u"§c§l狂欢之夜§r §c现在不能睡觉！"

# 怪物池：绝不含苦力怕
NORMAL_TYPES = [
    ("minecraft:zombie", 30),
    ("minecraft:husk", 18),
    ("minecraft:skeleton", 28),
    ("minecraft:stray", 14),
    ("minecraft:wither_skeleton", 10),
]
ELITE_TYPES = ("minecraft:zombie", "minecraft:skeleton", "minecraft:wither_skeleton")

# 材质权重：下界合金调低
ARMOR_MATERIALS = [
    ("leather", 8), ("chainmail", 14), ("iron", 40),
    ("golden", 10), ("diamond", 23), ("netherite", 5),
]
ELITE_ARMOR_MATERIALS = [("iron", 28), ("diamond", 54), ("netherite", 18)]
WEAPON_MATERIALS = [
    ("wooden", 6), ("stone", 16), ("iron", 42),
    ("golden", 6), ("diamond", 22), ("netherite", 8),
]
ELITE_WEAPON_MATERIALS = [("iron", 20), ("diamond", 55), ("netherite", 25)]

# ------------------------------------------------------------------ 附魔池
# 每条附魔：(是否模组附魔 "mod"/"native", id, 最高等级, 是否宝藏)
TREASURE_NATIVE_IDS = set((14, 22, 23, 25, 26, 30, 31, 32))


def _nat(entries):
    out = []
    for eid, maxlv in entries:
        out.append(("native", eid, maxlv, eid in TREASURE_NATIVE_IDS))
    return out


MOD_ARMOR_COMMON = [
    ("mod", "endure:advanced_protection", 3, False),
    ("mod", "endure:greater_thorns", 3, False),
    ("mod", "endure:indestructible", 1, False),
    ("mod", "endure:brittle", 1, False),
]
MOD_ARMOR_TREASURE = [
    ("mod", "mingdao:last_stand", 3, True),
    ("mod", "purify:purify", 3, True),
]
MOD_HELMET_COMMON = MOD_ARMOR_COMMON + [("mod", "painmask:pain_mask", 1, False)]
MOD_HELMET_TREASURE = MOD_ARMOR_TREASURE + [("mod", "endure:night_vision", 1, True)]
MOD_BOOTS_COMMON = MOD_ARMOR_COMMON + [
    ("mod", "lavawalker:lava_walker", 1, False),
    ("mod", "doublejump:double_jump", 1, False),
]
MOD_BOW_COMMON = [
    ("mod", "quickdraw:bow_power", 5, False),
    ("mod", "quickdraw:bow_punch", 2, False),
    ("mod", "quickdraw:bow_flame", 1, False),
    ("mod", "quickdraw:bow_unbreaking", 3, False),
    ("mod", "weakness:weakness", 1, False),
]
MOD_BOW_TREASURE = [
    ("mod", "quickdraw:quick_draw", 3, True),
    ("mod", "quickdraw:arrow_rain", 5, True),
    ("mod", "quickdraw:infinity", 1, True),
    ("mod", "wisdom:wisdom", 3, True),
]
MOD_AXE_COMMON = [
    ("mod", "venom:venom", 1, False),
    ("mod", "butchery:butchery", 3, False),
    ("mod", "chainmine:chain_mining", 3, False),
    ("mod", "autosmelt:auto_smelt", 1, False),
    ("mod", "weakness:weakness", 1, False),
]
MOD_AXE_TREASURE = [
    ("mod", "beheading:beheading", 3, True),
    ("mod", "wisdom:wisdom", 3, True),
]
MOD_SWORD_COMMON = [
    ("mod", "venom:venom", 1, False),
    ("mod", "butchery:butchery", 3, False),
    ("mod", "weakness:weakness", 1, False),
]
MOD_SWORD_TREASURE = [("mod", "wisdom:wisdom", 3, True)]
MOD_TRIDENT_COMMON = [("mod", "disposable:disposable", 1, False), ("mod", "thunder:thunder_strike", 1, False)]
MOD_TRIDENT_TREASURE = [("mod", "beheading:beheading", 3, True)]

NATIVE_ARMOR_HEAD = [(0, 4), (1, 4), (3, 4), (4, 4), (5, 3), (6, 3), (8, 1),
                     (17, 3), (26, 1), (27, 1), (28, 1)]
NATIVE_ARMOR_BODY = [(0, 4), (1, 4), (3, 4), (4, 4), (5, 3),
                     (17, 3), (26, 1), (28, 1)]
NATIVE_ARMOR_LEG = [(0, 4), (1, 4), (3, 4), (4, 4), (5, 3),
                    (17, 3), (26, 1), (28, 1)]
NATIVE_ARMOR_FOOT = [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4), (5, 3),
                     (7, 3), (17, 3), (25, 1), (26, 1), (28, 1)]
NATIVE_SWORD = [(9, 5), (10, 5), (11, 5), (12, 2), (13, 2), (14, 3),
                (17, 3), (26, 1), (28, 1)]
NATIVE_AXE = [(15, 5), (16, 1), (18, 3), (17, 3), (26, 1), (28, 1)]
NATIVE_BOW = [(19, 5), (20, 2), (21, 1), (22, 1), (17, 3), (26, 1), (28, 1)]
NATIVE_TRIDENT = [(29, 5), (30, 3), (31, 3), (32, 1), (17, 3), (26, 1), (28, 1)]

POOLS = {
    "HEAD": MOD_HELMET_COMMON + MOD_HELMET_TREASURE + _nat(NATIVE_ARMOR_HEAD),
    "BODY": MOD_ARMOR_COMMON + MOD_ARMOR_TREASURE + _nat(NATIVE_ARMOR_BODY),
    "LEG": MOD_ARMOR_COMMON + MOD_ARMOR_TREASURE + _nat(NATIVE_ARMOR_LEG),
    "FOOT": MOD_BOOTS_COMMON + MOD_ARMOR_TREASURE + _nat(NATIVE_ARMOR_FOOT),
    "WEAPON_SWORD": MOD_SWORD_COMMON + MOD_SWORD_TREASURE + _nat(NATIVE_SWORD),
    "WEAPON_AXE": MOD_AXE_COMMON + MOD_AXE_TREASURE + _nat(NATIVE_AXE),
    "WEAPON_BOW": MOD_BOW_COMMON + MOD_BOW_TREASURE + _nat(NATIVE_BOW),
    "WEAPON_TRIDENT": MOD_TRIDENT_COMMON + MOD_TRIDENT_TREASURE + _nat(NATIVE_TRIDENT),
}

# 附魔书掉落池
CUSTOM_TREASURE_BOOKS = [
    ("quickdraw:quick_draw", 3), ("quickdraw:arrow_rain", 5),
    ("quickdraw:infinity", 1), ("quickdraw:burst", 5),
    ("mingdao:last_stand", 3), ("endure:night_vision", 1),
    ("purify:purify", 3),
    ("beheading:beheading", 3), ("wisdom:wisdom", 3),
]
CUSTOM_COMMON_BOOKS = [
    ("quickdraw:bow_power", 5), ("quickdraw:bow_punch", 2),
    ("quickdraw:bow_flame", 1), ("quickdraw:bow_unbreaking", 3),
    ("endure:indestructible", 1), ("endure:greater_thorns", 3),
    ("endure:advanced_protection", 3), ("chainmine:chain_mining", 3),
    ("luckymine:lucky_mine", 1), ("autosmelt:auto_smelt", 1),
    ("venom:venom", 1), ("lavawalker:lava_walker", 1),
    ("doublejump:double_jump", 1), ("weakness:weakness", 1),
    ("disposable:disposable", 1),
    ("thunder:thunder_strike", 1),
    ("painmask:pain_mask", 1),
    ("butchery:butchery", 3),
    ("harvest:xp_harvest", 3),
    ("enrich:enrichment", 1),
]
NATIVE_TREASURE_BOOKS = [(14, 3), (22, 1), (23, 3), (25, 1), (26, 1),
                         (30, 3), (31, 3), (32, 1)]
NATIVE_COMMON_BOOKS = [(0, 4), (9, 5), (10, 5), (11, 5), (12, 2), (13, 2),
                       (15, 5), (16, 1), (17, 3), (18, 3), (19, 5), (20, 2),
                       (21, 1), (29, 5), (33, 1), (34, 4), (35, 3)]

OPEN_BLOCKS = set((
    "", "minecraft:air", "minecraft:cave_air", "minecraft:void_air",
    "minecraft:short_grass", "minecraft:tallgrass", "minecraft:fern",
    "minecraft:large_fern", "minecraft:double_plant",
))
BAD_GROUND_PARTS = ("water", "lava", "fire", "portal", "air")


def _weighted(pairs):
    total = 0
    for _item, weight in pairs:
        total += weight
    r = random.uniform(0.0, float(total))
    acc = 0.0
    for item, weight in pairs:
        acc += weight
        if r <= acc:
            return item
    return pairs[-1][0]


class CarnivalNightServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(CarnivalNightServerSystem, self).__init__(namespace, systemName)
        print("===Carnival=== 狂欢之夜服务端系统加载成功")
        self.mLoaded = False
        self.mActive = False
        self.mActiveNight = -1
        self.mLastRolledDay = -1
        self.mEliteId = ""
        self.mEliteType = ""
        self.mEliteDead = False
        self.mEliteTarget = None
        self.mEliteLastPos = None
        self.mEliteLastDim = 0
        self.mEliteRetryAt = 0.0
        self.mWavePlayers = set()
        self.mEventMobs = {}
        self.mPendingGear = []
        self.mOrdinaryDeaths = {}
        self.mLastAliveCheck = 0.0
        self.mTipAt = {}
        self.mLastLock = 0.0
        self.mLastAura = 0.0
        self.mLastPoll = 0.0
        self.mPollStarted = False
        self.mWasNight = False
        self.mObservedDay = False
        self.mLastTod = None
        self.mDead = False
        self.mBlockInfo = None
        try:
            self.mBlockInfo = compFactory.CreateBlockInfo(levelId)
        except Exception:
            self.mBlockInfo = None
        enum = serverApi.GetMinecraftEnum()
        self.mItemPosType = enum.ItemPosType
        self.mArmorSlotType = enum.ArmorSlotType
        self._ListenEvents()
        self._StartTimer()

    # ------------------------------------------------------------------ 初始化
    def _ListenEvents(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "MobDieEvent", self, self.OnMobDie)
        self.ListenForEvent(ns, sn, "PlayerTrySleepServerEvent", self, self.OnTrySleep)
        self.ListenForEvent(ns, sn, "ServerBlockUseEvent", self, self.OnBlockUse)
        # 原版床默认不会触发 ServerBlockUseEvent，必须加入方块使用白名单
        try:
            compFactory.CreateBlockUseEventWhiteList(levelId).AddBlockItemListenForUseEvent("minecraft:bed")
        except Exception as e:
            print("===Carnival=== 注册床右键监听失败: %s" % (e,))

    def _StartTimer(self):
        try:
            gameComp = compFactory.CreateGame(levelId)
            gameComp.AddRepeatedTimer(POLL_INTERVAL, self._PollSafely)
            self.mPollStarted = True
            print("===Carnival=== 服务端轮询定时器已启动（AddRepeatedTimer）")
        except Exception as e:
            print("===Carnival=== AddRepeatedTimer 不可用: %s，改用链式 AddTimer" % (e,))
            self._ScheduleOnce()

    def _ScheduleOnce(self):
        if self.mDead:
            return
        try:
            compFactory.CreateGame(levelId).AddTimer(POLL_INTERVAL, self._PollSafely)
        except Exception:
            pass

    def _PollSafely(self):
        if self.mDead:
            return
        try:
            self._Poll()
        except Exception as e:
            print("===Carnival=== 轮询异常: %s" % (e,))
        if not self.mPollStarted:
            self._ScheduleOnce()

    # ------------------------------------------------------------------ 存档
    def _EnsureLoaded(self):
        if self.mLoaded:
            return
        self.mLoaded = True
        raw = None
        try:
            raw = compFactory.CreateExtraData(levelId).GetExtraData(SAVE_KEY)
        except Exception as e:
            print("===Carnival=== 读取存档失败: %s" % (e,))
            return
        if not raw:
            return
        data = None
        try:
            if isinstance(raw, dict):
                data = raw
            else:
                data = json.loads(raw)
        except Exception:
            data = None
        if not isinstance(data, dict):
            return
        try:
            self.mLastRolledDay = int(data.get("lastRolledDay", -1))
            self.mActiveNight = int(data.get("activeNight", -1))
            self.mEliteId = str(data.get("eliteId", "") or "")
            self.mEliteDead = bool(data.get("eliteDead", False))
        except Exception:
            pass
        print("===Carnival=== 载入存档 lastRolledDay=%s activeNight=%s elite=%s dead=%s"
              % (self.mLastRolledDay, self.mActiveNight, self.mEliteId, self.mEliteDead))

    def _Save(self):
        data = {
            "lastRolledDay": int(self.mLastRolledDay),
            "activeNight": int(self.mActiveNight),
            "eliteId": str(self.mEliteId or ""),
            "eliteDead": bool(self.mEliteDead),
        }
        try:
            compFactory.CreateExtraData(levelId).SetExtraData(SAVE_KEY, json.dumps(data))
        except Exception as e:
            print("===Carnival=== 保存存档失败: %s" % (e,))

    # ------------------------------------------------------------------ 时间与主循环
    def _NowTime(self):
        try:
            t = compFactory.CreateTime(levelId).GetTime()
            if t is None:
                return None, None
            t = int(t)
            return (t // 24000), (t % 24000)
        except Exception as e:
            return None, None

    def _AllPlayers(self):
        try:
            return list(serverApi.GetPlayerList() or [])
        except Exception:
            return []

    def _PlayerDim(self, playerId):
        try:
            return int(compFactory.CreateDimension(playerId).GetPlayerDimensionId())
        except Exception:
            return None

    def _OverworldPlayers(self):
        out = []
        for pid in self._AllPlayers():
            if self._PlayerDim(pid) == 0:
                out.append(pid)
        return out

    def _IsPeaceful(self):
        """当前世界是否为和平模式（GetGameDiffculty：0 和平 / 1 简单 / 2 普通 / 3 困难）。"""
        try:
            gameComp = compFactory.CreateGame(levelId)
            getter = getattr(gameComp, "GetGameDiffculty", None)
            if getter is None:
                getter = getattr(gameComp, "GetGameDifficulty", None)
            if getter is None:
                return False
            val = getter()
            if val is None:
                return False
            return int(val) == 0
        except Exception:
            return False

    def _Poll(self):
        self._EnsureLoaded()
        now = time.time()
        if now - self.mLastPoll < POLL_INTERVAL * 0.6:
            return
        self.mLastPoll = now
        self._FlushPendingGear(now)

        day, tod = self._NowTime()
        if day is not None:
            isNight = (tod >= NIGHT_START and tod < NIGHT_END)
            if (isNight and self.mLastTod is not None
                    and tod < self.mLastTod - 500 and self.mWasNight):
                print("===Carnival=== 检测到时间拨回夜晚（%d -> %d），按新一夜处理"
                      % (self.mLastTod, tod))
                self.mObservedDay = True
                self.mWasNight = False
                if self.mActive or self.mActiveNight >= 0:
                    self._EndEvent()
            self.mLastTod = tod
            if self._IsPeaceful():
                # 和平模式不判定、不开启狂欢之夜，也不反复尝试生成精英怪；
                # 若从其他难度切到和平，立刻结束事件、清掉活动怪物并解除禁睡提示。
                if self.mActive or self.mEliteId or self.mEventMobs:
                    self._EndEvent()
                self.mEliteRetryAt = 0.0
                if isNight:
                    self.mWasNight = True
                    self.mObservedDay = False
                    self.mLastRolledDay = day
                else:
                    self.mWasNight = False
                    self.mObservedDay = True
            else:
                if isNight:
                    # 每次“从白天进入夜晚”都判定一次：
                    # 1) 正常过夜时 day 会 +1；
                    # 2) 用 /time set 白天再 /time set 夜晚 时 day 可能不变，
                    #    但期间观察到了白天，也应当重新判定，方便测试。
                    if not self.mWasNight:
                        self.mWasNight = True
                        needRoll = (day != self.mLastRolledDay) or self.mObservedDay
                        self.mObservedDay = False
                        if needRoll:
                            self.mLastRolledDay = day
                            # 跨到新的一晚：上一晚的事件状态先清掉（精英怪若还活着仍保留光环）
                            if self.mActiveNight != day:
                                self.mActive = False
                                self.mActiveNight = -1
                                self.mWavePlayers = set()
                                self.mEventMobs = {}
                            roll = random.random()
                            print("===Carnival=== 第 %d 天夜晚判定：roll=%.4f (阈值 %.2f)"
                                  % (day, roll, TRIGGER_CHANCE))
                            if roll < TRIGGER_CHANCE:
                                self._StartEvent(day)
                            else:
                                self._Save()
                    if self.mActiveNight == day and not self.mActive:
                        self.mActive = True
                        # 读档回到正在进行的狂欢之夜：当前在线的玩家不重复刷第一波
                        self.mWavePlayers = set(str(p) for p in self._OverworldPlayers())
                        print("===Carnival=== 恢复进行中的狂欢之夜（第 %d 天）" % day)
                    if self.mActive:
                        self._EnsureEventSpawn()
                        if now - self.mLastLock >= 1.2:
                            self.mLastLock = now
                            self._MaintainTargets()
                        if now - self.mLastAliveCheck >= 1.2:
                            self.mLastAliveCheck = now
                            self._CheckOrdinaryAlive()
                else:
                    self.mWasNight = False
                    self.mObservedDay = True
                    if self.mActive or self.mActiveNight >= 0:
                        self._EndEvent()

        # 精英怪光环心跳（即使天亮后精英怪还活着也继续冒光，直到被击杀）
        if self.mEliteId and not self.mEliteDead and now - self.mLastAura >= 1.0:
            self.mLastAura = now
            self._SendAuraToAll(True)

    def _BroadcastTitle(self):
        data = self.CreateEventData()
        data["seconds"] = TITLE_SECONDS
        for pid in self._AllPlayers():
            try:
                self.NotifyToClient(pid, EVENT_TITLE, data)
            except Exception as e:
                print("===Carnival=== 发送标题 UI 失败 %s: %s" % (pid, e))

    def _StartEvent(self, day):
        if self._IsPeaceful():
            print("===Carnival=== 当前为和平模式，跳过狂欢之夜（第 %d 天）" % day)
            return
        print("===Carnival=== 触发狂欢之夜！第 %d 天" % day)
        self.mActive = True
        self.mActiveNight = day
        self.mWavePlayers = set()
        self.mEliteId = ""
        self.mEliteType = ""
        self.mEliteDead = False
        self.mEliteTarget = None
        self.mEliteLastPos = None
        self.mEliteLastDim = 0
        self.mEliteRetryAt = 0.0
        self.mEventMobs = {}
        self.mPendingGear = []
        self.mOrdinaryDeaths = {}
        self.mLastAliveCheck = 0.0
        self.mLastLock = 0.0
        self.mLastAura = 0.0
        self._BroadcastTitle()
        self._EnsureEventSpawn()
        self._Save()

    def _EndEvent(self):
        """狂欢之夜结束：停止锁定和禁睡，并把还活着的活动怪物全部移除。"""
        self.mActive = False
        self.mActiveNight = -1
        self.mWavePlayers = set()
        self.mOrdinaryDeaths = {}
        self.mPendingGear = []
        self.mLastAliveCheck = 0.0
        # 先收集并清空记录，避免 DestroyEntity/KillEntity 触发 MobDieEvent 时再次走掉落逻辑
        ids = list(self.mEventMobs.keys())
        self.mEventMobs = {}
        if self.mEliteId and not self.mEliteDead:
            ids.append(str(self.mEliteId))
        self.mEliteId = ""
        self.mEliteType = ""
        self.mEliteDead = False
        self.mEliteTarget = None
        self.mEliteLastPos = None
        self.mEliteLastDim = 0
        self.mEliteRetryAt = 0.0
        self._SendAuraToAll(False)
        removed = 0
        for eid in ids:
            if not eid:
                continue
            ok = False
            try:
                ok = bool(self.DestroyEntity(eid))
            except Exception:
                ok = False
            if not ok:
                try:
                    compFactory.CreateGame(levelId).KillEntity(eid)
                    ok = True
                except Exception:
                    ok = False
            if ok:
                removed += 1
        self._Save()
        print("===Carnival=== 狂欢之夜结束，清除未死亡怪物 %d 只" % removed)

    def _EnsureEventSpawn(self):
        if self._IsPeaceful():
            return
        players = self._OverworldPlayers()
        if not players:
            return
        if not self.mEliteId and not self.mEliteDead:
            now = time.time()
            # 生成失败时不要每 0.5 秒反复重试（尤其和平模式/找不到生成点）
            if now >= self.mEliteRetryAt:
                if not self._SpawnElite(players[0]):
                    self.mEliteRetryAt = now + 5.0
        if not self.mEliteTarget:
            self.mEliteTarget = players[0]
        for pid in players:
            key = str(pid)
            if key in self.mWavePlayers:
                continue
            self.mWavePlayers.add(key)
            self._SpawnWave(pid)

    # ------------------------------------------------------------------ 目标锁定
    def _LockTarget(self, entityId, targetId, hurtToo=False):
        try:
            action = compFactory.CreateAction(entityId)
        except Exception:
            return
        if hurtToo:
            try:
                action.SetHurtBy(targetId)
            except Exception:
                pass
        try:
            action.SetAttackTarget(targetId)
        except Exception:
            pass

    def _MaintainTargets(self):
        # 普通怪：持续刷新仇恨目标
        for eid, info in list(self.mEventMobs.items()):
            target = info.get("target")
            if target is None:
                continue
            try:
                cur = compFactory.CreateAction(eid).GetAttackTarget()
            except Exception:
                cur = None
            if cur is None or str(cur) != str(target):
                self._LockTarget(eid, target, True)
            else:
                self._LockTarget(eid, target, False)
        # 精英怪：同样锁定最初的目标玩家
        if self.mEliteId and not self.mEliteDead and self.mEliteTarget is not None:
            try:
                cur = compFactory.CreateAction(self.mEliteId).GetAttackTarget()
            except Exception:
                cur = None
            if cur is None or str(cur) != str(self.mEliteTarget):
                self._LockTarget(self.mEliteId, self.mEliteTarget, True)
            else:
                self._LockTarget(self.mEliteId, self.mEliteTarget, False)

    # ------------------------------------------------------------------ 生成
    def _CreateMob(self, mobType, pos, dim=0):
        """生成生物。官方接口是 ServerSystem.CreateEngineEntityByTypeStr，
        参数顺序：(engineTypeStr, pos, rot, dimensionId, isNpc)；
        再保留一份 GameComponent 同名接口兜底。"""
        rot = (0.0, random.uniform(0.0, 360.0))
        eid = None
        lastErr = None
        try:
            eid = self.CreateEngineEntityByTypeStr(mobType, pos, rot, int(dim), False)
        except Exception as e:
            lastErr = e
        if not eid or str(eid) == "-1":
            try:
                gameComp = compFactory.CreateGame(levelId)
                eid = gameComp.CreateEngineEntityByTypeStr(mobType, pos, rot, int(dim), False)
            except Exception as e:
                if lastErr is None:
                    lastErr = e
        if not eid or str(eid) == "-1":
            print("===Carnival=== 生成 %s 失败 eid=%r err=%s @ %s dim=%s"
                  % (mobType, eid, lastErr, pos, dim))
            return None
        return eid

    def _SpawnOneOrdinary(self, playerId):
        """在指定主世界玩家附近生成 1 只普通怪并锁定该玩家。返回 (eid, 本次装备失败件数)。"""
        if self._IsPeaceful():
            return None, 0
        dim = self._PlayerDim(playerId)
        if dim != 0:
            return None, 0
        try:
            posComp = compFactory.CreatePos(playerId)
            pos = posComp.GetFootPos() or posComp.GetPos()
        except Exception:
            return None, 0
        if not pos:
            return None, 0
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
        mobType = _weighted(NORMAL_TYPES)
        for _guard in range(4):
            if "creeper" not in mobType:
                break
            mobType = _weighted(NORMAL_TYPES)
        if "creeper" in mobType:
            return None, 0
        spot = self._FindSpawnSpot(dim, px, py, pz, SPAWN_MIN_R, SPAWN_MAX_R)
        if not spot:
            spot = self._FallbackSpot(px, py, pz, SPAWN_MIN_R + 3.0)
        if not spot:
            return None, 0
        eid = self._CreateMob(mobType, spot, dim)
        if not eid:
            return None, 0
        gear = self._BuildOrdinaryGear(mobType)
        gearFailed = self._ApplyGear(eid, gear, elite=False)
        self._LockTarget(eid, playerId, True)
        self.mEventMobs[str(eid)] = {"target": playerId, "dim": dim, "born": time.time(), "mobType": mobType}
        return eid, gearFailed

    def _SpawnWave(self, playerId):
        spawned = 0
        gearFailed = 0
        for _i in range(ORDINARY_COUNT):
            eid, failed = self._SpawnOneOrdinary(playerId)
            if eid:
                spawned += 1
                gearFailed += failed
        print("===Carnival=== 在玩家 %s 附近生成普通怪 %d 只（装备待重试 %d 件）"
              % (playerId, spawned, gearFailed))

    def _OnOrdinaryDied(self, info):
        """普通怪每死 2 只，就在目标玩家附近补刷 1 只，直到事件结束。"""
        if not self.mActive or not info:
            return
        target = info.get("target")
        if not target:
            return
        key = str(target)
        count = int(self.mOrdinaryDeaths.get(key, 0)) + 1
        spawnCount = count // 2
        self.mOrdinaryDeaths[key] = count % 2
        if spawnCount <= 0:
            return
        spawned = 0
        for _i in range(spawnCount):
            eid, _failed = self._SpawnOneOrdinary(target)
            if eid:
                spawned += 1
        if spawned:
            print("===Carnival=== 普通怪死亡补刷：玩家 %s 累计死亡 %d 只 → 补刷 %d 只"
                  % (target, count, spawned))

    def _CheckOrdinaryAlive(self):
        """轮询清理已经消失/被移除的普通怪，按同样规则累计到 2 只补 1 只。"""
        if not self.mEventMobs:
            return
        gameComp = None
        try:
            gameComp = compFactory.CreateGame(levelId)
        except Exception:
            return
        for eid, info in list(self.mEventMobs.items()):
            try:
                alive = bool(gameComp.IsEntityAlive(eid))
            except Exception:
                alive = True
            if alive:
                continue
            self.mEventMobs.pop(eid, None)
            self._OnOrdinaryDied(info)

    def _SpawnElite(self, playerId):
        if self._IsPeaceful():
            return None
        dim = self._PlayerDim(playerId)
        if dim != 0:
            return None
        try:
            posComp = compFactory.CreatePos(playerId)
            pos = posComp.GetFootPos() or posComp.GetPos()
        except Exception:
            return None
        if not pos:
            return None
        spot = self._FindSpawnSpot(dim, float(pos[0]), float(pos[1]), float(pos[2]),
                                   ELITE_MIN_R, ELITE_MAX_R, 16)
        if not spot:
            spot = self._FallbackSpot(float(pos[0]), float(pos[1]), float(pos[2]),
                                      ELITE_MIN_R + 2.0)
        if not spot:
            print("===Carnival=== 精英怪找不到生成点")
            return None
        mobType = random.choice(ELITE_TYPES)
        eid = self._CreateMob(mobType, spot, dim)
        if not eid:
            # 兜底再试一次：直接取玩家脚下前方 4 格
            try:
                posComp2 = compFactory.CreatePos(playerId)
                p2 = posComp2.GetFootPos() or posComp2.GetPos()
                retrySpot = (float(p2[0]) + 3.0, float(p2[1]), float(p2[2]) + 3.0)
            except Exception:
                retrySpot = None
            if retrySpot:
                eid = self._CreateMob(mobType, retrySpot, dim)
                if eid:
                    spot = retrySpot
        if not eid:
            print("===Carnival=== 精英怪生成失败 %s" % mobType)
            return None
        gear = self._BuildEliteGear(mobType)
        self._ApplyGear(eid, gear, elite=True)
        self._ApplyEliteDoubleHealth(eid)
        self.mEliteId = str(eid)
        self.mEliteType = mobType
        self.mEliteDead = False
        self.mEliteTarget = playerId
        self.mEliteLastPos = (float(spot[0]), float(spot[1]), float(spot[2]))
        self.mEliteLastDim = dim
        self._LockTarget(eid, playerId, True)
        self.mLastAura = 0.0
        self._SendAuraToAll(True)
        print("===Carnival=== 生成精英怪 %s id=%s @ %s 装备槽=%d"
              % (mobType, eid, spot, len(gear)))
        return eid

    def _BlockName(self, x, y, z, dim):
        if self.mBlockInfo is None:
            try:
                self.mBlockInfo = compFactory.CreateBlockInfo(levelId)
            except Exception:
                return ""
        if self.mBlockInfo is None:
            return ""
        try:
            b = self.mBlockInfo.GetBlockNew((int(x), int(y), int(z)), dim)
        except Exception:
            return ""
        if isinstance(b, dict):
            return b.get("name") or ""
        return ""

    def _FallbackSpot(self, px, py, pz, radius):
        """方块查询失败/周围结构太窄时的兜底生成点：在玩家周围平地上方直接取点"""
        ang = random.uniform(0.0, 6.2831853)
        r = float(radius)
        return (px + math.cos(ang) * r, float(py), pz + math.sin(ang) * r)

    def _FindSpawnSpot(self, dim, px, py, pz, minR, maxR, tries=10):
        for _attempt in range(tries):
            ang = random.uniform(0.0, 6.2831853)
            r = random.uniform(minR, maxR)
            bx = int(px + math.cos(ang) * r)
            bz = int(pz + math.sin(ang) * r)
            y = int(py) + 9
            bottom = int(py) - 14
            while y > bottom:
                gname = self._BlockName(bx, y, bz, dim)
                if not gname or gname in OPEN_BLOCKS:
                    y -= 1
                    continue
                bad = False
                for part in BAD_GROUND_PARTS:
                    if part in gname:
                        bad = True
                        break
                if bad:
                    y -= 1
                    continue
                a1 = self._BlockName(bx, y + 1, bz, dim)
                a2 = self._BlockName(bx, y + 2, bz, dim)
                if a1 in OPEN_BLOCKS and a2 in OPEN_BLOCKS:
                    return (bx + 0.5, float(y + 1), bz + 0.5)
                y -= 1
        return None

    # ------------------------------------------------------------------ 装备与附魔
    def _PickEnchants(self, slotKey, count, treasureChance=0.08, forceTreasure=False):
        pool = POOLS.get(slotKey) or []
        used = set()
        chosen = []
        for i in range(count):
            wantT = (forceTreasure and i == 0) or (random.random() < treasureChance)
            cand = []
            if wantT:
                cand = [e for e in pool if e[3] and (e[0], e[1]) not in used]
            if not cand:
                cand = [e for e in pool if (not e[3]) and (e[0], e[1]) not in used]
            if not cand:
                cand = [e for e in pool if (e[0], e[1]) not in used]
            if not cand:
                break
            if slotKey == "WEAPON_TRIDENT":
                hasThunder = any(e[0] == "mod" and e[1] == "thunder:thunder_strike" for e in chosen)
                hasChanneling = any(e[0] == "native" and int(e[1]) == 32 for e in chosen)
                if hasThunder:
                    cand = [e for e in cand if not (e[0] == "native" and int(e[1]) == 32)]
                if hasChanneling:
                    cand = [e for e in cand if not (e[0] == "mod" and e[1] == "thunder:thunder_strike")]
                if not cand:
                    break
            if slotKey == "WEAPON_BOW":
                hasInf = any(e[0] == "mod" and e[1] == "quickdraw:infinity" for e in chosen)
                hasVanillaInf = any(e[0] == "native" and int(e[1]) == 22 for e in chosen)
                if hasInf:
                    cand = [e for e in cand if not (e[0] == "native" and int(e[1]) == 22)]
                if hasVanillaInf:
                    cand = [e for e in cand if not (e[0] == "mod" and e[1] == "quickdraw:infinity")]
                if not cand:
                    break
            entry = random.choice(cand)
            used.add((entry[0], entry[1]))
            maxlv = max(1, int(entry[2]))
            if entry[3]:
                lv = random.randint(max(1, maxlv - 1), maxlv)
            else:
                lv = random.randint(1, maxlv)
            chosen.append((entry[0], entry[1], lv))
        return chosen

    def _GearDict(self, itemName, slotKey, count, treasureChance, forceTreasure=False):
        # SetEntityItem 在新版引擎里按 newItemName / newAuxValue 解析物品，
        # 只写旧字段 itemName 会返回 False 或设置成空物品，所以两套字段都带上。
        itemDict = {
            "newItemName": itemName,
            "newAuxValue": 0,
            "itemName": itemName,
            "auxValue": 0,
            "count": 1,
        }
        chosen = self._PickEnchants(slotKey, count, treasureChance, forceTreasure)
        native = []
        mods = []
        for tag, eid, lv in chosen:
            if tag == "mod":
                mods.append((str(eid), int(lv)))
            else:
                native.append((int(eid), int(lv)))
        if native:
            itemDict["enchantData"] = native
        if mods:
            itemDict["modEnchantData"] = mods
        return itemDict

    def _ArmorName(self, slotKey, elite=False):
        suffix = {"HEAD": "helmet", "BODY": "chestplate",
                  "LEG": "leggings", "FOOT": "boots"}[slotKey]
        mat = _weighted(ELITE_ARMOR_MATERIALS if elite else ARMOR_MATERIALS)
        return "minecraft:%s_%s" % (mat, suffix)

    def _BuildOrdinaryGear(self, mobType):
        """普通怪：头盔/胸甲/护腿/靴子/主手武器 5 个部位各自独立 50% 概率有装备。"""
        gear = []
        for sk in ("HEAD", "BODY", "LEG", "FOOT"):
            if random.random() < SLOT_GEAR_CHANCE:
                gear.append((sk, self._ArmorName(sk, False)))
        if random.random() < SLOT_GEAR_CHANCE:
            if mobType in ("minecraft:skeleton", "minecraft:stray"):
                gear.append(("WEAPON_BOW", "minecraft:bow"))
            else:
                kind = "sword" if random.random() < 0.75 else "axe"
                mat = _weighted(WEAPON_MATERIALS)
                gear.append(("WEAPON_" + kind.upper(), "minecraft:%s_%s" % (mat, kind)))
        return gear

    def _ApplyEliteDoubleHealth(self, eid):
        """精英怪最大生命值翻倍并回满。"""
        try:
            mcEnum = serverApi.GetMinecraftEnum()
            healthType = mcEnum.AttrType.HEALTH
            attr = compFactory.CreateAttr(eid)
            base = float(attr.GetAttrMaxValue(healthType))
            if base <= 0:
                return
            target = base * 2.0
            applied = False
            try:
                attr.SetAttrMaxValue(healthType, target)
                applied = True
            except Exception:
                applied = False
            if not applied:
                try:
                    attr.AddModifier(
                        healthType, "mymod:carnival_elite_hp", base,
                        mcEnum.AttributeModifierOperation.OperationAddition,
                        mcEnum.AttributeOperands.OperandMax)
                except Exception as e:
                    print("===Carnival=== 精英怪血量翻倍失败: %s" % (e,))
            try:
                attr.SetAttrValue(healthType, target)
            except Exception as e:
                print("===Carnival=== 精英怪回满血失败: %s" % (e,))
            finalMax = base
            try:
                finalMax = float(attr.GetAttrMaxValue(healthType))
            except Exception:
                pass
            print("===Carnival=== 精英怪血量翻倍: %.1f -> %.1f" % (base, finalMax))
        except Exception as e:
            print("===Carnival=== 精英怪血量翻倍异常: %s" % (e,))

    def _BuildEliteGear(self, mobType):
        gear = []
        for sk in ("HEAD", "BODY", "LEG", "FOOT"):
            gear.append((sk, self._ArmorName(sk, True)))
        if mobType == "minecraft:skeleton":
            gear.append(("WEAPON_BOW", "minecraft:bow"))
        else:
            kind = "axe" if random.random() < 0.25 else "sword"
            mat = _weighted(ELITE_WEAPON_MATERIALS)
            gear.append(("WEAPON_" + kind.upper(), "minecraft:%s_%s" % (mat, kind)))
        return gear

    def _ApplyGear(self, entityId, gear, elite=False, attempt=0):
        """给生物穿装备并回读校验；失败的部件 0.35 秒后整身上报重试最多 2 次。"""
        if not gear:
            return 0
        try:
            itemComp = compFactory.CreateItem(entityId)
        except Exception as e:
            print("===Carnival=== 获取生物物品组件失败 %s: %s" % (entityId, e))
            return len(gear)
        # 随机挑一件装备强制带宝藏附魔（精英怪至少一个宝藏附魔的要求）
        guardIdx = random.randrange(len(gear)) if elite else -1
        failed = []
        for idx, pair in enumerate(gear):
            slotKey, itemName = pair[0], pair[1]
            count = random.randint(2, 3) if elite else random.randint(1, 2)
            chance = 0.14 if elite else 0.08
            forceT = (idx == guardIdx)
            itemDict = self._GearDict(itemName, slotKey, count, chance, forceT)
            if slotKey in ("HEAD", "BODY", "LEG", "FOOT"):
                posType = self.mItemPosType.ARMOR
                slotPos = getattr(self.mArmorSlotType, slotKey)
            else:
                posType = self.mItemPosType.CARRIED
                slotPos = 0
            ok = False
            err = None
            try:
                ok = bool(itemComp.SetEntityItem(posType, itemDict, slotPos))
            except Exception as e:
                err = e
                ok = False
            # 回读确认真的穿上了，不能只看返回值
            if ok:
                try:
                    got = itemComp.GetEntityItem(posType, slotPos, True) or {}
                    gotName = got.get("newItemName") or got.get("itemName") or ""
                    if gotName and gotName != itemName and gotName != itemName.split(":")[-1]:
                        ok = False
                        err = "回读=%r" % (gotName,)
                except Exception as e:
                    err = e
            if not ok:
                failed.append((slotKey, itemName, err))
        if failed:
            if elite or attempt == 0:
                print("===Carnival=== 设置装备失败 %s attempt=%d: %s"
                      % (entityId, attempt, failed))
            if attempt < 2:
                self.mPendingGear.append({
                    "eid": str(entityId),
                    "gear": gear,
                    "elite": elite,
                    "due": time.time() + 0.35,
                    "attempt": attempt + 1,
                })
        elif elite:
            print("===Carnival=== 精英怪 %s 已穿戴满附魔装备（含至少 1 个宝藏附魔）" % entityId)
        return len(failed)

    def _FlushPendingGear(self, now):
        if not self.mPendingGear:
            return
        jobs = self.mPendingGear
        self.mPendingGear = []
        gameComp = None
        try:
            gameComp = compFactory.CreateGame(levelId)
        except Exception:
            gameComp = None
        for job in jobs:
            if now < job.get("due", 0.0):
                self.mPendingGear.append(job)
                continue
            eid = job.get("eid")
            alive = True
            if gameComp is not None:
                try:
                    alive = bool(gameComp.IsEntityAlive(eid))
                except Exception:
                    alive = True
            if not alive:
                continue
            self._ApplyGear(eid, job.get("gear") or [],
                            bool(job.get("elite")), int(job.get("attempt", 1)))

    # ------------------------------------------------------------------ 精英光环
    def _EntityPos(self, entityId):
        try:
            posComp = compFactory.CreatePos(entityId)
            return posComp.GetFootPos() or posComp.GetPos()
        except Exception:
            return None

    def _TypeName(self, entityId):
        try:
            comp = compFactory.CreateEngineType(entityId)
            return comp.GetEngineTypeStr() if comp else ""
        except Exception:
            return ""

    def _EntityDim(self, entityId, default=0):
        try:
            return int(compFactory.CreateDimension(entityId).GetEntityDimensionId())
        except Exception:
            return default

    # ------------------------------------------------------------------ 经验倍率
    def _BaseXp(self, mobType):
        if not mobType:
            return int(_DEFAULT_MOB_XP)
        short = str(mobType).lower()
        if ":" in short:
            short = short.split(":", 1)[1]
        if short in _MOB_BASE_XP:
            return int(_MOB_BASE_XP[short])
        return int(_DEFAULT_MOB_XP)

    def _PickXpPlayer(self, args, pos, dim):
        """决定由哪个玩家来承载这次额外经验球：优先击杀者，其次同维度最近的玩家。"""
        players = self._AllPlayers()
        if not players:
            return None
        attacker = args.get("attacker") if isinstance(args, dict) else None
        if attacker:
            attacker = str(attacker)
            if attacker in players:
                return attacker
            # 箭矢等抛射物击杀：反查发射者
            try:
                owner = compFactory.CreateBulletAttributes(attacker).GetSourceEntityId()
                if owner and str(owner) in players:
                    return str(owner)
            except Exception:
                pass
        if not pos:
            return str(players[0])
        bestPlayer = None
        bestDist = None
        for pid in players:
            try:
                if self._PlayerDim(pid) != dim:
                    continue
                ppos = compFactory.CreatePos(pid).GetFootPos() or compFactory.CreatePos(pid).GetPos()
                if not ppos:
                    continue
                dx = float(ppos[0]) - float(pos[0])
                dy = float(ppos[1]) - float(pos[1])
                dz = float(ppos[2]) - float(pos[2])
                d2 = dx * dx + dy * dy + dz * dz
                if bestDist is None or d2 < bestDist:
                    bestDist = d2
                    bestPlayer = str(pid)
            except Exception:
                continue
        if bestPlayer:
            return bestPlayer
        return str(players[0])

    def _DropCarnivalXp(self, mobId, multiplier, args, fallbackPos=None, fallbackType=""):
        """按倍率补发额外经验球：原版掉落不变，额外补发 (倍率-1)×基础经验。"""
        mobType = self._TypeName(mobId) or fallbackType
        base = self._BaseXp(mobType)
        if base <= 0:
            return
        total = int(base * float(multiplier) + 0.5)
        extra = total - base
        if extra <= 0:
            return
        pos = self._EntityPos(mobId) or fallbackPos
        if not pos and isinstance(args, dict):
            attacker = args.get("attacker")
            if attacker:
                try:
                    pos = compFactory.CreatePos(attacker).GetFootPos()
                except Exception:
                    pos = None
        dim = self._EntityDim(mobId, 0)
        playerId = self._PickXpPlayer(args, pos, dim)
        if not playerId:
            print("===Carnival=== 经验倍率跳过：附近没有可用玩家 mob=%s type=%s" % (mobId, mobType))
            return
        if not pos:
            try:
                pos = compFactory.CreatePos(playerId).GetFootPos() or compFactory.CreatePos(playerId).GetPos()
            except Exception:
                pos = None
        if not pos:
            return
        spawnPos = (float(pos[0]), float(pos[1]) + 0.5, float(pos[2]))
        ok = False
        try:
            expComp = compFactory.CreateExp(playerId)
            ok = bool(expComp.CreateExperienceOrb(int(extra), spawnPos, False))
        except Exception as e:
            print("===Carnival=== 生成额外经验球异常: %s" % (e,))
        print("===Carnival=== 经验倍率 %s x%s 基础=%d 额外经验球=%d player=%s ok=%s"
              % (mobType, multiplier, base, extra, playerId, ok))

    def _SendAuraToAll(self, alive):
        data = self.CreateEventData()
        if alive and self.mEliteId and not self.mEliteDead:
            mobType = self._TypeName(self.mEliteId)
            pos = self._EntityPos(self.mEliteId)
            if not mobType or not pos:
                return   # 区块未加载，等下次心跳
            self.mEliteLastPos = (float(pos[0]), float(pos[1]), float(pos[2]))
            self.mEliteLastDim = self._EntityDim(self.mEliteId, self.mEliteLastDim)
            data["eliteId"] = str(self.mEliteId)
            data["dim"] = self.mEliteLastDim
            data["pos"] = [float(pos[0]), float(pos[1]), float(pos[2])]
        else:
            data["eliteId"] = ""
            data["dim"] = 0
            data["pos"] = [0.0, 0.0, 0.0]
        for pid in self._AllPlayers():
            try:
                self.NotifyToClient(pid, EVENT_AURA, data)
            except Exception:
                pass

    # ------------------------------------------------------------------ 掉落
    def _BookDict(self, tag, enchId, level):
        item = {
            "newItemName": "minecraft:enchanted_book",
            "newAuxValue": 0,
            "count": 1,
        }
        if tag == "mod":
            item["modEnchantData"] = [(str(enchId), int(level))]
        else:
            item["enchantData"] = [(int(enchId), int(level))]
        if common:
            common.apply_book_tips(item)
        return item

    def _RollEliteBooks(self):
        books = []
        # 1 本宝藏附魔书：75% 模组宝藏池，25% 原版宝藏池
        if random.random() < 0.75:
            eid, maxlv = random.choice(CUSTOM_TREASURE_BOOKS)
            lv = random.randint(max(1, maxlv - 1), maxlv)
            books.append(self._BookDict("mod", eid, lv))
        else:
            eid, maxlv = random.choice(NATIVE_TREASURE_BOOKS)
            lv = random.randint(max(1, maxlv - 1), maxlv)
            books.append(self._BookDict("native", eid, lv))
        # 2~5 本普通附魔书（不重复）
        count = random.randint(2, 5)
        pool = []
        for eid, maxlv in CUSTOM_COMMON_BOOKS:
            pool.append(("mod", eid, maxlv))
        for eid, maxlv in NATIVE_COMMON_BOOKS:
            pool.append(("native", eid, maxlv))
        random.shuffle(pool)
        for tag, eid, maxlv in pool[:min(count, len(pool))]:
            lv = random.randint(1, maxlv)
            books.append(self._BookDict(tag, eid, lv))
        return books

    def _DropBooks(self, books, pos, dim):
        baseY = float(pos[1]) + 0.45
        for item in books:
            ang = random.uniform(0.0, 6.2831853)
            r = random.uniform(0.25, 0.95)
            spawnPos = (float(pos[0]) + math.cos(ang) * r,
                        baseY,
                        float(pos[2]) + math.sin(ang) * r)
            eid = None
            try:
                eid = self.CreateEngineItemEntity(item, dim, spawnPos)
            except Exception as e:
                print("===Carnival=== 生成附魔书实体异常: %s" % (e,))
            if not eid:
                try:
                    compFactory.CreateItem(levelId).SpawnItemToLevel(item, dim, spawnPos)
                except Exception as e:
                    print("===Carnival=== 附魔书掉落兜底失败: %s" % (e,))
            print("===Carnival=== 精英掉落 %s" % (item,))

    def OnMobDie(self, args):
        if not isinstance(args, dict):
            return
        mobId = args.get("id")
        if mobId is None:
            return
        key = str(mobId)
        mobPos = self._EntityPos(key)
        info = self.mEventMobs.pop(key, None)
        if info is not None:
            # 狂欢之夜普通怪：掉落经验为平常的 1.5 倍
            self._DropCarnivalXp(key, ORDINARY_XP_MULT, args, mobPos, info.get("mobType", ""))
            self._OnOrdinaryDied(info)
        if key != str(self.mEliteId or ""):
            return
        if self.mEliteDead:
            return
        self.mEliteDead = True
        # 狂欢之夜精英怪：掉落经验为平常的 3 倍
        self._DropCarnivalXp(key, ELITE_XP_MULT, args, mobPos or self.mEliteLastPos, self.mEliteType)
        pos = self._EntityPos(key) or self._EntityPos(mobId) or self.mEliteLastPos
        if not pos:
            attacker = args.get("attacker")
            if attacker:
                try:
                    pos = compFactory.CreatePos(attacker).GetFootPos()
                except Exception:
                    pos = (0.0, 64.0, 0.0)
        if not pos:
            pos = (0.0, 64.0, 0.0)
        dim = self._EntityDim(key, self.mEliteLastDim)
        books = self._RollEliteBooks()
        self._DropBooks(books, pos, dim)
        self._BroadcastAuraOff()
        self._Save()
        print("===Carnival=== 精英怪 %s 被击杀，掉落附魔书 %d 本" % (key, len(books)))

    def _BroadcastAuraOff(self):
        self._SendAuraToAll(False)

    # ------------------------------------------------------------------ 禁止睡觉 / 右键床
    def _IsBedName(self, name):
        if not name:
            return False
        n = str(name)
        return n == "minecraft:bed" or n.endswith("_bed") or n == "bed"

    def _TipPlayer(self, playerId, text):
        if playerId is None:
            return
        now = time.time()
        if now - self.mTipAt.get(str(playerId), 0.0) < 1.5:
            return
        self.mTipAt[str(playerId)] = now
        red = u"§c"
        # 1) 聊天栏红字（官方示例用 CreateMsg(playerId)）
        try:
            compFactory.CreateMsg(str(playerId)).NotifyOneMessage(str(playerId), red + text, red)
        except Exception as e:
            print("===Carnival=== 聊天红字发送失败: %s" % (e,))
        # 2) 服务端 tip（必须用 CreateGame(playerId)）
        try:
            compFactory.CreateGame(str(playerId)).SetOneTipMessage(str(playerId), red + text)
        except Exception as e:
            print("===Carnival=== 服务端 tip 发送失败: %s" % (e,))
        # 3) 通知客户端在本地玩家物品栏上方再弹一次（官方推荐路径）
        try:
            self.NotifyToClient(str(playerId), EVENT_SLEEP_TIP, self.CreateEventData())
        except Exception as e:
            print("===Carnival=== 睡眠提示同步客户端失败: %s" % (e,))

    def _EnsureActiveFlag(self):
        if not self.mLoaded:
            self._EnsureLoaded()
            day, tod = self._NowTime()
            if day is not None and tod is not None:
                if NIGHT_START <= tod < NIGHT_END and self.mActiveNight == day:
                    self.mActive = True
        if self._IsPeaceful():
            if self.mActive or self.mEliteId or self.mEventMobs:
                self._EndEvent()
            return

    def OnTrySleep(self, args):
        if not isinstance(args, dict):
            return
        self._EnsureActiveFlag()
        if not self.mActive:
            return
        args["cancel"] = True
        playerId = args.get("playerId")
        self._TipPlayer(playerId, BED_TIP)
        print("===Carnival=== 拦截玩家 %s 睡觉（狂欢之夜）" % playerId)

    def OnInteractBlock(self, args):
        if not isinstance(args, dict):
            return
        self._EnsureActiveFlag()
        if not self.mActive:
            return
        name = args.get("blockName") or args.get("fullName") or args.get("blockType") or ""
        if not self._IsBedName(name):
            return
        playerId = args.get("playerId")
        self._TipPlayer(playerId, BED_TIP)
        print("===Carnival=== 玩家 %s 右键床（狂欢之夜，允许设重生点）" % playerId)

    def OnBlockUse(self, args):
        if not isinstance(args, dict):
            return
        self._EnsureActiveFlag()
        if not self.mActive:
            return
        name = args.get("blockName") or args.get("fullName") or ""
        if not self._IsBedName(name):
            return
        # 狂欢之夜允许右键床设置重生点，只提示不能睡觉，不取消方块交互；
        # 真正阻止睡觉由 PlayerTrySleepServerEvent 里的 cancel=True 完成
        playerId = args.get("playerId")
        self._TipPlayer(playerId, BED_TIP)

    def Destroy(self):
        self.mDead = True
        try:
            compFactory.CreateExtraData(levelId).SetExtraData(SAVE_KEY, json.dumps({
                "lastRolledDay": int(self.mLastRolledDay),
                "activeNight": int(self.mActiveNight),
                "eliteId": str(self.mEliteId or ""),
                "eliteDead": bool(self.mEliteDead),
            }))
        except Exception:
            pass
        try:
            ServerSystem.Destroy(self)
        except Exception:
            pass