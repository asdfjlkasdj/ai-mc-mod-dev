# -*- coding: utf-8 -*-
"""高阶附魔台 —— 书架金色字形粒子（客户端）

效果对齐原版附魔台，只把白色字形换成金色字形：
- 发射源：服务端下发的有效书架坐标
- 目标：附魔台中心上方
- 路径：慢起慢收的三次缓动曲线（和原版 glyph 的漂浮感一致）
- 节奏：每 0.4 秒放飞一个字形，同屏最多 2 个，每个飞 1.2 秒
- 粒子：每 0.1 秒在当前位置落一枚 0.25 秒短命字形，因此一个「字形」看着是连续飘过去的
- 数量：约 25 个/秒的上限，低于原版（15 个书架 ≈ 30 个/秒），手机端安全

服务端只给「玩家在 12 格内 + 有有效书架」的台子下发状态，所以没人看的时候一个粒子都不发。
"""
import math
import random
import time

import mod.client.extraClientApi as clientApi

ClientSystem = clientApi.GetClientSystemCls()
LEVEL_ID = clientApi.GetLevelId()

MOD_NAME = "Script_BetterEnchant"
TABLE_SERVER_SYSTEM = "TableItemServerSystem"
GLYPH_EVENT = "HETGlyphState"

PARTICLE = "mymod:het_gold_glyph"
# 只用自己资源包里的粒子。不要退回 minecraft:enchanting_table_particle：
# 这个引擎版本解析它的表达式会报一堆 ERROR（每粒子每帧 6 条），日志刷爆且卡顿。
PARTICLE_CHAIN = ("mymod:het_gold_glyph",)
TABLE_BLOCK = "mymod:high_enchanting_table"
FLINT_STEEL = "minecraft:flint_and_steel"
STEP = 0.1              # 推进间隔
FLY_TIME = 1.2          # 单个字形飞行时间（平时）
LAUNCH_INTERVAL = 0.5   # 平时：同一张台子的放飞间隔
MAX_GLYPHS = 2          # 平时：同屏最多几个字形（每个字形只占 1 个粒子发射器）
# 附魔进行中（打火石点过、2 秒结算期间）：粒子变多、变快、从四周往台心汇聚
BUSY_FLY_TIME = 0.5     # 加速：半秒就飞进台心
BUSY_INTERVAL = 0.12    # 放飞间隔缩短
BUSY_MAX_GLYPHS = 4     # 同时飞的字形变多
RING_RADIUS = (1.5, 2.4)  # 没书架时从台子四周这个半径范围内凭空汇聚
STALE_TIME = 8.0        # 这么久没收到状态就停（留足余量，避免网络/卡顿一次丢包就断）
FLINT_INTERVAL = 0.5    # 打火石点击上报节流（按住右键每帧都会触发）
ANIM_VAR = "variable.het_open"   # 方块实体 Molang 变量：1=书本打开贴台面，0=合上漂浮


def _bezier(start, ctrl, end, t):
    inv = 1.0 - t
    a = inv * inv
    b = 2.0 * inv * t
    c = t * t
    return (a * start[0] + b * ctrl[0] + c * end[0],
            a * start[1] + b * ctrl[1] + c * end[1],
            a * start[2] + b * ctrl[2] + c * end[2])


