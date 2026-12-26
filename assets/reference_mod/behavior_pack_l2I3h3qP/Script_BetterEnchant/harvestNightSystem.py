# -*- coding: utf-8 -*-
"""丰收夜 —— 服务端事件系统（更好的附魔）

机制：
- 每天晚上（世界时间 13000~23000）进入夜晚时独立判定一次，10% 概率触发
- 触发时屏幕上方弹出「丰收夜」标题 3 秒（客户端 HUD，不抖动）
- 事件期间，玩家收获成熟作物会掉落经验球
- 每种作物、每个玩家独立累计 30 次：
  * 第 1~30 次按线性衰减给经验，30 次总计 216 点（约等于 0 级升到 12 级）
  * 第 31 次及之后不再给经验
  * 不同作物互不影响，鼓励种植更多种类的食物
- 覆盖：小麦、胡萝卜、土豆、甜菜根、下界疣、甘蔗、西瓜、南瓜、可可豆、
  甜浆果、发光浆果、海带、竹子、火把花、瓶子草、紫颂花、蘑菇等
"""
import json
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

SAVE_KEY = "better_enchant_harvest_night"
EVENT_TITLE = "CarnivalNightUI"
EVENT_KIND = "harvest"

TRIGGER_CHANCE = 0.10
NIGHT_START = 13000
NIGHT_END = 23000
POLL_INTERVAL = 0.5
TITLE_SECONDS = 3.0

CROP_LIMIT = 30
XP_TARGET_TOTAL = 216.0   # 0 -> 12 级所需经验


def _BuildXpTable():
    # 第 1 次约 14 点，第 30 次 1 点，线性衰减，总和恰好 216
    weights = [31 - n for n in range(1, CROP_LIMIT + 1)]
    totalWeight = float(sum(weights))
    vals = [max(1, int(round(XP_TARGET_TOTAL * w / totalWeight))) for w in weights]
    diff = int(round(XP_TARGET_TOTAL)) - sum(vals)
    i = 0
    while diff != 0 and i < len(vals):
        if diff > 0:
            vals[i] += 1
            diff -= 1
        elif vals[len(vals) - 1 - i] > 1:
            vals[len(vals) - 1 - i] -= 1
            diff += 1
        i += 1
    return vals


XP_TABLE = _BuildXpTable()

# 方块短名 -> (用于计数的作物键, 成熟所需最小 aux；None 表示不需要成熟度判断)
CROP_SPECS = {
    "wheat": ("wheat", 7),
    "carrots": ("carrot", 7),
    "potatoes": ("potato", 7),
    "beetroot": ("beetroot", 7),
    "nether_wart": ("nether_wart", 3),
    "reeds": ("sugar_cane", None),
    "sugar_cane": ("sugar_cane", None),
    "melon_block": ("melon", None),
    "melon": ("melon", None),
    "pumpkin": ("pumpkin", None),
    "cocoa": ("cocoa", 2),
    "sweet_berry_bush": ("sweet_berries", 2),
    "cave_vines": ("glow_berries", None),
    "cave_vines_body_with_berries": ("glow_berries", None),
    "cave_vines_head_with_berries": ("glow_berries", None),
    "cave_vines_plant": ("glow_berries", None),
    "kelp": ("kelp", None),
    "kelp_plant": ("kelp", None),
    "bamboo": ("bamboo", None),
    "torchflower_crop": ("torchflower", 2),
    "torchflower": ("torchflower", None),
    "pitcher_crop": ("pitcher", 4),
    "pitcher_plant": ("pitcher", None),
    "chorus_flower": ("chorus_flower", 5),
    "brown_mushroom": ("brown_mushroom", None),
    "red_mushroom": ("red_mushroom", None),
    "crimson_fungus": ("crimson_fungus", None),
    "warped_fungus": ("warped_fungus", None),
}


def _ShortName(name):
    if not name:
        return ""
    raw = str(name).lower()
    return raw.split(":", 1)[1] if ":" in raw else raw


class HarvestNightServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(HarvestNightServerSystem, self).__init__(namespace, systemName)
        print("===HarvestNight=== 丰收夜服务端系统加载成功")
        self.mLoaded = False
        self.mDead = False
        self.mPollStarted = False
        self.mLastPoll = 0.0
        self.mWasNight = False
        self.mObservedDay = False
        self.mLastTod = None
        self.mLastRolledDay = -1
        self.mActive = False
        self.mActiveNight = -1
        # playerId -> {cropKey: 已收获次数}
        self.mCounts = {}
        # playerId -> 右键采收冷却时间（防止甜浆果一次右键触发多次）
        self.mUseCooldown = {}
        self.mBlockInfo = None
        try:
            self.mBlockInfo = compFactory.CreateBlockInfo(levelId)
        except Exception:
            self.mBlockInfo = None
        self._ListenEvents()
        self._StartTimer()

    # ------------------------------------------------------------------ 初始化
    def _ListenEvents(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ServerPlayerTryDestroyBlockEvent",
                            self, self.OnTryDestroyBlock)
        self.ListenForEvent(ns, sn, "ServerBlockUseEvent", self, self.OnBlockUse)
        self.ListenForEvent(ns, sn, "PlayerLeaveServerEvent", self, self.OnPlayerLeave)
        # 原版甜浆果丛右键采收默认不走 ServerBlockUseEvent，需要加入白名单
        try:
            compFactory.CreateBlockUseEventWhiteList(levelId).AddBlockItemListenForUseEvent(
                "minecraft:sweet_berry_bush")
        except Exception as e:
            print("===HarvestNight=== 注册甜浆果使用监听失败: %s" % (e,))
        try:
            wl = compFactory.CreateBlockUseEventWhiteList(levelId)
            for name in ("minecraft:cave_vines", "minecraft:cave_vines_body_with_berries",
                         "minecraft:cave_vines_head_with_berries"):
                wl.AddBlockItemListenForUseEvent(name)
        except Exception as e:
            print("===HarvestNight=== 注册洞穴藤蔓使用监听失败: %s" % (e,))

    def _StartTimer(self):
        try:
            compFactory.CreateGame(levelId).AddRepeatedTimer(POLL_INTERVAL, self._PollSafely)
            self.mPollStarted = True
        except Exception as e:
            print("===HarvestNight=== AddRepeatedTimer 不可用: %s，改用链式 AddTimer" % (e,))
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
            print("===HarvestNight=== 轮询异常: %s" % (e,))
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
            print("===HarvestNight=== 读取存档失败: %s" % (e,))
            return
        if not raw:
            return
        try:
            data = raw if isinstance(raw, dict) else json.loads(raw)
        except Exception:
            data = None
        if not isinstance(data, dict):
            return
        try:
            self.mLastRolledDay = int(data.get("lastRolledDay", -1))
            self.mActiveNight = int(data.get("activeNight", -1))
        except Exception:
            pass

    def _Save(self):
        try:
            compFactory.CreateExtraData(levelId).SetExtraData(SAVE_KEY, json.dumps({
                "lastRolledDay": int(self.mLastRolledDay),
                "activeNight": int(self.mActiveNight),
            }))
        except Exception as e:
            print("===HarvestNight=== 保存存档失败: %s" % (e,))

    # ------------------------------------------------------------------ 工具
    def _NowTime(self):
        try:
            t = compFactory.CreateTime(levelId).GetTime()
            if t is None:
                return None, None
            t = int(t)
            return (t // 24000), (t % 24000)
        except Exception:
            return None, None

    def _AllPlayers(self):
        try:
            return [str(p) for p in (serverApi.GetPlayerList() or [])]
        except Exception:
            return []

    def _PlayerDim(self, playerId, args=None):
        if isinstance(args, dict) and args.get("dimensionId") is not None:
            try:
                return int(args.get("dimensionId"))
            except (TypeError, ValueError):
                pass
        try:
            return int(compFactory.CreateDimension(playerId).GetPlayerDimensionId())
        except Exception:
            return 0

    def _BlockShortAt(self, pos, dim):
        if self.mBlockInfo is None:
            try:
                self.mBlockInfo = compFactory.CreateBlockInfo(levelId)
            except Exception:
                return "", 0
        if self.mBlockInfo is None:
            return "", 0
        try:
            info = self.mBlockInfo.GetBlockNew(pos, dim)
        except Exception:
            return "", 0
        if not isinstance(info, dict):
            return "", 0
        name = _ShortName(info.get("name") or "")
        try:
            aux = int(info.get("aux", 0) or 0)
        except (TypeError, ValueError):
            aux = 0
        return name, aux

    # ------------------------------------------------------------------ 时间与事件主循环
    def _Poll(self):
        self._EnsureLoaded()
        now = time.time()
        if now - self.mLastPoll < POLL_INTERVAL * 0.6:
            return
        self.mLastPoll = now

        day, tod = self._NowTime()
        if day is None:
            return
        isNight = (tod >= NIGHT_START and tod < NIGHT_END)
        if (isNight and self.mLastTod is not None
                and tod < self.mLastTod - 500 and self.mWasNight):
            print("===HarvestNight=== 检测到时间拨回夜晚（%d -> %d），按新一夜处理"
                  % (self.mLastTod, tod))
            self.mObservedDay = True
            self.mWasNight = False
            if self.mActive or self.mActiveNight >= 0:
                self._EndEvent()
        self.mLastTod = tod
        if isNight:
            if not self.mWasNight:
                self.mWasNight = True
                needRoll = (day != self.mLastRolledDay) or self.mObservedDay
                self.mObservedDay = False
                if needRoll:
                    self.mLastRolledDay = day
                    if self.mActiveNight != day:
                        self.mActive = False
                        self.mActiveNight = -1
                        self.mCounts = {}
                    roll = random.random()
                    print("===HarvestNight=== 第 %d 天夜晚判定：roll=%.4f (阈值 %.2f)"
                          % (day, roll, TRIGGER_CHANCE))
                    if roll < TRIGGER_CHANCE:
                        self._StartEvent(day)
                    else:
                        self._Save()
            if self.mActiveNight == day and not self.mActive:
                self.mActive = True
        else:
            self.mWasNight = False
            self.mObservedDay = True
            if self.mActive or self.mActiveNight >= 0:
                self._EndEvent()

    def _StartEvent(self, day):
        print("===HarvestNight=== 触发丰收夜！第 %d 天" % day)
        self.mActive = True
        self.mActiveNight = day
        self.mCounts = {}
        self.mUseCooldown = {}
        self._BroadcastTitle()
        self._Save()

    def _EndEvent(self):
        self.mActive = False
        self.mActiveNight = -1
        self.mCounts = {}
        self.mUseCooldown = {}
        self._Save()
        print("===HarvestNight=== 丰收夜结束")

    def _BroadcastTitle(self):
        data = self.CreateEventData()
        data["kind"] = EVENT_KIND
        data["seconds"] = TITLE_SECONDS
        for pid in self._AllPlayers():
            try:
                self.NotifyToClient(pid, EVENT_TITLE, data)
            except Exception as e:
                print("===HarvestNight=== 发送标题 UI 失败 %s: %s" % (pid, e))

    # ------------------------------------------------------------------ 收获与经验
    def _GrantHarvest(self, playerId, cropKey, pos, dim=None):
        if not self.mActive or not playerId or not cropKey:
            return 0
        pid = str(playerId)
        counts = self.mCounts.setdefault(pid, {})
        n = int(counts.get(cropKey, 0))
        if n >= CROP_LIMIT:
            return 0
        n += 1
        counts[cropKey] = n
        xp = int(XP_TABLE[n - 1]) if n <= len(XP_TABLE) else 0
        if xp <= 0:
            return 0
        spawnPos = (float(pos[0]), float(pos[1]), float(pos[2]))
        ok = False
        try:
            expComp = compFactory.CreateExp(pid)
            ok = bool(expComp.CreateExperienceOrb(int(xp), spawnPos, True))
        except Exception as e:
            print("===HarvestNight=== 生成经验球异常: %s" % (e,))
        print("===HarvestNight=== 玩家 %s 收获 %s 第 %d/%d 次，获得经验 %d ok=%s"
              % (pid, cropKey, n, CROP_LIMIT, xp, ok))
        return xp

    def OnTryDestroyBlock(self, args):
        if not isinstance(args, dict):
            return
        if not self.mLoaded:
            self._EnsureLoaded()
        if args.get("cancel"):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        rawName = args.get("fullName") or args.get("blockName") or ""
        short = _ShortName(rawName)
        spec = CROP_SPECS.get(short)
        if spec is None:
            return
        cropKey, needAux = spec
        try:
            x = int(args.get("x"))
            y = int(args.get("y"))
            z = int(args.get("z"))
        except (TypeError, ValueError):
            return
        dim = self._PlayerDim(str(playerId), args)
        if needAux is not None:
            nameNow, auxNow = self._BlockShortAt((x, y, z), dim)
            # 方块还能读到且名字一致时，必须确认已经成熟
            if nameNow and nameNow == short and auxNow < int(needAux):
                return
            if nameNow == "":
                # 读不到方块信息时放行，避免因为引擎版本差异完全不给经验
                pass
        pos = (x + 0.5, y + 0.5, z + 0.5)
        self._GrantNutrientOrb(str(playerId), (x, y, z), dim, pos)
        if self.mActive:
            self._GrantHarvest(str(playerId), cropKey, pos, dim)

    def _IsNutrientSoil(self, soilPos, dim):
        """脚下是原版耕地，且坐标被富营养化记录过（踩成泥土/被毁后记录失效）"""
        belowName, _aux = self._BlockShortAt(soilPos, dim)
        if belowName != "farmland":
            return False
        try:
            data = compFactory.CreateExtraData(levelId).GetExtraData("better_enchant_nutrient_soil")
            key = "%d|%d|%d|%d" % (int(dim), int(soilPos[0]), int(soilPos[1]), int(soilPos[2]))
            return isinstance(data, (list, tuple)) and key in data
        except Exception:
            return False

    def _GrantNutrientOrb(self, playerId, cropPos, dim, spawnPos):
        """营养耕地上成熟收获作物时额外产出一个小经验球（不依赖丰收夜）"""
        if not playerId:
            return
        if not self._IsNutrientSoil((cropPos[0], cropPos[1] - 1, cropPos[2]), dim):
            return
        try:
            expComp = compFactory.CreateExp(str(playerId))
            expComp.CreateExperienceOrb(1, spawnPos, True)
        except Exception as e:
            print("===HarvestNight=== 营养耕地经验球异常: %s" % (e,))

    def OnBlockUse(self, args):
        if not isinstance(args, dict):
            return
        if not self.mLoaded:
            self._EnsureLoaded()
        if not self.mActive:
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        rawName = args.get("blockName") or args.get("fullName") or ""
        short = _ShortName(rawName)
        isBerry = (short == "sweet_berry_bush")
        isGlow = short.startswith("cave_vines")
        if not isBerry and not isGlow:
            return
        try:
            x = int(args.get("x"))
            y = int(args.get("y"))
            z = int(args.get("z"))
        except (TypeError, ValueError):
            return
        dim = self._PlayerDim(str(playerId), args)
        nameNow, auxNow = self._BlockShortAt((x, y, z), dim)
        if isBerry and nameNow and nameNow == short and auxNow < 2:
            return
        if isGlow and nameNow:
            # 只有还挂着浆果的洞穴藤蔓才能右键采收
            if "berries" not in nameNow and "cave_vines" not in nameNow:
                return
        now = time.time()
        pid = str(playerId)
        if now - float(self.mUseCooldown.get(pid, 0.0)) < 0.35:
            return
        self.mUseCooldown[pid] = now
        pos = (x + 0.5, y + 0.5, z + 0.5)
        self._GrantHarvest(pid, "sweet_berries" if isBerry else "glow_berries", pos, dim)

    def OnPlayerLeave(self, args):
        pid = None
        if isinstance(args, dict):
            pid = args.get("playerId") or args.get("id")
        elif args is not None:
            pid = args
        if pid is not None:
            self.mUseCooldown.pop(str(pid), None)

    def Destroy(self):
        self.mDead = True
        try:
            self._Save()
        except Exception:
            pass
        try:
            ServerSystem.Destroy(self)
        except Exception:
            pass