# -*- coding: utf-8 -*-
"""不可摧毁 + 易损 服务端逻辑

不可摧毁（endure:indestructible）
- 普通附魔，只能附在头盔 / 胸甲 / 护腿 / 靴子
- 护甲耐久耗尽时不销毁，自动从装备栏卸下并放进背包，耐久保持 0
- 耐久 0 的装备再穿上会被立刻收回背包，等于穿不上

易损（endure:brittle）
- 诅咒附魔，装备与所有带耐久的物品都能附
- 每次耐久变化时把变化量放大一倍（耐久损耗加倍）

两个效果共用 ItemDurabilityChangedServerEvent：
先放大损耗，再判断是否耗尽、是否需要卸下入包。
"""
import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "endure:indestructible"
BRITTLE_ID = "endure:brittle"
POLL_INTERVAL = 1.0
DUR_MIN = -32768
DUR_MAX = 32767


class EndureServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(EndureServerSystem, self).__init__(namespace, systemName)
        print("===Endure=== 不可摧毁/易损服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mArmorPosType = enum.ItemPosType.ARMOR
        self.mArmorSlots = [
            (enum.ArmorSlotType.HEAD, u"头盔"),
            (enum.ArmorSlotType.BODY, u"胸甲"),
            (enum.ArmorSlotType.LEG, u"护腿"),
            (enum.ArmorSlotType.FOOT, u"靴子"),
        ]
        self.ListenEvent()

    def ListenEvent(self):
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ItemDurabilityChangedServerEvent",
            self,
            self.OnDurabilityChanged
        )
        # 重复定时器：ServerSystem 自己没有 AddRepeatedTimer 方法（老实现实机报过
        # "'EndureServerSystem' object has no attribute 'AddRepeatedTimer'"），
        # 改成走 GameComponent：CreateGame(levelId).AddRepeatedTimer(间隔, 回调)。
        # 万一这个版本的引擎没有 AddRepeatedTimer，就退化成「一次性 AddTimer 自己链」。
        self.mPollStarted = False
        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
            gameComp.AddRepeatedTimer(POLL_INTERVAL, self.PollArmor)
            self.mPollStarted = True
            print("===Endure=== 轮询定时器已启动（AddRepeatedTimer）")
        except Exception as e:
            print("===Endure=== AddRepeatedTimer 不可用: %s，改用链式 AddTimer" % (e,))
            self._SchedulePoll()

    def _SchedulePoll(self):
        """兜底：一次性定时器跑完再挂下一次，效果等同每秒轮询。"""
        try:
            gameComp = compFactory.CreateGame(serverApi.GetLevelId())
            gameComp.AddTimer(POLL_INTERVAL, self._PollOnce)
            self.mPollStarted = True
        except Exception as e:
            print("===Endure=== 轮询定时器启动失败: %s" % (e,))

    def _PollOnce(self):
        try:
            self.PollArmor()
        except Exception as e:
            print("===Endure=== 轮询一次出错: %s" % (e,))
        self._SchedulePoll()

    # ---------- 基础工具 ----------

    def _GetArmorItem(self, playerId, slotPos):
        try:
            return compFactory.CreateItem(playerId).GetEntityItem(self.mArmorPosType, slotPos, True)
        except Exception:
            return None

    def _EnchantLevel(self, itemDict, enchId):
        if not itemDict:
            return 0
        data = itemDict.get("modEnchantData") or []
        for entry in data:
            try:
                if entry[0] == enchId:
                    return int(entry[1]) or 1
            except Exception:
                pass
            try:
                if isinstance(entry, dict) and entry.get("id") == enchId:
                    return int(entry.get("level", 1)) or 1
            except Exception:
                pass
        return 0

    def _Remain(self, playerId, slotPos, item):
        """剩余耐久；拿不到返回 None（拿不到就不处理，避免误删）"""
        comp = compFactory.CreateItem(playerId)
        try:
            return int(comp.GetItemDurability(self.mArmorPosType, slotPos))
        except Exception:
            pass
        try:
            maxD = int(item.get("maxDurability") or item.get("max_damage") or 0)
            lost = int(item.get("durability") or 0)
            if maxD > 0:
                return maxD - lost
        except Exception:
            pass
        return None

    def _Tip(self, playerId, text):
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

    # ---------- 核心：卸下并入包 ----------

    def _Detach(self, playerId, slotPos, slotName, item):
        comp = compFactory.CreateItem(playerId)
        broken = dict(item)

        maxD = 0
        try:
            maxD = int(comp.GetItemMaxDurability(self.mArmorPosType, slotPos) or 0)
        except Exception:
            maxD = 0
        if maxD > 0:
            # itemDict 里的 durability 是「已损耗值」，拉满 = 剩余 0
            broken["durability"] = maxD

        try:
            ok = comp.SpawnItemToPlayerInv(broken, playerId, -1)
        except Exception as e:
            print("===Endure=== 放入背包异常: %s" % (e,))
            return False
        if not ok:
            self._Tip(playerId, u"§e不可摧毁：背包已满，%s 暂时留在身上" % slotName)
            return False

        try:
            comp.SetEntityItem(self.mArmorPosType, None, slotPos)
        except Exception as e:
            print("===Endure=== 卸下失败: %s" % (e,))

        self._Tip(playerId, u"§e不可摧毁：%s 耐久耗尽，已自动放入背包" % slotName)
        print("===Endure=== %s 的%s 已卸下并入包（耐久 0）" % (playerId, slotName))
        return True

    # ---------- 事件：易损加倍 + 不可摧毁拦截 ----------

    def OnDurabilityChanged(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("entityId")
        itemDict = args.get("itemDict") or {}
        if not playerId or not itemDict:
            return

        brittleLv = self._EnchantLevel(itemDict, BRITTLE_ID)
        keepLv = self._EnchantLevel(itemDict, ENCHANT_ID)
        if brittleLv <= 0 and keepLv <= 0:
            return

        before = args.get("durabilityBefore")
        after = args.get("durability")
        canChange = bool(args.get("canChange", True))
        newVal = None
        beforeInt = None
        afterInt = None
        try:
            beforeInt = int(before)
            afterInt = int(after)
        except Exception:
            beforeInt = None
            afterInt = None

        # 1) 易损：把这次变化量再放大一倍
        if brittleLv > 0 and canChange and beforeInt is not None and beforeInt != afterInt:
            delta = abs(afterInt - beforeInt)
            sign = 1 if afterInt > beforeInt else -1
            newVal = beforeInt + sign * delta * 2
            if newVal < DUR_MIN:
                newVal = DUR_MIN
            elif newVal > DUR_MAX:
                newVal = DUR_MAX
            try:
                args["durability"] = newVal
                print("===Endure=== 易损加倍 %s -> %s" % (afterInt, newVal))
            except Exception:
                pass

        if keepLv <= 0:
            return

        # 2) 不可摧毁：判断耐久是否已经耗尽
        target = None
        for slotPos, slotName in self.mArmorSlots:
            item = self._GetArmorItem(playerId, slotPos)
            if not item or self._EnchantLevel(item, ENCHANT_ID) <= 0:
                continue
            if (item.get("itemName") or item.get("newItemName")) != \
                    (itemDict.get("itemName") or itemDict.get("newItemName")):
                continue
            target = (slotPos, slotName, item)
            break
        if target is None:
            return

        slotPos, slotName, item = target
        remain = None
        # 剩余耐久语义下（变化后更小），事件给出的变化后值就是新的剩余耐久
        if newVal is not None and beforeInt is not None and afterInt <= beforeInt:
            remain = newVal
        if remain is None:
            remain = self._Remain(playerId, slotPos, item)
        if remain is None or remain > 0:
            return

        # 先抢回来，避免引擎在同一帧把物品销毁
        if canChange:
            try:
                args["durability"] = 1
            except Exception:
                pass
        self._Detach(playerId, slotPos, slotName, item)

    # ---------- 轮询：穿上耐久 0 的装备立刻收回 ----------

    def PollArmor(self):
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            return
        for playerId in players:
            for slotPos, slotName in self.mArmorSlots:
                item = self._GetArmorItem(playerId, slotPos)
                if not item or self._EnchantLevel(item, ENCHANT_ID) <= 0:
                    continue
                remain = self._Remain(playerId, slotPos, item)
                if remain is None or remain > 0:
                    continue
                self._Detach(playerId, slotPos, slotName, item)
