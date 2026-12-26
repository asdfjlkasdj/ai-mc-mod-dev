# -*- coding: utf-8 -*-
"""二段跳（doublejump:double_jump）服务端逻辑

- 普通附魔，单级（最高 I 级），只能附在靴子上（JSON primary_slots: ["armor_feet"]）
- 跳跃高度逻辑照抄「更多饰品」腾云之靴的二段跳：
  - 客户端本地判定「已经在空中且这次跳跃还没用掉」，再发请求过来
  - 服务端校验靴子附魔后，读取当前运动并 SetPlayerMotion((vx, 0.48, vz))
  - 保留水平速度，竖直速度 0.48
"""
import time

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as questCommon
except ImportError:
    import enchantCommon as questCommon

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "doublejump:double_jump"
DOUBLE_JUMP_VELOCITY = 0.48  # 与「更多饰品」腾云之靴完全一致
MIN_REQUEST_INTERVAL = 0.2   # 4 tick 冷却，与「更多饰品」一致


class DoubleJumpServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(DoubleJumpServerSystem, self).__init__(namespace, systemName)
        print("===DoubleJump=== 二段跳服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorPosType = enum.ItemPosType.ARMOR
        self.mFeetSlot = enum.ArmorSlotType.FOOT
        self.mWarnCount = 0
        self.mLastRequest = {}
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            questCommon.MOD_NAME,
            questCommon.CLIENT_SYSTEM_NAME,
            questCommon.DOUBLE_JUMP_EVENT,
            self,
            self.OnDoubleJumpRequest
        )

    # ------------------------------------------------------------------ 工具
    def _HasDoubleJumpBoots(self, playerId):
        try:
            item = compFactory.CreateItem(playerId).GetEntityItem(
                self.mArmorPosType, self.mFeetSlot, True)
        except Exception:
            return False
        if not item:
            return False
        for entry in item.get("modEnchantData") or []:
            try:
                if isinstance(entry, dict):
                    if entry.get("id") == ENCHANT_ID and int(entry.get("level", 1)) > 0:
                        return True
                elif entry and entry[0] == ENCHANT_ID and int(entry[1]) > 0:
                    return True
            except Exception:
                continue
        return False

    def _GiveDoubleJump(self, playerId):
        try:
            motionComp = compFactory.CreateActorMotion(playerId)
            motion = motionComp.GetMotion() or (0.0, 0.0, 0.0)
            vx = float(motion[0]) if len(motion) > 0 else 0.0
            vz = float(motion[2]) if len(motion) > 2 else 0.0
            # 保留水平速度，给一个向上的初速度
            motionComp.SetPlayerMotion((vx, DOUBLE_JUMP_VELOCITY, vz))
        except Exception:
            try:
                compFactory.CreateActorMotion(playerId).SetMotion(
                    (0.0, DOUBLE_JUMP_VELOCITY, 0.0))
            except Exception as e:
                if self.mWarnCount < 3:
                    self.mWarnCount += 1
                    print("===DoubleJump=== 二段跳施加失败 %s: %s" % (playerId, e))

    # ------------------------------------------------------------------ 请求处理
    def OnDoubleJumpRequest(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            return
        if playerId not in players:
            return
        if not self._HasDoubleJumpBoots(playerId):
            return

        now = time.time()
        if now - self.mLastRequest.get(playerId, 0.0) < MIN_REQUEST_INTERVAL:
            return
        self.mLastRequest[playerId] = now
        self._GiveDoubleJump(playerId)