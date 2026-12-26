# -*- coding: utf-8 -*-
"""更好的附魔 —— 自定义弓弩的拉弓 / 举弩动作（客户端）

原版玩家 root 控制器里，第三人称拉弓动作 third_person_bow_equipped / bow_and_arrow
只在 query.get_equipped_item_name == 'bow' 时触发；弩的 third_person_crossbow_equipped
只在 == 'crossbow' 时触发。自定义的金属弓、金属弩名字不是 bow / crossbow，
所以玩家手臂不会做双手拉弓、举弩瞄准的动作。

做法：脚本用 CreateQueryVariable 每帧写自定义 Molang 变量
  query.mod.be_bow_using  1 = 正手持金属弓蓄力
  query.mod.be_xbow_using 1 = 正手持金属弩拉弦
  query.mod.be_xbow_hold  1 = 正手持已上弦的弩
再用中国版专属接口 AddPlayerAnimationIntoState 把原版动画注入 root 控制器的
third_person 状态，条件只认这三个脚本变量（不依赖物品名查询，稳妥）。
attachable 的拉弓姿态也改成读同一组变量。
"""
import time
import mod.client.extraClientApi as clientApi


_DBG_PRINTED = [False]


def _Dbg(msg):
    """调试输出（平台禁用 os / 本地文件写入，改为静默）。"""
    return


ClientSystem = api = None
ClientSystem = clientApi.GetClientSystemCls()

BOW_IDS = (
    "triple_bow:bow",
    "metal_bow:iron_bow",
    "metal_bow:gold_bow",
    "metal_bow:diamond_bow",
    "metal_bow:obsidian_bow",
)
CROSSBOW_IDS = (
    "metal_crossbow:iron_crossbow",
    "metal_crossbow:gold_crossbow",
    "metal_crossbow:diamond_crossbow",
    "metal_crossbow:netherite_crossbow",
)
CROSSBOW_CHARGED_IDS = (
    "metal_crossbow:iron_crossbow_charged",
    "metal_crossbow:gold_crossbow_charged",
    "metal_crossbow:diamond_crossbow_charged",
    "metal_crossbow:netherite_crossbow_charged",
)

VAR_BOW = "query.mod.be_bow_using"
VAR_XBOW = "query.mod.be_xbow_using"
VAR_HOLD = "query.mod.be_xbow_hold"
VAR_FRAME = "query.mod.be_bow_frame"   # 0=待机 1/2/3=拉弓三帧（供渲染控制器选贴图）

# 各弓弩蓄满所需秒数（与 enchantCommon / weaponServerSystem 的 chargeTick 对齐）
BOW_FULL_SECONDS = {
    "triple_bow:bow": 20.0 / 20.0,
    "metal_bow:iron_bow": 20.0 / 20.0,
    "metal_bow:gold_bow": 10.0 / 20.0,
    "metal_bow:diamond_bow": 20.0 / 20.0,
    "metal_bow:obsidian_bow": 20.0 / 20.0,
}
XBOW_FULL_SECONDS = {
    "metal_crossbow:iron_crossbow": 25.0 / 20.0,
    "metal_crossbow:gold_crossbow": 13.0 / 20.0,
    "metal_crossbow:diamond_crossbow": 25.0 / 20.0,
    "metal_crossbow:netherite_crossbow": 25.0 / 20.0,
}


