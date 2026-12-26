# -*- coding: utf-8 -*-
"""经验书（xpbook:experience_book）服务端逻辑

- 物品最多存储 30 级经验；人物经验大于 30 级时一次也只扣 30 级
- 潜行 + 右键：存入经验（人物不足 30 级时全部存入）
- 直接右键：取出书内全部经验
- 书内存储量写在物品的 extraId（xpbook:<级数>）里，并把耐久条当作进度条：
  max_damage = 302，空书保持满耐久（原版不显示耐久条 = 进度为零）；
  有经验时剩余耐久 = 1 + 存储级数 × 10（1 级 11，30 级 301，始终低于最大值所以能显示）
  写入后延迟一点用 SetItemDurability 再同步一次，避免使用物品事件里设置失效或进度不刷新
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

BOOK_ITEM = "xpbook:experience_book"
EXTRA_PREFIX = "xpbook:"
USER_DATA_KEY = "xpbook_stored"
MAX_LEVELS = 30
MAX_DAMAGE = 302          # 必须和物品 json 的 minecraft:max_damage 一致
PER_LEVEL_UNITS = 10      # 每存 1 级多 10 点剩余耐久
DURABILITY_SYNC_DELAY = 0.08   # 使用事件结束后再同步耐久条（秒）
USE_GAP = 0.35            # 多个使用事件同时到达时的去重间隔（秒）


class XpBookServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(XpBookServerSystem, self).__init__(namespace, systemName)
        print("===XpBook=== 经验书服务端系统加载成功")
        self.mLastUse = {}
        self.mDurabilitySync = []   # [(到期时间, playerId, 期望存储级数, 剩余耐久)]
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ItemUseAfterServerEvent",
                            self, self.OnUseItem)
        self.ListenForEvent(ns, sn, "ServerItemUseOnEvent",
                            self, self.OnUseItemOn)
        self.ListenForEvent(ns, sn, "ServerBlockUseEvent",
                            self, self.OnUseItemOn)
        self.ListenForEvent(ns, sn, "CraftItemOutputChangeServerEvent",
                            self, self.OnCraftOutput)

    # ------------------------------------------------------------------ 工具
    def _Tip(self, playerId, text):
        if not playerId:
            return
        try:
            compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
        except Exception:
            pass

    def _GetHeldItem(self, playerId):
        try:
            comp = compFactory.CreateItem(playerId)
        except Exception:
            return None
        carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
        try:
            item = comp.GetEntityItem(carried, 0, True)
            if item:
                return item
        except Exception:
            pass
        try:
            return comp.GetPlayerItem(carried, 0, True)
        except Exception:
            return None

    def _GetHeldBook(self, playerId):
        item = self._GetHeldItem(playerId)
        if not item:
            return None
        name = item.get("newItemName") or item.get("itemName") or ""
        if name != BOOK_ITEM:
            return None
        return item

    def _IsSneaking(self, playerId):
        try:
            comp = compFactory.CreatePlayer(playerId)
            fn = getattr(comp, "isSneaking", None)
            if not callable(fn):
                fn = getattr(comp, "IsSneaking", None)
            if callable(fn):
                return bool(fn())
        except Exception:
            pass
        return False

    def _GetLevel(self, playerId):
        try:
            comp = compFactory.CreateLv(playerId)
            fn = getattr(comp, "GetPlayerLevel", None)
            if callable(fn):
                return int(fn())
        except Exception:
            pass
        try:
            comp = compFactory.CreateExp(playerId)
            fn = getattr(comp, "GetPlayerExpLevel", None)
            if callable(fn):
                return int(fn())
        except Exception:
            pass
        return None

    def _AddLevel(self, playerId, delta):
        try:
            comp = compFactory.CreateLv(playerId)
            return bool(comp.AddPlayerLevel(int(delta)))
        except Exception as e:
            print("===XpBook=== 修改玩家经验等级失败 %s" % (e,))
            return False

    def _Stored(self, item):
        """读取书里存的等级数（0~30）"""
        if not item:
            return 0
        extra = item.get("extraId")
        if extra is not None:
            extra = str(extra)
            if extra.startswith(EXTRA_PREFIX):
                try:
                    return max(0, min(MAX_LEVELS, int(extra[len(EXTRA_PREFIX):])))
                except Exception:
                    pass
        try:
            ud = item.get("userData") or {}
            val = ud.get(USER_DATA_KEY)
            if isinstance(val, dict):
                val = val.get("__value__")
            if val is not None:
                return max(0, min(MAX_LEVELS, int(val)))
        except Exception:
            pass
        return 0

    def _RemainingFor(self, stored):
        """存储等级对应的剩余耐久：0 级满耐久（不显示条），1~30 级线性 11~301"""
        stored = max(0, min(MAX_LEVELS, int(stored)))
        if stored <= 0:
            return MAX_DAMAGE
        return min(MAX_DAMAGE - 1, 1 + stored * PER_LEVEL_UNITS)

    def _ApplyState(self, item, stored):
        """把存储等级写进 extraId，并同步耐久条"""
        stored = max(0, min(MAX_LEVELS, int(stored)))
        newItem = dict(item)
        remaining = self._RemainingFor(stored)
        newItem["durability"] = MAX_DAMAGE - remaining
        newItem["extraId"] = EXTRA_PREFIX + str(stored)
        newItem["count"] = newItem.get("count", 1) or 1
        return newItem

    def _QueueDurabilitySync(self, playerId, expectedStored):
        """使用物品事件里 SetItemDurability 可能失效，延迟到事件结束后再设置一次。"""
        self.mDurabilitySync.append((
            time.time() + DURABILITY_SYNC_DELAY,
            str(playerId),
            int(expectedStored),
            self._RemainingFor(expectedStored),
        ))

    def Update(self):
        pending = getattr(self, "mDurabilitySync", None)
        if not pending:
            return
        now = time.time()
        due = [e for e in pending if e[0] <= now]
        if not due:
            return
        self.mDurabilitySync = [e for e in pending if e[0] > now]
        carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
        for _due, playerId, expectedStored, remaining in due:
            item = self._GetHeldBook(playerId)
            if not item or self._Stored(item) != expectedStored:
                continue
            try:
                comp = compFactory.CreateItem(playerId)
                comp.SetItemDurability(carried, 0, int(remaining))
                print("===XpBook=== 已同步耐久条 %s -> 剩余 %d/%d"
                      % (playerId, remaining, MAX_DAMAGE))
            except Exception as e:
                print("===XpBook=== 同步耐久条失败 %s" % (e,))

    def _WriteHeld(self, playerId, item, expectedStored):
        """把手持经验书写回引擎并核对；失败返回 False"""
        carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
        try:
            comp = compFactory.CreateItem(playerId)
        except Exception:
            return False
        for mode in ("set", "spawn"):
            try:
                if mode == "set":
                    comp.SetEntityItem(carried, item, 0)
                else:
                    comp.SpawnItemToPlayerCarried(item, playerId)
            except Exception as e:
                print("===XpBook=== 写回经验书(%s)失败: %s" % (mode, e))
                continue
            check = self._GetHeldBook(playerId)
            if check and self._Stored(check) == expectedStored:
                self._QueueDurabilitySync(playerId, expectedStored)
                return True
            print("===XpBook=== 写回经验书(%s)没生效 期望=%s 实际=%s"
                  % (mode, expectedStored, self._Stored(check)))
        return False

    # ------------------------------------------------------------------ 合成输出初始化
    def OnCraftOutput(self, args):
        """新合成的经验书先把耐久条设成「空」的状态"""
        if not isinstance(args, dict):
            return
        item = args.get("itemDict")
        if not isinstance(item, dict):
            return
        name = item.get("newItemName") or item.get("itemName") or ""
        if name != BOOK_ITEM:
            return
        try:
            init = self._ApplyState(item, 0)
            # 原地改一次，再把改好的字典放回 args，兼容引擎两种读取方式
            item.update(init)
            args["itemDict"] = item
            print("===XpBook=== 合成输出已初始化为 0 级")
        except Exception:
            pass

    # ------------------------------------------------------------------ 使用事件
    def OnUseItem(self, args):
        self._HandleUse(args)

    def OnUseItemOn(self, args):
        self._HandleUse(args)

    def _HandleUse(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId") or args.get("entityId")
        if not playerId:
            return
        playerId = str(playerId)
        item = self._GetHeldBook(playerId)
        if not item:
            return
        now = time.time()
        if now - self.mLastUse.get(playerId, 0.0) < USE_GAP:
            return
        self.mLastUse[playerId] = now

        stored = self._Stored(item)
        sneaking = self._IsSneaking(playerId)
        if not sneaking:
            # 直接右键：取出全部已存经验
            if stored > 0:
                self._Withdraw(playerId, item, stored)
            else:
                self._Tip(playerId, u"§e经验书里没有存储经验")
            return

        # 蹲下右键：只负责存入
        if stored >= MAX_LEVELS:
            self._Tip(playerId, u"§e经验书已存满 %d 级，直接右键可取出" % MAX_LEVELS)
            return
        level = self._GetLevel(playerId)
        if level is None:
            level = 0
        if level <= 0:
            self._Tip(playerId, u"§e人物没有可存入的经验")
            return
        self._Store(playerId, item, stored, level)

    def _Store(self, playerId, item, stored, level):
        capacity = MAX_LEVELS - stored
        take = min(MAX_LEVELS, capacity, level)
        if take <= 0:
            self._Tip(playerId, u"§e经验书已存满 %d 级" % MAX_LEVELS)
            return
        if not self._AddLevel(playerId, -take):
            self._Tip(playerId, u"§c扣除经验失败，请稍后再试")
            return
        newStored = stored + take
        newItem = self._ApplyState(item, newStored)
        if not self._WriteHeld(playerId, newItem, newStored):
            self._AddLevel(playerId, take)
            self._Tip(playerId, u"§c经验书写入失败，经验已退回")
            return
        self._Tip(playerId, u"§a已存入 %d 级经验（经验书 %d/%d）"
                  % (take, newStored, MAX_LEVELS))
        print("===XpBook=== %s 存入 %d 级，当前 %d/%d"
              % (playerId, take, newStored, MAX_LEVELS))

    def _Withdraw(self, playerId, item, stored):
        if stored <= 0:
            return
        if not self._AddLevel(playerId, stored):
            self._Tip(playerId, u"§c取回经验失败，请稍后再试")
            return
        newItem = self._ApplyState(item, 0)
        if not self._WriteHeld(playerId, newItem, 0):
            self._AddLevel(playerId, -stored)
            self._Tip(playerId, u"§c经验书取回失败，经验未扣除")
            return
        self._Tip(playerId, u"§a已取出 %d 级经验" % stored)
        print("===XpBook=== %s 取出 %d 级" % (playerId, stored))