class HetParticleClientSystem(ClientSystem):

    def __init__(self, namespace, systemName):
        ClientSystem.__init__(self, namespace, systemName)
        self.mTables = {}      # key -> {"pos":(x,y,z), "shelves":[(x,y,z)..], "recv":时间}
        self.mGlyphs = []      # [{"key","start","ctrl","end","t0"}]
        self.mLastLaunch = {}  # key -> 时间
        self.mComp = None
        self.mGame = None
        self.mTimerToken = None
        self.mDead = False
        self.mErrLogged = False
        self.mStepLogged = False
        self.mParticleIdx = 0
        self.mLastFlint = 0.0
        self.mLastStep = 0.0
        self.mDriveLogged = False
        self.mCompKind = "system"
        self.mAnimComp = None      # 方块实体组件（设置书本开合 Molang 变量）
        self.mAnimState = {}       # key -> 上次设置的书本状态（0 合上 / 1 打开）
        self.mAnimReady = {}       # key -> 是否已开启过该台子的动画
        self.mAnimLogged = False
        self.mAnimWarned = False
        print("===HET=== 粒子客户端系统加载成功")
        self.ListenForEvent(MOD_NAME, TABLE_SERVER_SYSTEM, GLYPH_EVENT,
                            self, self.OnGlyphState)
        # 打火石点火必须在客户端也把 ret 设成 True，引擎才真的不点（官方文档要求两端同时设）
        self.ListenForEvent(clientApi.GetEngineNamespace(), clientApi.GetEngineSystemName(),
                            "ClientItemUseOnEvent", self, self.OnClientItemUseOn)
        # 客户端 tick 事件（1 秒 30 次）：真正在跑的客户端主驱动（实测 ClientSystem.Update 没被调）
        try:
            self.ListenForEvent(clientApi.GetEngineNamespace(), clientApi.GetEngineSystemName(),
                                "OnScriptTickClient", self, self.OnScriptTick)
        except Exception as e:
            print("===HET=== 监听 OnScriptTickClient 失败 %s" % (e,))
        self._BindComp()
        self._Schedule()

    def OnScriptTick(self, args=None):
        if not self.mDriveLogged:
            self.mDriveLogged = True
            print("===HET=== 粒子驱动已启动（OnScriptTickClient）")
        self._StepGate()

    def Update(self):
        """引擎每帧自动调用的 Update（如果这个引擎调的话；没调就靠 OnScriptTickClient）"""
        if not self.mDriveLogged:
            self.mDriveLogged = True
            print("===HET=== 粒子驱动已启动（Update）")
        self._StepGate()

    def _StepGate(self):
        if self.mDead:
            return
        now = time.time()
        if now - getattr(self, "mLastStep", 0) < STEP:
            return
        self.mLastStep = now
        try:
            self._Tick()
        except Exception as e:
            print("===HET=== 粒子 tick 异常 %s" % (e,))

    def OnClientItemUseOn(self, args):
        """打火石点方块：客户端先拦掉点火，再把“开始附魔”直接告诉服务端（不指望服务端收到使用事件）"""
        if (args.get("blockName") or "") != TABLE_BLOCK:
            return
        item = args.get("itemDict") or {}
        name = item.get("itemName") or item.get("newItemName") or ""
        if name != FLINT_STEEL:
            return
        args["ret"] = True
        now = time.time()
        if now - self.mLastFlint < FLINT_INTERVAL:
            return   # 这个事件按住会每帧来，节流
        self.mLastFlint = now
        data = self.CreateEventData()
        data["playerId"] = clientApi.GetLocalPlayerId()
        data["x"] = args.get("x", 0)
        data["y"] = args.get("y", 0)
        data["z"] = args.get("z", 0)
        data["dimensionId"] = args.get("dimensionId")
        data["face"] = args.get("face")
        self.NotifyToServer("HETFlintUse", data)
        print("===HET=== 打火石点击已上报服务端 %s" % ((data["x"], data["y"], data["z"]),))

    # ------------------------------------------------------------------ 组件
    def _BindComp(self):
        """微软粒子组件：CreateParticleSystem(...).Create(identifier, pos, rot)"""
        if self.mComp is not None:
            return True
        factory = clientApi.GetEngineCompFactory()
        comp = None
        lastErr = None
        for owner in (None, LEVEL_ID):
            try:
                comp = factory.CreateParticleSystem(owner)
            except Exception as e:
                lastErr = e
                comp = None
            if comp is not None:
                break
        if comp is None:
            # 旧版 API 兜底（万一这个引擎只有 CreateParticle 组件）
            try:
                comp = factory.CreateParticle(LEVEL_ID)
            except Exception as e:
                lastErr = e
                comp = None
        if comp is not None:
            self.mComp = comp
            self.mCompKind = "system" if hasattr(comp, "Create") else "legacy"
            return True
        if not self.mErrLogged:
            self.mErrLogged = True
            print("===HET=== 粒子组件创建失败，字形粒子不会显示 err=%s hasSystem=%s hasParticle=%s"
                  % (lastErr, hasattr(factory, "CreateParticleSystem"),
                     hasattr(factory, "CreateParticle")))
        return False

    def _Emit(self, name, point):
        """旧接口兜底：直接在世界坐标 point 处生成一枚粒子"""
        if getattr(self, "mCompKind", "system") == "legacy":
            self.mComp.CreateParticle(name, point, (0.0, 0.0, 0.0))
            return True
        parId = self.mComp.Create(name, point, (0.0, 0.0, 0.0))
        if not parId:
            raise RuntimeError("parId=0 (%s)" % (name,))
        return True

    def _CreateEmitter(self, point):
        """创建一个「持续 1.2 秒、每 0.1 秒吐一枚字形」的发射器，返回发射器 id（0 表示失败）。
        只建好的发射器会被每 0.1 秒 SetPos 移动，不再每步新建一个，避免把游戏拖卡。
        注意：每次都从第 0 个粒子名重新试，绝不因为一次临时失败（卡顿/资源刚加载）就永久放弃。"""
        for idx, name in enumerate(PARTICLE_CHAIN):
            try:
                if getattr(self, "mCompKind", "system") == "legacy":
                    self._Emit(name, point)
                    self.mParticleIdx = idx
                    return -1       # 旧接口没有发射器 id，只能每次 CreateParticle
                parId = self.mComp.Create(name, point, (0.0, 0.0, 0.0))
                if not parId:
                    raise RuntimeError("parId=0")
                self.mParticleIdx = idx
                if not self.mStepLogged:
                    self.mStepLogged = True
                    print("===HET=== 字形粒子开始播放 %s" % (name,))
                return parId
            except Exception as e:
                now = time.time()
                if now - getattr(self, "mCreateErrAt", 0) > 3.0:
                    self.mCreateErrAt = now
                    print("===HET=== 粒子 %s 创建失败（下次继续重试）：%s" % (name, e))
        return 0

    def _DestroyEmitter(self, parId):
        if not parId or parId <= 0 or self.mComp is None:
            return
        for fn_name in ("Remove", "Destroy", "Delete", "RemoveById"):
            fn = getattr(self.mComp, fn_name, None)
            if callable(fn):
                try:
                    fn(parId)
                except Exception:
                    pass
                return

    def _Game(self):
        if self.mGame is not None:
            return self.mGame
        try:
            self.mGame = clientApi.GetEngineCompFactory().CreateGame(LEVEL_ID)
        except Exception:
            self.mGame = None
        return self.mGame

    def _Schedule(self):
        if self.mDead:
            return
        game = self._Game()
        if game is not None:
            try:
                self.mTimerToken = game.AddTimer(STEP, self.OnStep)
                return
            except Exception:
                pass
            try:
                self.mTimerToken = game.AddRepeatedTimer(STEP, self.OnStep)
                return
            except Exception:
                pass
        try:
            self.AddTimer(STEP, self.OnStep)
            return
        except Exception:
            pass
        if not self.mErrLogged:
            self.mErrLogged = True
            print("===HET=== 客户端计时器创建失败，粒子不会动")

    # ------------------------------------------------------------------ 书本开合动画
    def _EnsureAnimState(self):
        if not isinstance(getattr(self, "mAnimState", None), dict):
            self.mAnimState = {}
        if not isinstance(getattr(self, "mAnimReady", None), dict):
            self.mAnimReady = {}

    def _AnimComponent(self):
        comp = getattr(self, "mAnimComp", None)
        if comp is not None:
            return comp
        try:
            comp = clientApi.GetEngineCompFactory().CreateBlockInfo(LEVEL_ID)
        except Exception as e:
            if not getattr(self, "mAnimWarned", False):
                self.mAnimWarned = True
                print("===HET=== 方块实体组件创建失败 %s" % (e,))
            return None
        self.mAnimComp = comp
        return comp

    def _LocalDim(self):
        try:
            return clientApi.GetEngineCompFactory().CreateDimension(
                clientApi.GetLocalPlayerId()).GetPlayerDimensionId()
        except Exception:
            return None

    def _ApplyBook(self, key, pos, open_flag):
        """设置台子方块实体的 Molang 变量，切换书本合上/打开，只在状态变化时才调用接口"""
        self._EnsureAnimState()
        open_flag = 1 if open_flag else 0
        if self.mAnimState.get(key) == open_flag:
            return
        parts = str(key).split("|")
        if len(parts) != 4 or len(pos) < 3:
            return
        try:
            dim = int(parts[0])
        except (TypeError, ValueError):
            return
        curDim = self._LocalDim()
        if curDim is not None and dim != curDim:
            return
        comp = self._AnimComponent()
        if comp is None:
            return
        spot = (int(pos[0]), int(pos[1]), int(pos[2]))
        try:
            if key not in self.mAnimReady:
                comp.SetEnableBlockEntityAnimations(spot, True)
                self.mAnimReady[key] = True
            ok = comp.SetBlockEntityMolangValue(spot, ANIM_VAR, 1.0 if open_flag else 0.0)
            if ok is False:
                # 该位置上还没有方块实体（老存档里老版本放的台子需要拆掉重新放）
                if not getattr(self, "mAnimWarned", False):
                    self.mAnimWarned = True
                    print("===HET=== 书本动画设置失败 台=%s（旧台子请拆掉重新放置）" % (key,))
                return
            self.mAnimState[key] = open_flag
            if not getattr(self, "mAnimLogged", False):
                self.mAnimLogged = True
                print("===HET=== 书本动画已切换 open=%d 台=%s" % (open_flag, key))
        except Exception as e:
            if not getattr(self, "mAnimWarned", False):
                self.mAnimWarned = True
                print("===HET=== 书本动画接口异常 %s" % (e,))

    # ------------------------------------------------------------------ 服务端状态
    def OnGlyphState(self, args):
        now = time.time()
        self._EnsureAnimState()
        alive = set()
        for info in (args.get("tables") or []):
            key = info.get("key")
            pos = info.get("pos") or []
            shelves = info.get("shelves") or []
            if not key or len(pos) < 3:
                continue
            clean = []
            for spot in shelves:
                if len(spot) >= 3:
                    clean.append((spot[0], spot[1], spot[2]))
            busy = 1 if info.get("busy") else 0
            is_open = 1 if info.get("open") else 0
            alive.add(key)
            old = self.mTables.get(key)
            if old is None:
                print("===HET=== 收到粒子状态 台=%s 书架=%d 开=%d 附魔中=%d"
                      % (key, len(clean), is_open, busy))
            elif old.get("busy") != busy or (old.get("open") or 0) != is_open:
                print("===HET=== 台面状态变化 台=%s 开=%d 附魔中=%d" % (key, is_open, busy))
            self.mTables[key] = {
                "pos": (pos[0], pos[1], pos[2]),
                "shelves": clean,
                "recv": now,
                "busy": busy,
                "open": is_open,
            }
            self._ApplyBook(key, (pos[0], pos[1], pos[2]), is_open)
        for key in list(self.mTables.keys()):
            if key not in alive and now - self.mTables[key]["recv"] > STALE_TIME:
                info = self.mTables.pop(key)
                self._ApplyBook(key, info.get("pos") or (0, 0, 0), 0)

    # ------------------------------------------------------------------ 定时推进
    def OnStep(self):
        if self.mDead:
            return
        self._StepGate()

    def _Tick(self):
        now = time.time()
        for key in list(self.mTables.keys()):
            if now - self.mTables[key]["recv"] > STALE_TIME:
                info = self.mTables.pop(key)
                self._ApplyBook(key, info.get("pos") or (0, 0, 0), 0)
        keep = []
        for g in self.mGlyphs:
            if g["key"] in self.mTables:
                keep.append(g)
            else:
                self._DestroyEmitter(g.get("parId", 0))
        self.mGlyphs = keep
        if not self.mTables:
            return
        self._Launch(now)
        self._Advance(now)

    def _Launch(self, now):
        if not self._BindComp():
            if now - getattr(self, "mBindWarnAt", 0) > 3.0:
                self.mBindWarnAt = now
                print("===HET=== 粒子组件不可用，无法生成粒子")
            return
        for key, info in self.mTables.items():
            busy = bool(info.get("busy"))
            shelves = info.get("shelves") or []
            # 平时：没书架的台子不发粒子；附魔中：哪怕没书架也从四周汇聚
            if not shelves and not busy:
                continue
            maxGlyphs = BUSY_MAX_GLYPHS if busy else MAX_GLYPHS
            interval = BUSY_INTERVAL if busy else LAUNCH_INTERVAL
            flying = 0
            for glyph in self.mGlyphs:
                if glyph["key"] == key:
                    flying += 1
            if flying >= maxGlyphs:
                continue
            if now - self.mLastLaunch.get(key, 0) < interval:
                continue
            tablePos = info["pos"]
            if busy:
                # 加速混入：一半从书架来，一半从台子四周的圆环上凭空汇聚过来
                if shelves and random.random() < 0.5:
                    shelf = random.choice(shelves)
                    start = (shelf[0] + 0.5 + random.uniform(-0.16, 0.16),
                             shelf[1] + random.uniform(0.65, 1.05),
                             shelf[2] + 0.5 + random.uniform(-0.16, 0.16))
                else:
                    ang = random.uniform(0.0, 6.2832)
                    rad = random.uniform(RING_RADIUS[0], RING_RADIUS[1])
                    start = (tablePos[0] + 0.5 + math.cos(ang) * rad,
                             tablePos[1] + random.uniform(0.75, 1.45),
                             tablePos[2] + 0.5 + math.sin(ang) * rad)
                end = (tablePos[0] + 0.5 + random.uniform(-0.08, 0.08),
                       tablePos[1] + random.uniform(0.80, 0.92),
                       tablePos[2] + 0.5 + random.uniform(-0.08, 0.08))
                ctrl = ((start[0] + end[0]) * 0.5 + random.uniform(-0.2, 0.2),
                        max(start[1], end[1]) + random.uniform(0.25, 0.55),
                        (start[2] + end[2]) * 0.5 + random.uniform(-0.2, 0.2))
                fly = BUSY_FLY_TIME
            else:
                shelf = random.choice(shelves)
                start = (shelf[0] + 0.5 + random.uniform(-0.16, 0.16),
                         shelf[1] + random.uniform(0.65, 1.05),
                         shelf[2] + 0.5 + random.uniform(-0.16, 0.16))
                end = (tablePos[0] + 0.5 + random.uniform(-0.12, 0.12),
                       tablePos[1] + random.uniform(0.95, 1.15),
                       tablePos[2] + 0.5 + random.uniform(-0.12, 0.12))
                ctrl = ((start[0] + end[0]) * 0.5 + random.uniform(-0.35, 0.35),
                        max(start[1], end[1]) + random.uniform(0.45, 0.9),
                        (start[2] + end[2]) * 0.5 + random.uniform(-0.35, 0.35))
                fly = FLY_TIME
            self.mLastLaunch[key] = now
            parId = self._CreateEmitter(start)
            if not parId:
                continue    # 粒子建不出来，这一轮跳过
            self.mGlyphs.append({"key": key, "start": start, "ctrl": ctrl,
                                 "end": end, "t0": now, "parId": parId,
                                 "fly": fly, "busy": 1 if busy else 0})

    def _Advance(self, now):
        if not self.mGlyphs:
            return
        if not self._BindComp():
            return
        keep = []
        for glyph in self.mGlyphs:
            fly = glyph.get("fly") or FLY_TIME
            t = (now - glyph["t0"]) / fly
            parId = glyph.get("parId", 0)
            if t >= 1.0:
                self._DestroyEmitter(parId)
                continue
            if t < 0.0:
                keep.append(glyph)
                continue
            if glyph.get("busy"):
                # 加速混入：越靠近台心越快（t² 缓动）
                ease = t * t
            else:
                ease = t * t * (3.0 - 2.0 * t)
            point = _bezier(glyph["start"], glyph["ctrl"], glyph["end"], ease)
            if parId is not None and parId > 0:
                # 移动这一个发射器，粒子在身后留下轨迹
                try:
                    self.mComp.SetPos(parId, point)
                except Exception as e:
                    if now - getattr(self, "mMoveErrAt", 0) > 3.0:
                        self.mMoveErrAt = now
                        print("===HET=== 移动粒子发射器失败 %s" % (e,))
            elif parId is not None and parId < 0:
                # 旧接口：没有发射器 id，只能原地补一枚
                try:
                    self._Emit(PARTICLE_CHAIN[self.mParticleIdx], point)
                except Exception:
                    pass
            keep.append(glyph)
        self.mGlyphs = keep

    def Destroy(self):
        self.mDead = True
        for g in self.mGlyphs:
            self._DestroyEmitter(g.get("parId", 0))
        self.mTables = {}
        self.mGlyphs = []
        self.mAnimState = {}
        self.mAnimReady = {}
        try:
            game = self._Game()
            if game is not None and self.mTimerToken:
                game.CancelTimer(self.mTimerToken)
        except Exception:
            pass
        ClientSystem.Destroy(self)
