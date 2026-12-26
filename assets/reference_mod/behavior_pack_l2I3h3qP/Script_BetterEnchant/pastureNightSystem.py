# -*- coding: utf-8 -*-
"""畜牧业之夜 —— 服务端事件系统（更好的附魔）

机制：
- 每天晚上（世界时间 13000~23000）进入夜晚时独立判定一次，5% 概率触发
- 触发时屏幕上方弹出「畜牧业之夜」标题 3 秒（客户端 HUD，不抖动）
- 事件期间，主世界每个玩家周围 100 格内：
  * 可繁殖成年动物的繁殖冷却减免 100%（原版 60 秒 -> 0 秒，立刻可再次繁殖）
  * 幼年动物成长 / 喂食冷却减免 100%（幼年动物立刻成长为成年体）
- 每种会掉经验的动物独立计数：该玩家周围 100 格内本夜出生满 30 只幼年体后，
  这一种动物恢复正常繁殖冷却与正常成长速度；其他动物不受影响
- 与狂欢之夜、丰收夜互相独立，可以同一晚同时触发
"""
import json
import random
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

SAVE_KEY = "better_enchant_pasture_night"
EVENT_TITLE = "CarnivalNightUI"
EVENT_KIND = "pasture"

TRIGGER_CHANCE = 0.05
NIGHT_START = 13000
NIGHT_END = 23000
POLL_INTERVAL = 0.5
TITLE_SECONDS = 3.0
EFFECT_TICK = 1.0

RADIUS = 100.0
RADIUS2 = RADIUS * RADIUS
SPECIES_LIMIT = 30

# 原版繁殖冷却 60 秒；调试/当前规则：畜牧业之夜减免 100% = 0 秒
# 生满 30 只幼年体后还原为 60 秒
BREED_COOLDOWN_NORMAL = 60.0
BREED_COOLDOWN_BOOST = 0.0

# 原版幼年动物成长 20 分钟 = 1200 秒；减免 100% = 0 秒（立刻成年）
# 保留 PLAYER_FEED 逻辑：若以后改回非 0 成长时间，喂食仍可继续加速
GROW_TIME_BOOST = 0.0
FEED_CUT_RATIO = 0.10       # 每次喂食再减少基础成长时间的 10%
MAX_FEEDS = 10

# 会掉经验的繁殖动物（短名，去掉 minecraft: 前缀）
XP_ANIMALS = set([
    "cow", "mooshroom", "mushroom_cow", "sheep", "pig", "chicken",
    "rabbit", "horse", "donkey", "wolf", "cat", "fox", "panda",
    "bee", "goat", "llama", "turtle", "frog", "axolotl", "hoglin",
    "strider", "camel", "sniffer", "armadillo",
])

# 通过 AddActorComponent 覆盖 minecraft:breedable 的完整配置。
# 只包含配置明确的常见动物；未列出的动物仍然享受幼年成长加速和出生计数，
# 但保留原版繁殖冷却，避免写错 breeds_with 把原版繁殖逻辑改坏。
def _BreedCfg(mate_type, breed_items, require_tame=False):
    """生成 NetEase 引擎可识别的 minecraft:breedable 完整配置。

    注意：这个引擎版本（1.21.130 中国版）要求 breeds_with 使用旧版单对象结构
    {mate_type, baby_type, breed_event}，不能写成 {"minecraft:pig": {}}，
    否则会报 json error：breeds_with | minecraft:pig | child ... not valid here。
    """
    return {
        "require_tame": bool(require_tame),
        "breed_items": breed_items,
        "breeds_with": {
            "mate_type": mate_type,
            "baby_type": mate_type,
            "breed_event": {
                "event": "minecraft:entity_born",
                "target": "baby",
            },
        },
    }


