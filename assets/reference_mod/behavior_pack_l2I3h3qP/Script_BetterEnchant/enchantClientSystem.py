# -*- coding: utf-8 -*-
"""更好的附魔 —— 客户端系统

只保留附魔 / 弓弩 / 伤害数字相关的东西（不像原工程那样还管饰品栏、背包、任务书）：
- 弓弩蓄力：开始使用 → 记时；松手 → 把真实按住秒数报给服务端
- 已上弦的弩：一点就发（PC 左键 / 右键 / 手机短按长按都拦）
- 准星：拉弓时显示；弩已上弦时常亮（和原版一样）
- 伤害数字：收到服务端事件后交给 damageHud 播
"""
import time

import mod.client.extraClientApi as clientApi

try:
    from Script_BetterEnchant import enchantCommon as questCommon
except ImportError:
    import enchantCommon as questCommon

ClientSystem = clientApi.GetClientSystemCls()


class EnchantClientSystem(ClientSystem):
    def __init__(self, namespace, systemName):
        ClientSystem.__init__(self, namespace, systemName)
        # 蓄力状态
        self.mAiming = False
        self.mAimStart = 0.0
        self.mCrosshairOn = False
        self.mCrosshairTick = 0
        # 弩：最近一次松手/停止使用时间，用于滤掉「上弦换物品连锁出的假使用」
        self.mLastReleaseAt = 0.0
        self.mLastChargedFire = 0.0
        # 靴子「二段跳」状态（本地离地判定）
        self.mJumpAir = False
        self.mJumpUsed = False
        self.mJumpGroundFrames = 0
        self.mJumpLastY = None
        self.mJumpTakeoffTime = 0.0
        self.mLastJumpRequest = 0.0
        print("===Enchant=== 客户端系统加载成功")

        self.ListenForEvent(
            clientApi.GetEngineNamespace(),
            clientApi.GetEngineSystemName(),
            "UiInitFinished",
            self,
            self.OnUiInitFinished
        )
        # 伤害数字：服务端只发给「打出这份伤害的玩家」
        self.ListenForEvent(
            questCommon.MOD_NAME,
            questCommon.DAMAGE_SERVER_SYSTEM_NAME,
            questCommon.DAMAGE_NUMBER_EVENT,
            self,
            self.OnDamageNumber
        )
        # 高阶附魔台屏幕提示：由客户端直接调用 Game 组件显示，打火石路径也能看到
        self.ListenForEvent(
            questCommon.MOD_NAME,
            "TableItemServerSystem",
            "HETScreenTip",
            self,
            self.OnHetScreenTip
        )
        # 原版音效：弓射击 / 高阶附魔台完成附魔
        for srvName in (questCommon.WEAPON_SERVER_SYSTEM_NAME,
                        questCommon.TABLE_SERVER_SYSTEM_NAME):
            self.ListenForEvent(
                questCommon.MOD_NAME,
                srvName,
                questCommon.SOUND_EVENT,
                self,
                self.OnPlayBetterSound
            )

        # 靴子「二段跳」：跳跃键按下 -> 通知服务端空中再跳一次。
        # 不同引擎版本事件名不同，两个都挂，靠 mJumpUsed 与服务端冷却去重。
        for jumpEventName in ("ClientJumpButtonPressDownEvent",
                              "ClientJumpButtonPressEvent"):
            try:
                self.ListenForEvent(
                    clientApi.GetEngineNamespace(),
                    clientApi.GetEngineSystemName(),
                    jumpEventName,
                    self,
                    self.OnJumpButtonPressed
                )
            except Exception as e:
                print("===DoubleJump=== 监听 %s 失败: %s" % (jumpEventName, e))
        # 远程武器蓄力：开始用官方的 StartUsing（明确支持弓/弩），
        # 松手用 Release / StopUsing。不挂指针点击事件，它们会在长按时误报释放。
        for startEventName in ("StartUsingItemClientEvent",
                               "ClientItemTryUseEvent"):
            self.ListenForEvent(
                clientApi.GetEngineNamespace(),
                clientApi.GetEngineSystemName(),
                startEventName,
                self,
                self.OnItemStartUse
            )
        for stopEventName in ("ItemReleaseUsingClientEvent",
                              "RangedWeaponReleaseUsingClientEvent",
                              "StopUsingItemClientEvent"):
            self.ListenForEvent(
                clientApi.GetEngineNamespace(),
                clientApi.GetEngineSystemName(),
                stopEventName,
                self,
                self.OnItemStopUseForCrosshair
            )

        # charged 弩「点一下就射」：每个输入事件用独立回调。
        #   LeftClickBeforeClientEvent  PC 普通模式左键（攻击那一下，可 cancel）
        #   TapBeforeClientEvent        手机/F11 短按（攻击或放置，可 cancel）
        #   HoldBeforeClientEvent       手机长按到判定点
        #   RightClickBeforeClientEvent PC 右键 / 新触控交互键
        #   AttackAnimBeginClientEvent  攻击动作开始（左键兜底，部分版本 Before 不派发时用它）
        # 只在手持 charged 弩时拦截；空弦弩完全放行，不影响长按蓄力。
        inputBindings = (
            ("LeftClickBeforeClientEvent", self.OnCrossbowLeftBefore),
            ("TapBeforeClientEvent", self.OnCrossbowTapBefore),
            ("HoldBeforeClientEvent", self.OnCrossbowHoldBefore),
            ("RightClickBeforeClientEvent", self.OnCrossbowRightBefore),
            ("AttackAnimBeginClientEvent", self.OnCrossbowAttackAnim),
        )
        for eventName, handler in inputBindings:
            try:
                self.ListenForEvent(
                    clientApi.GetEngineNamespace(),
                    clientApi.GetEngineSystemName(),
                    eventName,
                    self,
                    handler
                )
                print("===Weapon=== 已注册输入事件 %s" % eventName)
            except Exception as e:
                print("===Weapon=== 监听 %s 失败: %s" % (eventName, e))

    # ------------------------------------------------------------------
    # 已上弦弩：按下即发
    # ------------------------------------------------------------------
    def _CrossbowPressFire(self, tag, args):
        """charged 弩的一次真实按下：只请求发射，不 cancel 原版动作。"""
        try:
            held = self._HeldName()
        except Exception as e:
            held = ""
            print("===Weapon=== 输入[%s] 读手持异常: %s" % (tag, e))
        if held not in questCommon.CROSSBOW_CHARGED_IDS:
            return
        self._RequestChargedFire("click:" + tag)

    def OnCrossbowLeftBefore(self, args):
        self._CrossbowPressFire("L", args)

    def OnCrossbowTapBefore(self, args):
        self._CrossbowPressFire("TAP", args)

    def OnCrossbowHoldBefore(self, args):
        self._CrossbowPressFire("HOLD", args)

    def OnCrossbowRightBefore(self, args):
        self._CrossbowPressFire("R", args)

    def OnCrossbowAttackAnim(self, args):
        try:
            held = self._HeldName()
        except Exception:
            held = ""
        if held in questCommon.CROSSBOW_CHARGED_IDS:
            print("===Weapon=== 输入[ATKANIM] held=%s" % held)
            self._RequestChargedFire("attackanim")

    def _RequestChargedFire(self, source="use"):
        """通知服务端扣扳机。客户端 0.2s 去重，服务端还有 0.25s 去重。"""
        now = time.time()
        if now - getattr(self, "mLastChargedFire", 0.0) < 0.2:
            return
        self.mLastChargedFire = now
        self.mAiming = False
        self.mAimStart = 0.0
        print("===Weapon=== 客户端 charged 点击发射 source=%s" % source)
        try:
            self.NotifyToServer(questCommon.WEAPON_SHOOT_EVENT, {
                "playerId": clientApi.GetLocalPlayerId(),
                "duration": 0.0,
                "ratio": 1.0,
                "chargedFire": True,
            })
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 弓弩蓄力
    # ------------------------------------------------------------------
    def _BeginUse(self, itemName):
        # 已上弦的弩：这是「上弦之后的一次新按下」（PC 右键/手机点击使用都走这里），
        # 立即请求发射，不进入蓄力计时。上弦发生在按住中途，不会重新触发按下事件，
        # 所以不会把拉弦那一次按压误判成发射。
        held = self._HeldName() or itemName
        if held in questCommon.CROSSBOW_CHARGED_IDS or \
                itemName in questCommon.CROSSBOW_CHARGED_IDS:
            # 上弦是服务端换 charged 物品，物品同步可能连锁出一次 StartUsing。
            # 距上次松手太近的这次使用是假按压，必须忽略，否则会「一上弦就自动射」。
            sinceRelease = time.time() - getattr(self, "mLastReleaseAt", 0.0)
            if sinceRelease < 0.25:
                print("===Weapon=== 忽略上弦连锁使用 dt=%.3f" % sinceRelease)
                return
            self._RequestChargedFire("use")
            return
        if itemName not in questCommon.RANGED_ITEM_IDS:
            return
        now = time.time()
        start = getattr(self, "mAimStart", 0.0)
        # 计时起点只在「刚开始按」时记一次；残留起点超过 3 秒说明上一轮结束丢了，重开。
        if (not getattr(self, "mAiming", False)) or (now - start > 3.0):
            self.mAimStart = now
        self.mAiming = True
        # 弩拉弦过程不显示准星（对齐原版：上弦后瞄准时才有）；弓蓄力仍显示。
        if itemName in questCommon.BOW_ITEM_IDS:
            self._ApplyCrosshair(True)

    def _RequestShoot(self):
        """松手：把真实按住秒数报给服务端。蓄力是否满由服务端按武器判定。"""
        # 无论是否在蓄力都记录一次停止使用时刻，供 charged 连锁使用保护期判断。
        self.mLastReleaseAt = time.time()
        if not getattr(self, "mAiming", False):
            return
        held = self._HeldName()
        start = getattr(self, "mAimStart", 0.0)
        duration = max(0.0, time.time() - start) if start else 0.0
        charged = held in questCommon.CROSSBOW_CHARGED_IDS
        # 本体弩/弓极短的一下点击按原版处理：安静复位，不请求服务端。
        if not charged and duration < 0.08:
            self.mAiming = False
            self.mAimStart = 0.0
            self._ApplyCrosshair(False)
            return
        self.mAiming = False
        self.mAimStart = 0.0
        # 弓箭松手后立刻收起自绘准星（不能只等 _TickCrosshair 校准）
        if not charged:
            self._ApplyCrosshair(False)
        ratio = min(1.0, duration)
        try:
            self.NotifyToServer(questCommon.WEAPON_SHOOT_EVENT, {
                "playerId": clientApi.GetLocalPlayerId(),
                "duration": duration,
                "ratio": ratio,
            })
        except Exception:
            pass

    def _ItemNameOf(self, item):
        if isinstance(item, dict):
            return item.get("newItemName") or item.get("itemName") or ""
        return ""

    def _HeldName(self):
        """本地玩家手上物品的名字（拿不到返回空串）。"""
        try:
            playerId = clientApi.GetLocalPlayerId()
            itemComp = clientApi.GetEngineCompFactory().CreateItem(playerId)
        except Exception:
            return ""
        # 1) 官方手持接口
        try:
            name = self._ItemNameOf(itemComp.GetCarriedItem())
            if name:
                return name
        except Exception:
            pass
        # 2) 背包当前槽位：getUserData 分别试 False/True
        try:
            carried = clientApi.GetMinecraftEnum().ItemPosType.CARRIED
        except Exception:
            carried = 0
        for getUserData in (False, True):
            try:
                item = itemComp.GetEntityItem(carried, 0, getUserData)
            except Exception:
                item = None
            name = self._ItemNameOf(item)
            if name:
                return name
        return ""

    def _DebugDumpCarried(self, tag):
        """输入事件里读不到手持名时，把两种接口的原始返回打出来定位。"""
        try:
            playerId = clientApi.GetLocalPlayerId()
            itemComp = clientApi.GetEngineCompFactory().CreateItem(playerId)
            try:
                carriedItem = itemComp.GetCarriedItem()
            except Exception as e:
                carriedItem = "<GetCarriedItem err: %s>" % e
            try:
                posType = clientApi.GetMinecraftEnum().ItemPosType.CARRIED
                slotItem = itemComp.GetEntityItem(posType, 0, False)
            except Exception as e:
                slotItem = "<GetEntityItem err: %s>" % e
            print("===Weapon=== dump[%s] carried=%r slot=%r"
                  % (tag, carriedItem, slotItem))
        except Exception:
            pass

    def OnItemStartUse(self, args):
        """开始使用弓/弩（StartUsingItemClientEvent 或 TryUse 兜底）。"""
        if not isinstance(args, dict):
            return
        itemName = args.get("itemName") or args.get("newItemName") or ""
        if not itemName:
            itemDict = args.get("itemDict") or {}
            if isinstance(itemDict, dict):
                itemName = itemDict.get("itemName") or itemDict.get("newItemName") or ""
        self._BeginUse(itemName)

    def OnItemStopUseForCrosshair(self, args):
        # 引擎自己的松手/停止使用事件：能到就上报，多个事件由 mAiming 去重。
        self._RequestShoot()

    # ------------------------------------------------------------------
    # 准星
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # 靴子附魔：二段跳
    # ------------------------------------------------------------------
    def _TickJumpClient(self):
        """每帧看自己在不在空中；连续贴地 3 帧算落地，重置二段跳。"""
        try:
            playerId = clientApi.GetLocalPlayerId()
            motion = clientApi.GetEngineCompFactory().CreateActorMotion(playerId).GetMotion()
            pos = clientApi.GetEngineCompFactory().CreatePos(playerId).GetFootPos()
        except Exception:
            return
        if not pos or len(pos) < 3:
            return
        vy = 0.0
        if motion and len(motion) >= 3:
            try:
                vy = float(motion[1])
            except (TypeError, ValueError):
                vy = 0.0

        y = float(pos[1])
        dy = 0.0 if self.mJumpLastY is None else abs(y - self.mJumpLastY)
        self.mJumpLastY = y

        if abs(vy) < 0.08 and dy < 0.02:
            self.mJumpGroundFrames += 1
            if self.mJumpGroundFrames >= 3:
                self.mJumpAir = False
                self.mJumpUsed = False
        else:
            if not self.mJumpAir:
                # 刚离地：记下时刻，用来屏蔽「起跳那一帧」的误触发
                self.mJumpTakeoffTime = time.time()
            self.mJumpGroundFrames = 0
            self.mJumpAir = True

    def OnJumpButtonPressed(self, args):
        if isinstance(args, dict) and args.get("isDown") is False:
            return
        # 第一段交给原版：只处理「已经在空中、且这次额外跳跃还没用掉」
        if not self.mJumpAir or self.mJumpUsed:
            return
        now = time.time()
        # 刚起跳的 0.15 秒内不算二段跳，避免第一次跳就被加速
        if now - self.mJumpTakeoffTime < 0.15:
            return
        if now - self.mLastJumpRequest < 0.12:
            return
        self.mLastJumpRequest = now
        self.mJumpUsed = True
        try:
            self.NotifyToServer(questCommon.DOUBLE_JUMP_EVENT,
                                {"playerId": clientApi.GetLocalPlayerId()})
            print("===DoubleJump=== 已请求二段跳")
        except Exception as e:
            self.mJumpUsed = False
            print("===DoubleJump=== 请求二段跳失败: %s" % (e,))

    def _ApplyCrosshair(self, on):
        """统一开关自绘准星，保证 mCrosshairOn 与界面实际状态一致。"""
        self.mCrosshairOn = bool(on)
        self._SetCrosshair(bool(on))

    def _SetCrosshair(self, on):
        """自己画的准星，只在拉弓 / 已上弦时显示，不碰引擎的准星模式。"""
        try:
            node = clientApi.GetUI(questCommon.MOD_NAME, questCommon.CROSSHAIR_UI_KEY)
            if node is not None and hasattr(node, "SetOn"):
                node.SetOn(on)
        except Exception:
            pass

    def _TickCrosshair(self):
        """每 6 帧校准准星：弩已上弦时常亮，其余只在拉弦时亮。"""
        self.mCrosshairTick = getattr(self, "mCrosshairTick", 0) + 1
        if self.mCrosshairTick % 6 != 1:
            return
        itemName = self._HeldName()
        charged = itemName in questCommon.CROSSBOW_CHARGED_IDS
        aiming = getattr(self, "mAiming", False)
        # 弩拉满的瞬间主动上报一次完成上弦，不用等松手，对齐原版「拉满停在带箭状态」。
        # 服务端仍会按阈值校验并去重，随后的松手事件不会重复扣箭/换物品。
        if aiming and itemName in questCommon.CROSSBOW_ITEM_IDS:
            start = getattr(self, "mAimStart", 0.0)
            if start:
                chargeTick = 25
                info = questCommon.CROSSBOWS.get(itemName)
                if info:
                    chargeTick = info[1] or 25
                if time.time() - start >= float(chargeTick) / 20.0:
                    self._RequestShoot()
                    aiming = False
        # 准星：只有手持「已上弦的弩」时常亮；弓在蓄力时显示；
        # 弩拉弦过程中不显示准星（但上面的蓄力计时仍要跑，不能在这里清状态）。
        bowAiming = aiming and itemName in questCommon.BOW_ITEM_IDS
        want = charged or bowAiming
        # 只有手里已经不是任何远程武器（切走了）时，才丢弃残留的蓄力计时。
        if itemName not in questCommon.RANGED_ITEM_IDS:
            self.mAiming = False
            self.mAimStart = 0.0
        if want != getattr(self, "mCrosshairOn", False):
            self.mCrosshairOn = want
            self._SetCrosshair(want)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def OnUiInitFinished(self, args):
        print("===Enchant=== 收到 UiInitFinished，开始注册界面")
        clientApi.RegisterUI(
            questCommon.MOD_NAME,
            questCommon.CROSSHAIR_UI_KEY,
            questCommon.CROSSHAIR_UI_CLS,
            questCommon.CROSSHAIR_UI_DEF
        )
        clientApi.CreateUI(questCommon.MOD_NAME, questCommon.CROSSHAIR_UI_KEY,
                           {"isHud": 1})

        clientApi.RegisterUI(
            questCommon.MOD_NAME,
            questCommon.DAMAGE_UI_KEY,
            questCommon.DAMAGE_UI_CLS,
            questCommon.DAMAGE_UI_DEF
        )
        clientApi.CreateUI(questCommon.MOD_NAME, questCommon.DAMAGE_UI_KEY,
                           {"isHud": 1})

    def OnDamageNumber(self, args):
        if not isinstance(args, dict):
            return
        node = clientApi.GetUI(questCommon.MOD_NAME, questCommon.DAMAGE_UI_KEY)
        if node is not None and hasattr(node, "AddDamage"):
            node.AddDamage(args.get("damage", 0), args.get("crit", False))

    def OnHetScreenTip(self, args):
        """高阶附魔台提示：在本地客户端物品栏上方显示（服务端 SetOneTipMessage 对打火石路径无效）"""
        if not isinstance(args, dict):
            return
        text = args.get("text") or ""
        if not text:
            return
        playerId = clientApi.GetLocalPlayerId()
        factory = clientApi.GetEngineCompFactory()
        shown = False
        try:
            factory.CreateGame(playerId).SetTipMessage(text)
            shown = True
        except Exception as e:
            print("===HET=== 客户端 SetTipMessage 失败: %s" % (e,))
        if not shown:
            try:
                factory.CreateGame(playerId).SetPopupNotice(text, u"")
            except Exception as e:
                print("===HET=== 客户端 SetPopupNotice 兜底失败: %s" % (e,))

    def OnPlayBetterSound(self, args):
        """播放原版音效（弓射击 random.bow / 附魔台 block.enchanting_table.use）。"""
        if not isinstance(args, dict):
            return
        sound = args.get("sound")
        if not sound:
            return
        entityId = args.get("entityId") or clientApi.GetLocalPlayerId()
        try:
            comp = clientApi.GetEngineCompFactory().CreateCustomAudio(clientApi.GetLevelId())
            musicId = comp.PlayCustomMusic(sound, (0.0, 0.0, 0.0), 1.0, 1.0, False, entityId)
            print("===Sound=== 播放 %s -> %s" % (sound, musicId))
        except Exception as e:
            print("===Sound=== 播放 %s 失败: %s" % (sound, e))

    # ------------------------------------------------------------------
    # 每帧
    # ------------------------------------------------------------------
    def Update(self):
        try:
            super(EnchantClientSystem, self).Update()
        except Exception:
            pass
        self._TickCrosshair()
        self._TickJumpClient()
        # 弓弩玩家动作：由本系统每帧带动（本系统的 Update 已实测会持续被调用）
        try:
            heldSys = clientApi.GetSystem(questCommon.MOD_NAME, "HeldRenderClientSystem")
            if heldSys:
                heldSys.Pulse()
        except Exception:
            pass
