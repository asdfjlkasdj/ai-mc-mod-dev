# -*- coding: utf-8 -*-
"""附魔书 / 自定义武器 tooltip 同步（服务端）

- 自定义武器（三发弓、金属弓、金属弩、已上弦弩）：固定只显示「武器」，
  后面用 %enchanting% 接引擎生成的附魔名（只显示名字，不显示介绍）。
- 带自定义附魔的附魔书：显示「附魔名 + 等级 / 可附魔位置 / 效果介绍」。
- 附魔书被洗掉自定义附魔后，清掉之前写过的 customTips，恢复原版提示。
- 物品进入/移动/合成后由 InventoryItemChangedServerEvent 触发，延迟 0.08s
  重新读取槽位物品，再通过 ChangePlayerItemTipsAndExtraId 只改 tips，不动其他数据。
- 获得物品（ActorAcquiredItemServerEvent，例如创造模式拿附魔书）、切换主手
  （OnCarriedNewItemChangedServerEvent）、打开背包（PlayerInventoryOpenScriptServerEvent）
  也会立即刷新，保证不用拿到手上切换一次才显示完整介绍。
"""
import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as common
except Exception:
    try:
        import enchantCommon as common
    except Exception:
        common = None

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
LEVEL_ID = serverApi.GetLevelId()

INVENTORY_SIZE = 36
CHECK_INTERVAL = 0.08
BOOK_IDS = ("minecraft:enchanted_book", "minecraft:book")

try:
    _UNICODE = unicode
except NameError:
    _UNICODE = str


def _log(msg):
    """Py2 下中文格式化结果必须先转 utf-8 再 print，否则会 UnicodeDecodeError。"""
    try:
        if isinstance(msg, _UNICODE):
            msg = msg.encode("utf-8")
        print(msg)
    except Exception:
        pass


def _item_name(item):
    if not isinstance(item, dict):
        return ""
    return item.get("newItemName") or item.get("itemName") or ""


class EnchantTipsServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(EnchantTipsServerSystem, self).__init__(namespace, systemName)
        print("===EnchantTips=== 附魔书/武器提示同步系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mInvPosType = enum.ItemPosType.INVENTORY
        self.mDirty = {}          # playerId -> set(slot)
        self.mTimerRunning = False
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "InventoryItemChangedServerEvent", self, self.OnInventoryChanged)
        self.ListenForEvent(ns, sn, "AddServerPlayerEvent", self, self.OnAddServerPlayer)
        self.ListenForEvent(ns, sn, "ActorAcquiredItemServerEvent", self, self.OnActorAcquired)
        self.ListenForEvent(ns, sn, "OnCarriedNewItemChangedServerEvent", self, self.OnCarriedNewItemChanged)
        self.ListenForEvent(ns, sn, "PlayerInventoryOpenScriptServerEvent", self, self.OnInventoryOpen)

    def OnAddServerPlayer(self, args):
        """玩家进游戏时 1 秒后扫一遍背包，保证旧存档里的武器/附魔书也刷新提示。"""
        if not isinstance(args, dict):
            return
        playerId = args.get("id") or args.get("playerId")
        if not playerId:
            return
        self._DelayScan(playerId, 1.0)

    def _JoinScan(self, playerId):
        if not playerId:
            return
        self.mDirty.setdefault(playerId, set()).update(range(INVENTORY_SIZE))
        self._EnsureTimer()

    def _DelayScan(self, playerId, delay):
        if not playerId:
            return
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(delay, self._JoinScan, playerId)
        except Exception:
            self._JoinScan(playerId)

    def _TryFillBookTips(self, item):
        """如果 item 是带自定义附魔的附魔书，立刻把完整 tips 写进字典本身。"""
        if not common or not isinstance(item, dict):
            return False
        if _item_name(item) not in BOOK_IDS:
            return False
        tips = common.build_book_tips(item)
        if not tips:
            return False
        if item.get("customTips") == tips:
            return False
        try:
            item["customTips"] = tips
            return True
        except Exception:
            return False

    def OnActorAcquired(self, args):
        """获得物品（含创造模式拿自动注册的附魔书、捡起掉落附魔书）时立即刷新。"""
        if not isinstance(args, dict):
            return
        playerId = args.get("actor") or args.get("playerId") or args.get("entityId")
        item = args.get("itemDict")
        if self._TryFillBookTips(item):
            _log(u"===EnchantTips=== 获得附魔书写入完整 tips player=%s" % (playerId,))
        if playerId:
            # 刚获得时槽位可能还没落稳，补两次延迟全背包扫描
            self._DelayScan(playerId, 0.05)
            self._DelayScan(playerId, 0.35)

    def OnCarriedNewItemChanged(self, args):
        """切到主手的附魔书：马上写 tips，并扫一次背包。"""
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        self._TryFillBookTips(args.get("newItemDict"))
        if playerId:
            self._DelayScan(playerId, 0.05)

    def OnInventoryOpen(self, args):
        """打开背包/创造物品栏时提前刷新背包里所有附魔书，点击预览就是完整介绍。"""
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId") or args.get("id")
        if playerId:
            self._DelayScan(playerId, 0.05)
            self._DelayScan(playerId, 0.30)

    # ------------------------------------------------------------------ 事件与定时
    def OnInventoryChanged(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        try:
            slot = int(args.get("slot"))
        except Exception:
            slot = -1
        slots = self.mDirty.setdefault(playerId, set())
        if 0 <= slot < INVENTORY_SIZE:
            slots.add(slot)
        else:
            # 槽位拿不到（例如整包替换）时兜底扫全背包
            slots.update(range(INVENTORY_SIZE))
        self._EnsureTimer()

    def _EnsureTimer(self):
        if self.mTimerRunning:
            return
        self.mTimerRunning = True
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(CHECK_INTERVAL, self._Tick)
        except Exception as e:
            self.mTimerRunning = False
            _log(u"===EnchantTips=== 定时器启动失败: %s" % (e,))

    def _Tick(self):
        self.mTimerRunning = False
        dirty = self.mDirty
        self.mDirty = {}
        for playerId, slots in dirty.items():
            itemComp = compFactory.CreateItem(playerId)
            if not itemComp:
                continue
            for slot in sorted(slots):
                try:
                    item = itemComp.GetPlayerItem(self.mInvPosType, slot, True)
                except Exception:
                    item = None
                if not item:
                    continue
                self._UpdateSlot(itemComp, slot, item)
        if self.mDirty:
            self._EnsureTimer()

    # ------------------------------------------------------------------ 提示内容
    def _DesiredTips(self, item):
        """返回需要写入的 customTips；返回 None 表示不需要动这件物品。"""
        if not common:
            return None
        name = _item_name(item)
        if not name:
            return None
        if name in common.RANGED_ITEM_IDS:
            return common.build_weapon_tips()
        if name in BOOK_IDS:
            tips = common.build_book_tips(item)
            if tips is not None:
                return tips
            # 曾经带自定义附魔、后来被洗掉的附魔书：清掉旧 tips
            cur = item.get("customTips") or u""
            if name == "minecraft:enchanted_book" and cur:
                return u""
            return None
        return None

    def _UpdateSlot(self, itemComp, slot, item):
        desired = self._DesiredTips(item)
        if desired is None:
            return
        current = item.get("customTips") or u""
        if current == desired:
            return
        extraId = item.get("extraId") or u""
        try:
            ok = itemComp.ChangePlayerItemTipsAndExtraId(
                self.mInvPosType, slot, desired, extraId)
        except Exception as e:
            _log(u"===EnchantTips=== 槽 %d 写入 tips 异常: %s" % (slot, e))
            return
        if not ok:
            _log(u"===EnchantTips=== 槽 %d 写入 tips 失败 name=%s" % (slot, _item_name(item)))
        else:
            _log(u"===EnchantTips=== 槽 %d 更新 tips name=%s" % (slot, _item_name(item)))