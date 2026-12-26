# -*- coding: utf-8 -*-
"""夜视（endure:night_vision）服务端逻辑

- 宝藏附魔，最高 I 级，只能附在头盔（JSON primary_slots: ["armor_head"]）
- 头盔戴在头上时，每 2 秒把夜视效果重置回 1 分钟（60 秒）：
  - 戴上后 2 秒内开始生效，持续期间一直保持 1 分钟倒计时
  - 不主动移除夜视效果，避免误删玩家自己喝的夜视药水
  - AddEffectToEntity 的规则：同等级下新持续时间更短不会覆盖旧的，
    因此玩家身上更长的夜视药水不会被刷成 1 分钟
"""
import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "endure:night_vision"
EFFECT_NAME = "night_vision"
EFFECT_DURATION = 60
POLL_INTERVAL = 2.0


class NightVisionServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(NightVisionServerSystem, self).__init__(namespace, systemName)
        print("===NightVision=== 夜视服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorPosType = enum.ItemPosType.ARMOR
        self.mHeadSlot = enum.ArmorSlotType.HEAD
        self.mWarnCount = 0
        self.mPollStarted = False
        self._StartTimer()

    def _StartTimer(self):
        # ServerSystem 自身没有 AddRepeatedTimer，走 GameComponent，和 Endure 一样
        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
            gameComp.AddRepeatedTimer(POLL_INTERVAL, self.PollNightVision)
            self.mPollStarted = True
            print("===NightVision=== 轮询定时器已启动（AddRepeatedTimer）")
        except Exception as e:
            print("===NightVision=== AddRepeatedTimer 不可用: %s，改用链式 AddTimer" % (e,))
            self._SchedulePoll()

    def _SchedulePoll(self):
        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
            gameComp.AddTimer(POLL_INTERVAL, self._PollOnce)
            self.mPollStarted = True
        except Exception as e:
            print("===NightVision=== 轮询定时器启动失败: %s" % (e,))

    def _PollOnce(self):
        try:
            self.PollNightVision()
        except Exception as e:
            print("===NightVision=== 轮询一次出错: %s" % (e,))
        self._SchedulePoll()

    def _HasNightVisionHelmet(self, playerId):
        try:
            item = compFactory.CreateItem(playerId).GetEntityItem(
                self.mArmorPosType, self.mHeadSlot, True)
        except Exception:
            return False
        if not item:
            return False
        for entry in item.get("modEnchantData") or []:
            try:
                if entry[0] == ENCHANT_ID and int(entry[1]) > 0:
                    return True
            except Exception:
                pass
            try:
                if isinstance(entry, dict) and entry.get("id") == ENCHANT_ID \
                        and int(entry.get("level", 1)) > 0:
                    return True
            except Exception:
                pass
        return False

    def PollNightVision(self):
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            return
        for playerId in players:
            if not self._HasNightVisionHelmet(playerId):
                continue
            try:
                effectComp = compFactory.CreateEffect(playerId)
                effectComp.AddEffectToEntity(EFFECT_NAME, EFFECT_DURATION, 0, False)
            except Exception as e:
                # 只打印前几次，避免接口异常时每 2 秒刷屏
                if self.mWarnCount < 3:
                    self.mWarnCount += 1
                    print("===NightVision=== 添加夜视失败 %s: %s" % (playerId, e))