class HeldRenderClientSystem(ClientSystem):
    def __init__(self, namespace, systemName):
        ClientSystem.__init__(self, namespace, systemName)
        self.mApplied = False
        self.mApplyTries = 0
        self.mUsing = False
        self.mHeld = ""
        self.mLastVars = [None, None, None, None]
        self.mUseStart = 0.0
        print("===Enchant=== HeldRenderClientSystem 加载成功")
        _Dbg("init")

        for eventName in ("UiInitFinished", "OnLocalPlayerStopLoadingClientEvent"):
            try:
                self.ListenForEvent(
                    clientApi.GetEngineNamespace(),
                    clientApi.GetEngineSystemName(),
                    eventName,
                    self,
                    self.OnRetryApply
                )
            except Exception as e:
                print("===Enchant=== HeldRender 监听 %s 失败: %s" % (eventName, e))
        for startEventName in ("StartUsingItemClientEvent", "ClientItemTryUseEvent"):
            try:
                self.ListenForEvent(
                    clientApi.GetEngineNamespace(),
                    clientApi.GetEngineSystemName(),
                    startEventName,
                    self,
                    self.OnItemStartUse
                )
            except Exception as e:
                print("===Enchant=== HeldRender 监听 %s 失败: %s" % (startEventName, e))
        for stopEventName in ("ItemReleaseUsingClientEvent",
                              "RangedWeaponReleaseUsingClientEvent",
                              "StopUsingItemClientEvent"):
            try:
                self.ListenForEvent(
                    clientApi.GetEngineNamespace(),
                    clientApi.GetEngineSystemName(),
                    stopEventName,
                    self,
                    self.OnItemStopUse
                )
            except Exception as e:
                print("===Enchant=== HeldRender 监听 %s 失败: %s" % (stopEventName, e))
        try:
            self.ListenForEvent(
                clientApi.GetEngineNamespace(),
                clientApi.GetEngineSystemName(),
                "OnScriptTickClient",
                self,
                self.OnScriptTick
            )
        except Exception as e:
            print("===Enchant=== HeldRender 监听 OnScriptTickClient 失败: %s" % e)
        # 引擎的 Update / OnScriptTick 在部分客户端系统上不一定会被持续调用，
        # 用 GameComponent 的定时器兜底，保证每秒都有人重试注入、刷新 query 变量。
        try:
            gameComp = clientApi.GetEngineCompFactory().CreateGame(clientApi.GetLevelId())
            gameComp.AddRepeatedTimer(0.05, self._OnTimer)
            print("===Enchant=== HeldRender 定时器已启动（AddRepeatedTimer 0.05s）")
            _Dbg("timer ok")
        except Exception as e:
            print("===Enchant=== HeldRender 定时器启动失败: %s" % e)
            _Dbg("timer fail: %s" % e)
        self._Apply()

    # ------------------------------------------------------------------
    # 玩家动画注入
    # ------------------------------------------------------------------
    def OnRetryApply(self, args=None):
        if not self.mApplied:
            self._Apply()

    def _Apply(self):
        if self.mApplied:
            return
        self.mApplyTries += 1
        try:
            playerId = clientApi.GetLocalPlayerId()
        except Exception:
            playerId = None
        # 进入世界初始化阶段 GetLocalPlayerId 会返回占位 ID "-4294967295"，
        # 这时玩家实体还没创建，注入必定返回 False，要等真正进入世界再注入。
        if not playerId:
            if self.mApplyTries <= 3 or self.mApplyTries % 20 == 0:
                _Dbg("wait entity try=%d id=%s" % (self.mApplyTries, playerId))
                print("===Enchant=== HeldRender 等待玩家实体，第 %d 次 (id=%s)" % (self.mApplyTries, playerId))
            return
        try:
            comp = clientApi.GetEngineCompFactory().CreateActorRender(playerId)
        except Exception as e:
            print("===Enchant=== HeldRender 获取 ActorRender 失败: %s" % e)
            return

        # 先向玩家渲染数据登记自己的动画 key（原版 controller 里引用的 key 不能直接注入，
        # 官方 AddPlayerAnimation 示例就是先登记关键帧动画再到状态里引用）。
        # (自定义动画key, 原版动画全名, 状态内条件, scripts.animate 兜底条件)
        bowCond = "%s > 0.0" % VAR_BOW
        bowTpCond = "!variable.is_first_person && %s > 0.0" % VAR_BOW
        xbowCond = "%s > 0.0" % VAR_XBOW
        xbowTpCond = "!variable.is_first_person && %s > 0.0" % VAR_XBOW
        holdCond = "%s > 0.0" % VAR_HOLD
        holdTpCond = "!variable.is_first_person && %s > 0.0" % VAR_HOLD
        injections = (
            ("be.tp_bow", "animation.better_enchant.tp_bow_equipped", bowCond, bowTpCond, "third_person_bow_equipped"),
            ("be.bow_arrow", "animation.better_enchant.bow_and_arrow",
             "%s > 0.0 && query.has_target" % VAR_BOW,
             "!variable.is_first_person && %s > 0.0 && query.has_target" % VAR_BOW,
             "bow_and_arrow"),
            ("be.tp_crossbow", "animation.better_enchant.tp_crossbow_equipped", xbowCond, xbowTpCond, "third_person_crossbow_equipped"),
            ("be.crossbow_hold", "animation.better_enchant.crossbow_hold", holdCond, holdTpCond, "crossbow_hold"),
        )
        ok = 0
        saDetails = []
        details = []
        for animKey, realAnim, cond, scriptCond, vanillaKey in injections:
            # 1) 登记动画 key -> 资源包里的自定义动画名
            try:
                reg = comp.AddPlayerAnimation(animKey, realAnim)
            except Exception as e:
                reg = "EX:%s" % e
            # 2) 注入 root/third_person 状态（先用 root，再用完整控制器名）
            done = False
            try:
                ret = comp.AddPlayerAnimationIntoState("root", "third_person", animKey, cond)
                if ret is not False:
                    done = True
            except Exception as e:
                pass
            if not done:
                try:
                    ret2 = comp.AddPlayerAnimationIntoState(
                        "controller.animation.player.root", "third_person", animKey, cond)
                    if ret2 is not False:
                        done = True
                except Exception:
                    pass
            # 3) 不再额外挂 AddPlayerScriptAnimate：scripts/animate 是全局叠加层，
            #    会和 root 状态里注入的同一段手臂动画相加（手臂被转两遍，动作扭曲）。
            sa = None
            saDetails.append("%s:reg=%s,state=%s" % (animKey, reg, done))
            if done:
                ok += 1
            else:
                details.append("%s FAIL(reg=%s,state=%s)" % (animKey, reg, done))
        try:
            comp.RebuildPlayerRender()
        except Exception as e:
            print("===Enchant=== HeldRender RebuildPlayerRender 失败: %s" % e)
        if ok == len(injections):
            self.mApplied = True
            _Dbg("inject ok=%d/%d try=%d: %s" % (ok, len(injections), self.mApplyTries, " | ".join(saDetails)))
            print("===Enchant=== HeldRender 注入完成 %d/%d（第 %d 次尝试）: %s" % (ok, len(injections), self.mApplyTries, " | ".join(saDetails)))
            # 给玩家一条屏幕提示，便于确认脚本已生效（验证完可删）
            try:
                clientApi.GetEngineCompFactory().CreateGame(playerId).SetTipMessage(
                    u"§7[更好的附魔] 弓弩动作：注入 %d/%d" % (ok, len(injections))
                )
            except Exception:
                pass
        else:
            # 没成功就不置 mApplied，交给每帧 tick 继续重试（控制台节流输出）
            if self.mApplyTries <= 10 or self.mApplyTries % 60 == 0:
                _Dbg("not ready %d/%d try=%d: %s" % (ok, len(injections), self.mApplyTries, " | ".join(details) + " || " + " | ".join(saDetails)))
                print("===Enchant=== HeldRender 尚未就绪 %d/%d 第 %d 次: %s" % (ok, len(injections), self.mApplyTries, " | ".join(details)))
                try:
                    clientApi.GetEngineCompFactory().CreateGame(playerId).SetTipMessage(
                        u"§c[更好的附魔] 动作注入 %d/%d（持续重试）" % (ok, len(injections))
                    )
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # 手持物品与蓄力状态
    # ------------------------------------------------------------------
    def _HeldId(self):
        # 优先复用主客户端系统已经实测可用的手持物品读取（带背包槽位兜底）
        try:
            es = clientApi.GetSystem("Script_BetterEnchant", "EnchantClientSystem")
            if es is not None and hasattr(es, "_HeldName"):
                n = es._HeldName()
                if n:
                    return n
        except Exception:
            pass
        try:
            playerId = clientApi.GetLocalPlayerId()
            item = clientApi.GetEngineCompFactory().CreateItem(playerId).GetCarriedItem()
            if not item:
                return ""
            return item.get("newItemName") or item.get("itemName") or ""
        except Exception:
            return ""

    def _Kind(self, held):
        if held in BOW_IDS:
            return "bow"
        if held in CROSSBOW_IDS:
            return "xbow"
        if held in CROSSBOW_CHARGED_IDS:
            return "hold"
        return ""

    def OnItemStartUse(self, args=None):
        held = self._HeldId()
        self.mHeld = held
        if self._Kind(held) in ("bow", "xbow"):
            self.mUsing = True
            self.mUseStart = time.time()

    def OnItemStopUse(self, args=None):
        self.mUsing = False
        self.mUseStart = 0.0

    def _EnsureVars(self):
        """自定义 query.mod.* 必须先 Register 注册，之后 Set 才会生效。"""
        if getattr(self, "mVarsReady", False):
            return
        self.mVarRegTries = getattr(self, "mVarRegTries", 0) + 1
        try:
            playerId = clientApi.GetLocalPlayerId()
            comp = clientApi.GetEngineCompFactory().CreateQueryVariable(playerId)
            rets = []
            allOk = True
            for name in (VAR_BOW, VAR_XBOW, VAR_HOLD, VAR_FRAME):
                r = comp.Register(name, 0.0)
                rets.append("%s=%s" % (name, r))
                if r is False:
                    allOk = False
            if self.mVarRegTries <= 5 or self.mVarRegTries % 60 == 0:
                _Dbg("register(%d): %s" % (self.mVarRegTries, ", ".join(rets)))
            if allOk:
                self.mVarsReady = True
                self.mLastVars = [None, None, None, None]
        except Exception as e:
            if self.mVarRegTries <= 5:
                _Dbg("register FAIL: %s" % e)

    def _SetVar(self, idx, name, value):
        if self.mLastVars[idx] == value and getattr(self, "mVarsReady", False):
            return
        self.mLastVars[idx] = value
        try:
            playerId = clientApi.GetLocalPlayerId()
            comp = clientApi.GetEngineCompFactory().CreateQueryVariable(playerId)
            ret = comp.Set(name, value)
            _Dbg("var %s -> %s (ret=%s)" % (name, value, ret))
        except Exception as e:
            _Dbg("var %s FAIL: %s" % (name, e))
            print("===Enchant=== HeldRender 写 %s 失败: %s" % (name, e))

    # 引擎逐帧驱动：Update 被调用（实测），OnScriptTickClient 作为兜底
    def Update(self):
        try:
            super(HeldRenderClientSystem, self).Update()
        except Exception:
            pass
        self._Pulse()

    def Pulse(self):
        self._Pulse(True)

    def _OnTimer(self):
        self._Pulse(True)

    def OnScriptTick(self, args=None):
        self._Pulse()

    def _Pulse(self, force=False):
        now = time.time()
        if not force and now - getattr(self, "mLastPulse", 0.0) < 0.05:
            return
        self.mLastPulse = now
        if not getattr(self, "mPulseLogged", False):
            self.mPulseLogged = True
            _Dbg("first pulse")
            print("===Enchant=== HeldRender 逐帧驱动已启动")
        try:
            self.OnTick()
        except Exception as e:
            print("===Enchant=== HeldRender tick 异常: %s" % e)

    def OnTick(self, args=None):
        self._EnsureVars()
        if not self.mApplied:
            self.mApplyTick = getattr(self, "mApplyTick", 0) + 1
            if self.mApplyTick % 10 == 0:
                self._Apply()
        held = self._HeldId()
        kind = self._Kind(held)
        # 蓄力中状态优先取主客户端系统的 mAiming（它由引擎开始使用事件驱动，已实测可靠）
        aiming = False
        try:
            es = clientApi.GetSystem("Script_BetterEnchant", "EnchantClientSystem")
            if es is not None:
                aiming = bool(getattr(es, "mAiming", False))
        except Exception:
            pass
        if held != self.mHeld:
            self.mHeld = held
            if kind not in ("bow", "xbow"):
                self.mUsing = False
        using = (self.mUsing or aiming) and kind in ("bow", "xbow")
        if using and not getattr(self, "mLastUsing", False):
            _Dbg("using start held=%s kind=%s aim=%s" % (held, kind, aiming))
        elif not using and getattr(self, "mLastUsing", False):
            _Dbg("using stop held=%s kind=%s aim=%s" % (held, kind, aiming))
        self.mLastUsing = using
        self._SetVar(0, VAR_BOW, 1.0 if (using and kind == "bow") else 0.0)
        self._SetVar(1, VAR_XBOW, 1.0 if (using and kind == "xbow") else 0.0)
        self._SetVar(2, VAR_HOLD, 1.0 if kind == "hold" else 0.0)
        # 拉弓/拉弦进度 -> 贴图帧：0 待机，1/2/3 对应 pulling_0/1/2
        frame = 0.0
        if using:
            start = 0.0
            try:
                es = clientApi.GetSystem("Script_BetterEnchant", "EnchantClientSystem")
                if es is not None:
                    start = float(getattr(es, "mAimStart", 0.0) or 0.0)
            except Exception:
                start = 0.0
            if start <= 0.0:
                start = self.mUseStart
            if start > 0.0:
                if kind == "bow":
                    full = BOW_FULL_SECONDS.get(held, 1.0)
                else:
                    full = XBOW_FULL_SECONDS.get(held, 1.25)
                prog = (time.time() - start) / max(0.05, full)
                if prog >= 0.68:
                    frame = 3.0
                elif prog >= 0.34:
                    frame = 2.0
                else:
                    frame = 1.0
        self._SetVar(3, VAR_FRAME, frame)
        if self.mUsing and kind not in ("bow", "xbow"):
            self.mUsing = False
            self.mUseStart = 0.0