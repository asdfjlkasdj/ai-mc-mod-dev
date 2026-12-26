# -*- coding: utf-8 -*-
"""夜晚事件 —— 客户端系统

1. 注册 / 显示顶部「狂欢之夜 / 畜牧业之夜 / 丰收夜」标题 HUD（3 秒，队列顺序播放）
2. 精英怪蓝紫色光环粒子：服务端下发精英怪 id 与坐标，客户端每 0.1 秒
   把 mymod:carnival_aura 发射器贴到精英怪身上（球形外壳蓝紫星芒）
"""
import time

import mod.client.extraClientApi as clientApi

ClientSystem = clientApi.GetClientSystemCls()
LEVEL_ID = clientApi.GetLevelId()
FACTORY = clientApi.GetEngineCompFactory()

MOD_NAME = "Script_BetterEnchant"
SERVER_SYSTEM = "CarnivalNightServerSystem"
SERVER_SYSTEMS = (
    "CarnivalNightServerSystem",
    "PastureNightServerSystem",
    "HarvestNightServerSystem",
)

UI_KEY = "carnivalHud"
UI_CLS = "Script_BetterEnchant.carnivalHud.CarnivalHudScreen"
UI_DEF = "carnivalHud.main"

EVENT_TITLE = "CarnivalNightUI"
EVENT_AURA = "CarnivalAuraState"
EVENT_SLEEP_TIP = "CarnivalSleepTip"

PARTICLE_AURA = "mymod:carnival_aura"
STEP = 0.1
EMITTER_LIFE = 1.15     # 发射器 active_time=1.5s，提前 0.35s 重建，保持连续
AURA_Y_OFFSET = 1.02    # 粒子球心放在生物身体中间


