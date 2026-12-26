# -*- coding: utf-8 -*-
"""《更多的附魔》图鉴 —— 服务端系统
- 玩家首次进入世界时自动发放一本到背包
- 右键 / 手机端交互按钮使用图鉴时，通知客户端打开图鉴界面
"""
import json
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import guideCommon as guide
except Exception:
    try:
        import guideCommon as guide
    except Exception:
        guide = None

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
LEVEL_ID = serverApi.GetLevelId()
CARRIED = serverApi.GetMinecraftEnum().ItemPosType.CARRIED

SAVE_KEY = "enchant_guide_book_given"
USE_GAP = 0.45


class EnchantGuideServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(EnchantGuideServerSystem, self).__init__(namespace, systemName)
        print("===Guide=== 图鉴服务端系统加载成功")
        self.mLastUse = {}
        self.mGiven = None
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "AddServerPlayerEvent", self, self.OnAddPlayer)
        self.ListenForEvent(ns, sn, "ItemUseAfterServerEvent", self, self.OnUseItem)
        self.ListenForEvent(ns, sn, "ServerItemUseOnEvent", self, self.OnUseItemOn)
        self.ListenForEvent(ns, sn, "ServerBlockUseEvent", self, self.OnUseItemOn)

    # ------------------------------------------------------------------ 自动发放
    def OnAddPlayer(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("id") or args.get("playerId")
        if not playerId:
            return
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(1.2, self._GiveStarter, str(playerId))
        except Exception as e:
            print("===Guide=== 预约发放图鉴失败: %s" % (e,))

    def _LoadGiven(self):
        if self.mGiven is not None:
            return self.mGiven
        data = {}
        try:
            raw = compFactory.CreateExtraData(LEVEL_ID).GetExtraData(SAVE_KEY)
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    data = parsed
        except Exception:
            data = {}
        self.mGiven = data
        return self.mGiven

    def _SaveGiven(self):
        try:
            compFactory.CreateExtraData(LEVEL_ID).SetExtraData(
                SAVE_KEY, json.dumps(self.mGiven or {}))
        except Exception as e:
            print("===Guide=== 保存发放记录失败: %s" % (e,))

    def _GiveStarter(self, playerId):
        playerId = str(playerId or "")
        if not playerId:
            return
        given = self._LoadGiven()
        if given.get(playerId):
            return
        item = {
            "newItemName": guide.GUIDE_ITEM,
            "newAuxValue": 0,
            "count": 1,
        }
        ok = False
        try:
            ok = compFactory.CreateItem(playerId).SpawnItemToPlayerInv(item, playerId)
        except Exception as e:
            print("===Guide=== 发放图鉴到背包失败: %s" % (e,))
            ok = False
        if not ok:
            try:
                ok = compFactory.CreateItem(playerId).SpawnItemToPlayerCarried(item, playerId)
            except Exception as e:
                print("===Guide=== 发放图鉴到手持也失败: %s" % (e,))
                ok = False
        if ok:
            given[playerId] = 1
            self._SaveGiven()
            print("===Guide=== 已向 %s 自动发放《更多的附魔》" % (playerId,))
        else:
            print("===Guide=== 暂未发放成功，玩家下次进入时重试: %s" % (playerId,))

    # ------------------------------------------------------------------ 打开界面
    def _HeldGuide(self, playerId):
        if not guide:
            return None
        try:
            item = compFactory.CreateItem(playerId).GetEntityItem(CARRIED, 0, True)
        except Exception:
            item = None
        if not item:
            return None
        name = item.get("newItemName") or item.get("itemName") or ""
        if name == guide.GUIDE_ITEM:
            return item
        return None

    def OnUseItem(self, args):
        self._HandleUse(args)

    def OnUseItemOn(self, args):
        self._HandleUse(args)

    def _HandleUse(self, args):
        if not isinstance(args, dict) or not guide:
            return
        playerId = args.get("playerId") or args.get("entityId")
        if not playerId:
            return
        playerId = str(playerId)
        if not self._HeldGuide(playerId):
            return
        now = time.time()
        if now - self.mLastUse.get(playerId, 0.0) < USE_GAP:
            return
        self.mLastUse[playerId] = now
        try:
            self.NotifyToClient(playerId, guide.OPEN_EVENT, self.CreateEventData())
            print("===Guide=== %s 打开《更多的附魔》图鉴" % (playerId,))
        except Exception as e:
            print("===Guide=== 通知客户端打开图鉴失败: %s" % (e,))