BREED_CONFIGS = {
    "cow": _BreedCfg("minecraft:cow", ["wheat"]),
    "mooshroom": _BreedCfg("minecraft:mooshroom", ["wheat"]),
    "mushroom_cow": _BreedCfg("minecraft:mushroom_cow", ["wheat"]),
    "sheep": _BreedCfg("minecraft:sheep", ["wheat"]),
    "pig": _BreedCfg("minecraft:pig", ["carrot", "potato", "beetroot"]),
    "chicken": _BreedCfg("minecraft:chicken", [
        "wheat_seeds", "beetroot_seeds", "melon_seeds",
        "pumpkin_seeds", "torchflower_seeds", "pitcher_pod",
    ]),
    "rabbit": _BreedCfg("minecraft:rabbit", ["carrot", "golden_carrot", "dandelion"]),
    "goat": _BreedCfg("minecraft:goat", ["wheat"]),
    "wolf": _BreedCfg("minecraft:wolf", [
        "porkchop", "beef", "chicken", "mutton", "rabbit",
        "cooked_porkchop", "cooked_beef", "cooked_chicken",
        "cooked_mutton", "cooked_rabbit", "rotten_flesh",
    ], require_tame=True),
    "cat": _BreedCfg("minecraft:cat", ["cod", "salmon", "tropical_fish", "pufferfish"],
                     require_tame=True),
    "fox": _BreedCfg("minecraft:fox", ["sweet_berries", "glow_berries"]),
    "panda": _BreedCfg("minecraft:panda", ["bamboo"]),
    "bee": _BreedCfg("minecraft:bee", [
        "poppy", "dandelion", "orchid", "allium", "azure_bluet",
        "red_tulip", "orange_tulip", "white_tulip", "pink_tulip",
        "oxeye_daisy", "cornflower", "lily_of_the_valley",
        "sunflower", "lilac", "rose_bush", "peony", "blue_orchid",
    ]),
    "llama": _BreedCfg("minecraft:llama", ["hay_block"], require_tame=True),
    "turtle": _BreedCfg("minecraft:turtle", ["seagrass"]),
    "axolotl": _BreedCfg("minecraft:axolotl", ["tropical_fish_bucket"]),
    "hoglin": _BreedCfg("minecraft:hoglin", ["crimson_fungus"]),
    "strider": _BreedCfg("minecraft:strider", ["warped_fungus"]),
}


def _ShortName(name):
    if not name:
        return ""
    raw = str(name).lower()
    return raw.split(":", 1)[1] if ":" in raw else raw


class PastureNightServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(PastureNightServerSystem, self).__init__(namespace, systemName)
        print("===Pasture=== 畜牧业之夜服务端系统加载成功 [breeds_with legacy v2]")
        self.mLoaded = False
        self.mDead = False
        self.mPollStarted = False
        self.mCfgLogged = False
        self.mLastPoll = 0.0
        self.mLastEffect = 0.0
        self.mLastRevert = 0.0
        self.mWasNight = False
        self.mObservedDay = False
        self.mLastTod = None
        self.mEventEndAt = 0.0
        self.mLastRolledDay = -1
        self.mActive = False
        self.mActiveNight = -1
        # playerId -> {species: 出生幼年体数量}
        self.mBirths = {}
        # entityId -> {"start": time, "feeds": n, "species": str, "tries": n}
        self.mBabyTrack = {}
        # entityId -> species（已临时覆盖 breed_cooldown 的成年动物）
        self.mBoosted = {}
        self._ListenEvents()
        self._StartTimer()

    # ------------------------------------------------------------------ 初始化
    def _ListenEvents(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ServerSpawnMobEvent", self, self.OnSpawnMob)
        self.ListenForEvent(ns, sn, "PlayerFeedEntityServerEvent", self, self.OnFeedEntity)
        self.ListenForEvent(ns, sn, "PlayerLeaveServerEvent", self, self.OnPlayerLeave)

    def _StartTimer(self):
        try:
            compFactory.CreateGame(levelId).AddRepeatedTimer(POLL_INTERVAL, self._PollSafely)
            self.mPollStarted = True
        except Exception as e:
            print("===Pasture=== AddRepeatedTimer 不可用: %s，改用链式 AddTimer" % (e,))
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
            print("===Pasture=== 轮询异常: %s" % (e,))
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
            print("===Pasture=== 读取存档失败: %s" % (e,))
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
            print("===Pasture=== 保存存档失败: %s" % (e,))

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

    def _PlayerInfos(self):
        out = []
        for pid in self._AllPlayers():
            try:
                dim = int(compFactory.CreateDimension(pid).GetPlayerDimensionId())
            except Exception:
                continue
            pos = None
            try:
                posComp = compFactory.CreatePos(pid)
                pos = posComp.GetFootPos() or posComp.GetPos()
            except Exception:
                pos = None
            if not pos or len(pos) < 3:
                continue
            out.append({
                "pid": pid,
                "dim": dim,
                "pos": (float(pos[0]), float(pos[1]), float(pos[2])),
            })
        return out

    def _EntityPos(self, entityId):
        try:
            posComp = compFactory.CreatePos(entityId)
            pos = posComp.GetFootPos() or posComp.GetPos()
            if pos and len(pos) >= 3:
                return (float(pos[0]), float(pos[1]), float(pos[2]))
        except Exception:
            pass
        return None

    def _EntitySpecies(self, entityId):
        try:
            comp = compFactory.CreateEngineType(entityId)
            name = comp.GetEngineTypeStr() if comp else ""
        except Exception:
            name = ""
        return _ShortName(name)

    def _IsBaby(self, entityId):
        try:
            comp = compFactory.CreateEntityDefinitions(entityId)
            val = comp.IsBaby()
            if val is None:
                return None
            return bool(val)
        except Exception:
            return None

    def _IsAlive(self, entityId):
        try:
            return bool(compFactory.CreateGame(levelId).IsEntityAlive(entityId))
        except Exception:
            return False

    def _BirthCount(self, playerId, species):
        return int(self.mBirths.get(str(playerId), {}).get(species, 0))

    def _NearbyPlayers(self, dim, pos, infos=None):
        """返回该位置 100 格内同维度的玩家信息列表。"""
        out = []
        if infos is None:
            infos = self._PlayerInfos()
        px, py, pz = pos
        for info in infos:
            if info["dim"] != dim:
                continue
            qx, qy, qz = info["pos"]
            dx = px - qx
            dy = py - qy
            dz = pz - qz
            if dx * dx + dy * dy + dz * dz <= RADIUS2:
                out.append(info)
        return out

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
        # 调试时常用 /time set 13000 直接把时间拨回夜里；若没有经过白天，
        # 之前会一直停在 mWasNight=True 导致不再触发。检测到夜间时间倒退时
        # 视作新的一夜立即结束旧事件并重新判定。
        isNight = (tod >= NIGHT_START and tod < NIGHT_END)
        if (isNight and self.mLastTod is not None
                and tod < self.mLastTod - 500 and self.mWasNight):
            print("===Pasture=== 检测到时间拨回夜晚（%d -> %d），按新一夜处理"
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
                        self._ResetNightState()
                    roll = random.random()
                    print("===Pasture=== 第 %d 天夜晚判定：roll=%.4f (阈值 %.2f)"
                          % (day, roll, TRIGGER_CHANCE))
                    if roll < TRIGGER_CHANCE:
                        self._StartEvent(day)
                    else:
                        self._Save()
            if self.mActiveNight == day and not self.mActive:
                self.mActive = True
            if self.mActive and now - self.mLastEffect >= EFFECT_TICK:
                self.mLastEffect = now
                try:
                    self._TickEffects(now)
                except Exception as e:
                    print("===Pasture=== 效果 tick 异常: %s" % (e,))
        else:
            self.mWasNight = False
            self.mObservedDay = True
            if self.mActive or self.mActiveNight >= 0:
                self._EndEvent()

        # 事件结束后，把因为区块卸载等原因没来得及还原的成年动物冷却慢慢还原
        if not self.mActive and self.mBoosted and now - self.mLastRevert >= 2.0:
            self.mLastRevert = now
            self._RetryRevertAll()

    def _ResetNightState(self):
        self.mActive = False
        self.mActiveNight = -1
        self.mBirths = {}
        self.mBabyTrack = {}
        self._RetryRevertAll()

    def _StartEvent(self, day):
        print("===Pasture=== 触发畜牧业之夜！第 %d 天" % day)
        self.mActive = True
        self.mActiveNight = day
        self.mBirths = {}
        self.mBabyTrack = {}
        self.mLastEffect = 0.0
        self.mEventEndAt = 0.0
        self._BroadcastTitle()
        self._Save()

    def _EndEvent(self):
        self.mActive = False
        self.mActiveNight = -1
        self.mBirths = {}
        self.mBabyTrack = {}
        self.mEventEndAt = time.time()
        self._RetryRevertAll()
        self._Save()
        print("===Pasture=== 畜牧业之夜结束")

    def _BroadcastTitle(self):
        data = self.CreateEventData()
        data["kind"] = EVENT_KIND
        data["seconds"] = TITLE_SECONDS
        players = self._AllPlayers()
        print("===Pasture=== 发送畜牧业之夜标题 UI 给 %d 名玩家" % len(players))
        for pid in players:
            try:
                self.NotifyToClient(pid, EVENT_TITLE, data)
            except Exception as e:
                print("===Pasture=== 发送标题 UI 失败 %s: %s" % (pid, e))

    # ------------------------------------------------------------------ 畜牧效果
    def _TickEffects(self, now):
        infos = self._PlayerInfos()
        if not infos:
            return
        actorDict = {}
        try:
            actorDict = serverApi.GetEngineActor() or {}
        except Exception as e:
            print("===Pasture=== 获取已加载实体失败: %s" % (e,))
            return

        toRevert = []
        for rawId, info in list(actorDict.items()):
            eid = str(rawId)
            try:
                identifier = info.get("identifier") or info.get("engineTypeStr") or ""
                dim = int(info.get("dimensionId", 0))
            except Exception:
                continue
            species = _ShortName(identifier)
            if species not in XP_ANIMALS:
                continue
            pos = self._EntityPos(eid)
            if pos is None:
                continue
            nearby = self._NearbyPlayers(dim, pos, infos)
            if not nearby:
                if eid in self.mBoosted:
                    toRevert.append(eid)
                self.mBabyTrack.pop(eid, None)
                continue
            # 只要附近还有一个玩家没达到 30 只上限，这种动物就继续生效
            activeHere = False
            for infoP in nearby:
                if self._BirthCount(infoP["pid"], species) < SPECIES_LIMIT:
                    activeHere = True
                    break
            if not activeHere:
                if eid in self.mBoosted:
                    toRevert.append(eid)
                self.mBabyTrack.pop(eid, None)
                continue

            baby = self._IsBaby(eid)
            if baby is None:
                continue
            if baby:
                if eid in self.mBoosted:
                    toRevert.append(eid)
                rec = self.mBabyTrack.get(eid)
                if rec is None:
                    if GROW_TIME_BOOST <= 0.0 and self._SetAsAdult(eid):
                        print("===Pasture=== %s 在畜牧业之夜立刻成长为成年体" % species)
                        continue
                    self.mBabyTrack[eid] = {
                        "start": now, "feeds": 0, "species": species, "tries": 0,
                    }
                    continue
                feeds = int(rec.get("feeds", 0))
                required = GROW_TIME_BOOST * max(0.0, 1.0 - FEED_CUT_RATIO * feeds)
                if now - float(rec.get("start", now)) < required:
                    continue
                if self._SetAsAdult(eid):
                    self.mBabyTrack.pop(eid, None)
                    print("===Pasture=== %s 在畜牧业之夜加速成长为成年体（喂食 %d 次）"
                          % (species, feeds))
                else:
                    rec["tries"] = int(rec.get("tries", 0)) + 1
                    if rec["tries"] >= 3:
                        self.mBabyTrack.pop(eid, None)
            else:
                self.mBabyTrack.pop(eid, None)
                cfg = BREED_CONFIGS.get(species)
                if cfg is not None and eid not in self.mBoosted:
                    if self._ApplyBreedConfig(eid, cfg, BREED_COOLDOWN_BOOST):
                        self.mBoosted[eid] = species

        for eid in toRevert:
            self._RevertBoost(eid)

    def _SetAsAdult(self, entityId):
        try:
            comp = compFactory.CreateEntityDefinitions(entityId)
            fn = getattr(comp, "SetAsAdult", None)
            if fn is None:
                return False
            ok = fn()
            return bool(ok) if ok is not None else True
        except Exception as e:
            print("===Pasture=== SetAsAdult 失败 %s: %s" % (entityId, e))
            return False

    def _ApplyBreedConfig(self, entityId, cfg, cooldown):
        data = {}
        for k, v in cfg.items():
            data[k] = v
        data["breed_cooldown"] = float(cooldown)
        if not self.mCfgLogged:
            self.mCfgLogged = True
            print("===Pasture=== breedable 配置示例: %s" % json.dumps(data))
        try:
            comp = compFactory.CreateEntityEvent(entityId)
            fn = getattr(comp, "AddActorComponent", None)
            if fn is None:
                return False
            ok = fn("minecraft:breedable", json.dumps(data))
            return bool(ok) if ok is not None else True
        except Exception as e:
            # 原版实体若不允许覆盖该组件，退回只保留成长加速，不影响事件其他部分
            print("===Pasture=== 覆盖繁殖冷却失败 %s: %s" % (entityId, e))
            return False

    def _RevertBoost(self, entityId):
        species = self.mBoosted.get(entityId)
        if not species:
            return
        # 区块未加载/实体暂不可用时先保留记录，等它重新加载后再还原，
        # 避免动物身上永久残留 3 秒繁殖冷却
        if not self._IsAlive(entityId):
            return
        cfg = BREED_CONFIGS.get(species)
        if cfg is None:
            self.mBoosted.pop(entityId, None)
            return
        if self._ApplyBreedConfig(entityId, cfg, BREED_COOLDOWN_NORMAL):
            self.mBoosted.pop(entityId, None)

    def _RetryRevertAll(self):
        if not self.mBoosted:
            return
        for eid in list(self.mBoosted.keys()):
            self._RevertBoost(eid)
        # 事件结束 5 分钟后仍找不到的实体（已死亡或区块长期未加载）不再保留记录
        if (not self.mActive and self.mEventEndAt
                and time.time() - self.mEventEndAt > 300.0):
            self.mBoosted.clear()

    # ------------------------------------------------------------------ 事件监听：出生 / 喂食
    def OnSpawnMob(self, args):
        if not isinstance(args, dict):
            return
        if not self.mLoaded:
            self._EnsureLoaded()
        if not self.mActive:
            return
        try:
            if not bool(args.get("baby")):
                return
        except Exception:
            return
        eid = str(args.get("entityId") or "")
        if not eid:
            return
        identifier = args.get("realIdentifier") or args.get("identifier") or ""
        species = _ShortName(identifier)
        if species not in XP_ANIMALS:
            return
        try:
            dim = int(args.get("dimensionId", 0))
            pos = (float(args.get("x", 0.0)), float(args.get("y", 0.0)), float(args.get("z", 0.0)))
        except (TypeError, ValueError):
            pos = self._EntityPos(eid)
            if pos is None:
                return
            try:
                dim = int(compFactory.CreateDimension(eid).GetEntityDimensionId())
            except Exception:
                dim = 0
        nearby = self._NearbyPlayers(dim, pos)
        if not nearby:
            return
        # 归属到最近的一个玩家
        target = None
        bestD = None
        for info in nearby:
            qx, qy, qz = info["pos"]
            dx = pos[0] - qx
            dy = pos[1] - qy
            dz = pos[2] - qz
            d2 = dx * dx + dy * dy + dz * dz
            if bestD is None or d2 < bestD:
                bestD = d2
                target = info["pid"]
        if not target:
            return
        per = self.mBirths.setdefault(str(target), {})
        cur = int(per.get(species, 0))
        if cur < SPECIES_LIMIT:
            per[species] = cur + 1
            if cur + 1 == SPECIES_LIMIT:
                print("===Pasture=== 玩家 %s 附近 %s 本夜已出生 %d 只幼年体，停止该种类加成"
                      % (target, species, SPECIES_LIMIT))
        # 立刻纳入成长加速追踪（下一 tick 也会兜底扫描到）
        if eid not in self.mBabyTrack:
            self.mBabyTrack[eid] = {
                "start": time.time(), "feeds": 0, "species": species, "tries": 0,
            }

    def OnFeedEntity(self, args):
        if not isinstance(args, dict):
            return
        if not self.mLoaded:
            self._EnsureLoaded()
        if not self.mActive:
            return
        eid = str(args.get("entityId") or "")
        pid = str(args.get("playerId") or "")
        if not eid or not pid:
            return
        species = self._EntitySpecies(eid)
        if species not in XP_ANIMALS:
            return
        if self._BirthCount(pid, species) >= SPECIES_LIMIT:
            return
        pos = self._EntityPos(eid)
        if pos is None:
            return
        try:
            ppos = compFactory.CreatePos(pid).GetFootPos() or compFactory.CreatePos(pid).GetPos()
            pdim = int(compFactory.CreateDimension(pid).GetPlayerDimensionId())
            edim = int(compFactory.CreateDimension(eid).GetEntityDimensionId())
        except Exception:
            return
        if pdim != edim or not ppos or len(ppos) < 3:
            return
        dx = pos[0] - float(ppos[0])
        dy = pos[1] - float(ppos[1])
        dz = pos[2] - float(ppos[2])
        if dx * dx + dy * dy + dz * dz > RADIUS2:
            return
        if self._IsBaby(eid) is not True:
            return
        rec = self.mBabyTrack.get(eid)
        if rec is None:
            rec = {"start": time.time(), "feeds": 0, "species": species, "tries": 0}
            self.mBabyTrack[eid] = rec
        feeds = int(rec.get("feeds", 0))
        if feeds < MAX_FEEDS:
            rec["feeds"] = feeds + 1
            feeds += 1
        remaining = int(round(GROW_TIME_BOOST * max(0.0, 1.0 - FEED_CUT_RATIO * feeds)))
        if remaining <= 0:
            if self._SetAsAdult(eid):
                self.mBabyTrack.pop(eid, None)
                print("===Pasture=== %s 被连续喂食 %d 次，立刻成长为成年体" % (species, feeds))

    def OnPlayerLeave(self, args):
        pid = None
        if isinstance(args, dict):
            pid = args.get("playerId") or args.get("id")
        elif args is not None:
            pid = args
        if pid is not None:
            self.mBirths.pop(str(pid), None)

    def Destroy(self):
        self.mDead = True
        try:
            self._RetryRevertAll()
        except Exception:
            pass
        try:
            self._Save()
        except Exception:
            pass
        try:
            ServerSystem.Destroy(self)
        except Exception:
            pass