class CarnivalClientSystem(ClientSystem):
    def __init__(self, namespace, systemName):
        ClientSystem.__init__(self, namespace, systemName)
        print("===Carnival=== 客户端系统加载成功")
        self.mUIReady = False
        self.mPendingShows = []     # [(kind, seconds)] 在 UI 就绪前暂存
        self.mEliteId = ""
        self.mEliteDim = 0
        self.mServerPos = None
        self.mParComp = None
        self.mParKind = "system"
        self.mEmitter = 0
        self.mEmitterAt = 0.0
        self.mLastErrLog = 0.0
        self.mLastDimCheck = 0.0
        self.mLocalDim = None
        self.mDead = False
        self.mLastTick = 0.0

        self.ListenForEvent(clientApi.GetEngineNamespace(), clientApi.GetEngineSystemName(),
                            "UiInitFinished", self, self.OnUiInitFinished)
        for sys_name in SERVER_SYSTEMS:
            self.ListenForEvent(MOD_NAME, sys_name, EVENT_TITLE, self, self.OnCarnivalTitle)
        self.ListenForEvent(MOD_NAME, SERVER_SYSTEM, EVENT_AURA, self, self.OnAuraState)
        self.ListenForEvent(MOD_NAME, SERVER_SYSTEM, EVENT_SLEEP_TIP, self, self.OnSleepTip)
        self._StartTimer()

    # ------------------------------------------------------------------ UI
    def OnUiInitFinished(self, args=None):
        try:
            clientApi.RegisterUI(MOD_NAME, UI_KEY, UI_CLS, UI_DEF)
            clientApi.CreateUI(MOD_NAME, UI_KEY, {"isHud": 1})
            self.mUIReady = True
            print("===Carnival=== 夜晚标题 HUD 已注册")
        except Exception as e:
            print("===Carnival=== 注册标题 HUD 失败: %s" % (e,))
            return
        self._FlushPendingShows()

    def _FlushPendingShows(self):
        if not self.mPendingShows:
            return
        node = None
        try:
            node = clientApi.GetUI(MOD_NAME, UI_KEY)
        except Exception:
            node = None
        if node is None or not hasattr(node, "Enqueue"):
            return
        pending = self.mPendingShows
        self.mPendingShows = []
        for kind, seconds in pending:
            node.Enqueue(kind, seconds)

    def OnSleepTip(self, args=None):
        """客户端显示红色提示：优先用本模组自己的 HUD，绕开系统 tip 通道差异"""
        shownHud = False
        try:
            node = clientApi.GetUI(MOD_NAME, UI_KEY)
            if node is not None and hasattr(node, "ShowSleepTip"):
                node.ShowSleepTip()
                shownHud = True
        except Exception as e:
            print("===Carnival=== 客户端 HUD 红字提示失败: %s" % (e,))
        if not shownHud:
            text = u"§c狂欢之夜：现在不能睡觉！"
            playerId = clientApi.GetLocalPlayerId()
            try:
                FACTORY.CreateGame(playerId).SetTipMessage(text)
            except Exception as e:
                print("===Carnival=== 客户端 SetTipMessage 失败: %s" % (e,))

    def OnCarnivalTitle(self, args):
        if not isinstance(args, dict):
            args = {}
        try:
            seconds = float(args.get("seconds", 3.0))
        except (TypeError, ValueError):
            seconds = 3.0
        kind = str(args.get("kind") or "carnival")
        print("===Carnival=== 收到夜晚标题事件 kind=%s seconds=%.1f" % (kind, seconds))
        self._ShowTitle(seconds, kind)

    def _ShowTitle(self, seconds, kind="carnival"):
        node = None
        try:
            node = clientApi.GetUI(MOD_NAME, UI_KEY)
        except Exception:
            node = None
        if node is not None and hasattr(node, "Enqueue"):
            node.Enqueue(kind, seconds)
            return
        if node is not None and hasattr(node, "Show"):
            node.Show(seconds)
            return
        self.mPendingShows.append((kind, seconds))
        # 万一 UiInitFinished 还没来，补一次注册
        if not self.mUIReady:
            self.OnUiInitFinished()

    # ------------------------------------------------------------------ 精英光环
    def OnAuraState(self, args):
        if not isinstance(args, dict):
            return
        eliteId = args.get("eliteId") or ""
        if not eliteId:
            self._StopAura()
            return
        if str(eliteId) != str(self.mEliteId):
            self._StopAura()
            self.mEliteId = str(eliteId)
        try:
            self.mEliteDim = int(args.get("dim", 0))
        except (TypeError, ValueError):
            self.mEliteDim = 0
        pos = args.get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) >= 3:
            try:
                self.mServerPos = (float(pos[0]), float(pos[1]), float(pos[2]))
            except (TypeError, ValueError):
                pass

    def _StopAura(self):
        self.mEliteId = ""
        self.mServerPos = None
        self.mLocalDim = None
        if self.mEmitter:
            self._DestroyEmitter(self.mEmitter)
            self.mEmitter = 0
        self.mEmitterAt = 0.0

    def _BindParComp(self):
        if self.mParComp is not None:
            return True
        comp = None
        for owner in (None, LEVEL_ID):
            try:
                comp = FACTORY.CreateParticleSystem(owner)
            except Exception:
                comp = None
            if comp is not None:
                break
        if comp is None:
            try:
                comp = FACTORY.CreateParticle(LEVEL_ID)
            except Exception:
                comp = None
        if comp is None:
            return False
        self.mParComp = comp
        self.mParKind = "system" if hasattr(comp, "Create") else "legacy"
        return True

    def _DestroyEmitter(self, parId):
        if not parId or parId <= 0 or self.mParComp is None:
            return
        for fn_name in ("Remove", "Destroy", "Delete", "RemoveById"):
            fn = getattr(self.mParComp, fn_name, None)
            if callable(fn):
                try:
                    fn(parId)
                except Exception:
                    pass
                return

    def _ElitePos(self):
        """优先实时读取精英怪坐标；取不到就用服务端最近一次下发的坐标"""
        eid = self.mEliteId
        if eid:
            try:
                pos = FACTORY.CreatePos(eid).GetFootPos()
                if pos and len(pos) >= 3:
                    return (float(pos[0]), float(pos[1]), float(pos[2]))
            except Exception:
                pass
            try:
                pos = FACTORY.CreatePos(eid).GetPos()
                if pos and len(pos) >= 3:
                    return (float(pos[0]), float(pos[1]), float(pos[2]))
            except Exception:
                pass
        return self.mServerPos

    def _LocalDimId(self, now):
        if self.mLocalDim is not None and now - self.mLastDimCheck < 1.0:
            return self.mLocalDim
        self.mLastDimCheck = now
        try:
            self.mLocalDim = FACTORY.CreateDimension(
                clientApi.GetLocalPlayerId()).GetPlayerDimensionId()
        except Exception:
            self.mLocalDim = None
        return self.mLocalDim

    def _TickAura(self):
        if not self.mEliteId:
            return
        now = time.time()
        localDim = self._LocalDimId(now)
        if localDim is not None and self.mEliteDim is not None and localDim != self.mEliteDim:
            if self.mEmitter:
                self._DestroyEmitter(self.mEmitter)
                self.mEmitter = 0
            return
        pos = self._ElitePos()
        if pos is None:
            if self.mEmitter:
                self._DestroyEmitter(self.mEmitter)
                self.mEmitter = 0
            return
        if not self._BindParComp():
            return
        center = (pos[0], pos[1] + AURA_Y_OFFSET, pos[2])
        if self.mEmitter and now - self.mEmitterAt < EMITTER_LIFE:
            try:
                if self.mParKind == "legacy":
                    self.mParComp.CreateParticle(PARTICLE_AURA, center, (0.0, 0.0, 0.0))
                else:
                    self.mParComp.SetPos(self.mEmitter, center)
            except Exception as e:
                if now - self.mLastErrLog > 3.0:
                    self.mLastErrLog = now
                    print("===Carnival=== 更新精英光环位置失败: %s" % (e,))
            return
        if self.mEmitter:
            self._DestroyEmitter(self.mEmitter)
            self.mEmitter = 0
        try:
            if self.mParKind == "legacy":
                self.mParComp.CreateParticle(PARTICLE_AURA, center, (0.0, 0.0, 0.0))
                self.mEmitter = -1
            else:
                parId = self.mParComp.Create(PARTICLE_AURA, center, (0.0, 0.0, 0.0))
                if not parId:
                    raise RuntimeError("parId=0")
                self.mEmitter = parId
            self.mEmitterAt = now
        except Exception as e:
            if now - self.mLastErrLog > 3.0:
                self.mLastErrLog = now
                print("===Carnival=== 创建精英光环失败: %s" % (e,))

    # ------------------------------------------------------------------ 定时器
    def _StartTimer(self):
        print("===Carnival=== 客户端定时器已启动")
        self._ChainTimer()

    def _ChainTimer(self):
        if self.mDead:
            return
        try:
            FACTORY.CreateGame(LEVEL_ID).AddTimer(STEP, self._OnTimer)
        except Exception as e:
            if time.time() - self.mLastErrLog > 3.0:
                self.mLastErrLog = time.time()
                print("===Carnival=== 客户端 AddTimer 失败: %s" % (e,))

    def _OnTimer(self):
        if self.mDead:
            return
        now = time.time()
        if now - self.mLastTick >= STEP * 0.5:
            self.mLastTick = now
            try:
                self._TickAura()
            except Exception as e:
                if now - self.mLastErrLog > 3.0:
                    self.mLastErrLog = now
                    print("===Carnival=== 客户端 tick 异常: %s" % (e,))
            if self.mPendingShows:
                try:
                    self._FlushPendingShows()
                except Exception:
                    pass
            # 兜底推进标题 HUD 动画：引擎正常会每帧调用 ScreenNode.Update，
            # 这里再按 0.1s 推一次，保证每次触发都能完整播放并自动隐藏。
            try:
                node = clientApi.GetUI(MOD_NAME, UI_KEY)
                if node is not None and hasattr(node, "Update"):
                    node.Update()
            except Exception:
                pass
        self._ChainTimer()

    def Destroy(self):
        self.mDead = True
        self._StopAura()
        ClientSystem.Destroy(self)