# -*- coding: utf-8 -*-
"""伤害数字 服务端逻辑（训练人偶已移除）

- 用 DamageEvent 记下「谁打的谁」（近战 srcId 是玩家，远程 srcId 是箭）
- 用 ActuallyHurtServerEvent 拿护甲结算后的真实伤害
- 只有「本地玩家自己造成」的伤害才通过 NotifyToClient 发给这个玩家，
  所以每个人只会看到自己打出的数字
"""
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as questCommon
except ImportError:
    import enchantCommon as questCommon

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

SRC_WINDOW = 0.25        # DamageEvent -> ActuallyHurt 的时间窗
DEDUPE_SECONDS = 0.03    # 同一目标连续多段的去重窗口


class DamageServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(DamageServerSystem, self).__init__(namespace, systemName)
        print("===Damage=== 伤害数字服务端系统加载成功")
        # entityId -> (srcId, 时间戳)
        self.mLastSrc = {}
        # 箭 id -> 发射它的玩家
        self.mArrowOwner = {}
        # 箭 id -> 是否暴击（满蓄力射出的箭）
        self.mArrowCrit = {}
        # entityId -> 上次显示数字的时间
        self.mLastShow = {}
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "DamageEvent",
            self,
            self.OnDamage
        )
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ActuallyHurtServerEvent",
            self,
            self.OnActuallyHurt
        )

    # ------------------------------------------------------------------
    # 对外：登记自己射出的箭，弓射的伤害也能算到玩家头上
    # ------------------------------------------------------------------
    def RememberArrow(self, arrowId, playerId, crit=False):
        if not arrowId or not playerId:
            return
        if len(self.mArrowOwner) > 600:
            self.mArrowOwner.clear()
            self.mArrowCrit.clear()
        self.mArrowOwner[str(arrowId)] = str(playerId)
        if crit:
            self.mArrowCrit[str(arrowId)] = True

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    def _Players(self):
        try:
            return serverApi.GetPlayerList() or []
        except Exception:
            return []

    def _ResolvePlayer(self, srcId):
        """把伤害来源解析成玩家：近战是玩家本人，远程是自己的箭。"""
        if not srcId:
            return None
        srcId = str(srcId)
        if srcId in self._Players():
            return srcId
        owner = self.mArrowOwner.get(srcId)
        if owner and owner in self._Players():
            return owner
        return None

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def OnDamage(self, args):
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId")
        if not entityId:
            return
        entityId = str(entityId)
        srcId = args.get("srcId")
        now = time.time()
        if srcId:
            srcId = str(srcId)
            self.mLastSrc[entityId] = (srcId, now)
            if len(self.mLastSrc) > 600:
                self._PruneSrc(now)

    def _PruneSrc(self, now):
        for key in list(self.mLastSrc.keys()):
            if now - self.mLastSrc[key][1] > 5.0:
                del self.mLastSrc[key]

    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId")
        if not entityId:
            return
        entityId = str(entityId)
        try:
            damage = float(args.get("damage") or 0)
        except (TypeError, ValueError):
            return
        if damage <= 0:
            return
        now = time.time()
        srcInfo = self.mLastSrc.get(entityId)
        if not srcInfo or now - srcInfo[1] > SRC_WINDOW:
            return
        playerId = self._ResolvePlayer(srcInfo[0])
        if not playerId or playerId == entityId:
            return
        # 箭打出去的伤害用过了就可以忘了
        self.mArrowOwner.pop(srcInfo[0], None)
        crit = self.mArrowCrit.pop(srcInfo[0], False)
        self._ShowNumber(playerId, damage, entityId, now, crit)

    def _ShowNumber(self, playerId, damage, entityId, now, crit=False):
        if now - self.mLastShow.get(entityId, 0.0) < DEDUPE_SECONDS:
            return
        self.mLastShow[entityId] = now
        if len(self.mLastShow) > 500:
            self.mLastShow.clear()
        data = self.CreateEventData()
        data["damage"] = round(float(damage), 2)
        data["crit"] = bool(crit)
        self.NotifyToClient(playerId, questCommon.DAMAGE_NUMBER_EVENT, data)