# -*- coding: utf-8 -*-
"""熔岩行者（lavawalker:lava_walker）服务端逻辑

- 普通附魔，单级（最高 I 级），只能附在靴子上（JSON primary_slots: ["armor_feet"]）
- 穿着带熔岩行者的靴子靠近岩浆时，把脚边 2 格范围、脚下一层与脚部同层的
  岩浆 / 流动岩浆转换成岩浆块，效果类似冰霜行者
"""
import math

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

LEVEL_ID = serverApi.GetLevelId()

ENCHANT_ID = "lavawalker:lava_walker"
POLL_INTERVAL = 0.25        # 每 0.25 秒检查一次
RADIUS = 2                  # 水平半径 2 格（5×5）
LAVA_SHORTS = ("lava", "flowing_lava", "still_lava")
MAGMA_BLOCK = "minecraft:magma"


class LavaWalkerServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(LavaWalkerServerSystem, self).__init__(namespace, systemName)
        print("===LavaWalker=== 熔岩行者服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorPosType = enum.ItemPosType.ARMOR
        self.mFeetSlot = enum.ArmorSlotType.FOOT
        self.mWarnCount = 0
        self.mLogCount = 0
        self.mPollStarted = False
        self._StartTimer()
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "DamageEvent",
            self,
            self.OnDamage
        )

    def _StartTimer(self):
        try:
            gameComp = compFactory.CreateGame(LEVEL_ID)
            gameComp.AddRepeatedTimer(POLL_INTERVAL, self.PollLavaWalker)
            self.mPollStarted = True
            print("===LavaWalker=== 轮询定时器已启动（AddRepeatedTimer）")
        except Exception as e:
            print("===LavaWalker=== AddRepeatedTimer 不可用: %s，改用链式 AddTimer" % (e,))
            self._SchedulePoll()

    def _SchedulePoll(self):
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(POLL_INTERVAL, self._PollOnce)
            self.mPollStarted = True
        except Exception as e:
            print("===LavaWalker=== 轮询定时器启动失败: %s" % (e,))

    def _PollOnce(self):
        try:
            self.PollLavaWalker()
        except Exception as e:
            print("===LavaWalker=== 轮询一次出错: %s" % (e,))
        self._SchedulePoll()

    # ------------------------------------------------------------------ 工具
    def _HasLavaWalkerBoots(self, playerId):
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

    def _IsLava(self, blockName):
        if not blockName:
            return False
        short = blockName.split(":", 1)[-1].lower()
        return short in LAVA_SHORTS

    def _ConvertAround(self, playerId, blockComp):
        try:
            pos = compFactory.CreatePos(playerId).GetFootPos()
        except Exception:
            return
        if not pos or len(pos) < 3:
            return
        try:
            dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
        except Exception:
            return
        bx = int(math.floor(pos[0]))
        by = int(math.floor(pos[1]))
        bz = int(math.floor(pos[2]))
        for dy in (-1, 0):
            y = by + dy
            for dx in range(-RADIUS, RADIUS + 1):
                x = bx + dx
                for dz in range(-RADIUS, RADIUS + 1):
                    # 不把玩家自己身体所在的脚部方块变成实心岩浆块，避免卡住/窒息；
                    # 脚下那一层仍然会转换，玩家能站到岩浆块上
                    if dy == 0 and dx == 0 and dz == 0:
                        continue
                    z = bz + dz
                    try:
                        info = blockComp.GetBlockNew((x, y, z), dim)
                    except Exception:
                        continue
                    if not isinstance(info, dict):
                        continue
                    if not self._IsLava(info.get("name") or ""):
                        continue
                    try:
                        blockComp.SetBlockNew(
                            (x, y, z), {"name": MAGMA_BLOCK, "aux": 0}, 0, dim)
                    except Exception:
                        continue
                    if self.mLogCount < 5:
                        self.mLogCount += 1
                        print("===LavaWalker=== %s 将岩浆转换成岩浆块 @ %s"
                              % (playerId, (x, y, z)))

    # ------------------------------------------------------------------ 岩浆块伤害免疫
    def _IsMagmaCause(self, cause):
        if not cause:
            return False
        magmaCause = "magma"
        try:
            magmaCause = getattr(serverApi.GetMinecraftEnum().ActorDamageCause,
                                 "Magma", "magma")
        except Exception:
            magmaCause = "magma"
        cause = str(cause).lower()
        return cause == str(magmaCause).lower() or cause == "magma"

    def OnDamage(self, args):
        """穿熔岩行者靴子：免疫岩浆块伤害（不扣血、不触发受击抖动/击退）。"""
        if not isinstance(args, dict):
            return
        entityId = args.get("entityId") or args.get("id")
        if not entityId:
            return
        if not self._IsMagmaCause(args.get("cause")):
            return
        entityId = str(entityId)
        try:
            players = [str(p) for p in (serverApi.GetPlayerList() or [])]
        except Exception:
            return
        if entityId not in players:
            return
        if not self._HasLavaWalkerBoots(entityId):
            return
        args["damage"] = 0
        args["ignore"] = True
        args["knock"] = False

    # ------------------------------------------------------------------ 主循环
    def PollLavaWalker(self):
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            return
        blockComp = None
        for playerId in players:
            if not self._HasLavaWalkerBoots(playerId):
                continue
            if blockComp is None:
                try:
                    blockComp = compFactory.CreateBlockInfo(LEVEL_ID)
                except Exception as e:
                    if self.mWarnCount < 3:
                        self.mWarnCount += 1
                        print("===LavaWalker=== 创建方块组件失败: %s" % (e,))
                    return
            try:
                self._ConvertAround(playerId, blockComp)
            except Exception as e:
                if self.mWarnCount < 3:
                    self.mWarnCount += 1
                    print("===LavaWalker=== 处理玩家 %s 失败: %s" % (playerId, e))