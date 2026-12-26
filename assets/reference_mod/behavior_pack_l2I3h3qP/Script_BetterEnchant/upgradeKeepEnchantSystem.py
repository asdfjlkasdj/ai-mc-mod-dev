# -*- coding: utf-8 -*-
"""金属武器升级保留附魔

铁/金/钻石/黑曜石弓、铁/金/钻石/下界合金弩在 3×3 工作台上升级时，
把上一级武器上的原版附魔（enchantData）和自定义附魔（modEnchantData）
原样转移到新武器上。

实现方式：
1. UIContainerItemChangedServerEvent 记录合成格 3×3 里出现过的可升级武器；
2. CraftItemOutputChangeServerEvent 检测到金属武器产出时，从合成格/缓存里
   找到上一级武器，记下它的附魔并挂起一条待补写记录；
3. 新武器进入背包后（InventoryItemChangedServerEvent），延迟一 tick 用
   AddEnchantToInvItem / AddModEnchantToInvItem 把附魔写到新武器所在槽位。
   （实测引擎会丢弃物品字典里的 enchantData，必须用槽位接口写入。）
"""
import time

import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
LEVEL_ID = serverApi.GetLevelId()

# PlayerUISlot.Crafting3x3Input1 .. Crafting3x3Input9
CRAFT_SLOTS = tuple(range(32, 41))
RECENT_TTL = 6.0          # 合成格缓存保留时间（秒）
PENDING_TTL = 20.0        # 待补写附魔记录保留时间（秒）
CHECK_INTERVAL = 0.1
REPAIR_DELAY = 0.05
MAX_ADD_TRIES = 3

# 新武器 -> 升级前的上一级武器
UPGRADE_MAP = {
    "metal_bow:iron_bow": "minecraft:bow",
    "metal_bow:gold_bow": "metal_bow:iron_bow",
    "metal_bow:diamond_bow": "metal_bow:gold_bow",
    "metal_bow:obsidian_bow": "metal_bow:diamond_bow",
    "metal_crossbow:iron_crossbow": "minecraft:crossbow",
    "metal_crossbow:gold_crossbow": "metal_crossbow:iron_crossbow",
    "metal_crossbow:diamond_crossbow": "metal_crossbow:gold_crossbow",
    "metal_crossbow:netherite_crossbow": "metal_crossbow:diamond_crossbow",
}

UPGRADE_SOURCES = tuple(set(UPGRADE_MAP.values()))


def _item_name(item):
    if not isinstance(item, dict):
        return ""
    return item.get("newItemName") or item.get("itemName") or ""


def _norm_mod(value):
    """把 modEnchantData 统一成 [(modId, level)]，兼容 list/tuple/dict。"""
    out = []
    if not value:
        return out
    entries = value
    if isinstance(value, dict):
        for k, v in value.items():
            try:
                out.append((str(k), int(v) or 1))
            except Exception:
                pass
        return out
    if isinstance(value, (list, tuple)):
        # 单条 ('id', 3) 也包成列表
        if len(value) == 2 and isinstance(value[0], basestring) \
                and not isinstance(value[1], (list, tuple, dict)):
            entries = [value]
        for entry in entries:
            mid = None
            lvl = 1
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                mid = entry[0]
                lvl = entry[1]
            elif isinstance(entry, dict):
                mid = entry.get("id") or entry.get("enchId") or entry.get("name")
                lvl = entry.get("level") or entry.get("lv") or 1
            if mid is None:
                continue
            try:
                lvl = int(lvl) or 1
            except Exception:
                lvl = 1
            out.append((str(mid), lvl))
    # 同 id 取最高等级
    merged = {}
    order = []
    for mid, lvl in out:
        if mid not in merged:
            order.append(mid)
            merged[mid] = lvl
        elif lvl > merged[mid]:
            merged[mid] = lvl
    return [(mid, merged[mid]) for mid in order]


def _norm_native(value):
    """把 enchantData 统一成 [(int enchantType, level)]。"""
    out = []
    if not value:
        return out
    entries = value
    if isinstance(value, dict):
        for k, v in value.items():
            try:
                out.append((int(k), int(v) or 1))
            except Exception:
                pass
        return out
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and isinstance(value[0], (int, long)) \
                and not isinstance(value[1], (list, tuple, dict)):
            entries = [value]
        for entry in entries:
            eid = None
            lvl = 1
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                eid = entry[0]
                lvl = entry[1]
            elif isinstance(entry, dict):
                eid = entry.get("id") or entry.get("enchantType") or entry.get("name")
                lvl = entry.get("level") or entry.get("lv") or 1
            if eid is None:
                continue
            try:
                eid = int(eid)
                lvl = int(lvl) or 1
            except Exception:
                continue
            out.append((eid, lvl))
    merged = {}
    order = []
    for eid, lvl in out:
        if eid not in merged:
            order.append(eid)
            merged[eid] = lvl
        elif lvl > merged[eid]:
            merged[eid] = lvl
    return [(eid, merged[eid]) for eid in order]


class UpgradeKeepEnchantServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(UpgradeKeepEnchantServerSystem, self).__init__(namespace, systemName)
        print("===Upgrade=== 金属武器升级保留附魔服务端系统加载成功")
        enum = serverApi.GetMinecraftEnum()
        self.mPosType = enum.ItemPosType.INVENTORY
        self.mGrid = {}       # playerId -> {slot: candidate}
        self.mRecent = {}     # playerId -> candidate
        self.mPending = {}    # playerId -> [pending]
        self.mTimerRunning = False
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "UIContainerItemChangedServerEvent",
                            self, self.OnUIItemChanged)
        self.ListenForEvent(ns, sn, "CraftItemOutputChangeServerEvent",
                            self, self.OnCraftOutput)
        self.ListenForEvent(ns, sn, "InventoryItemChangedServerEvent",
                            self, self.OnInventoryChanged)

    # ------------------------------------------------------------------ 工具
    def _GetUIItem(self, playerId, slot):
        try:
            item = compFactory.CreateItem(playerId).GetPlayerUIItem(
                playerId, slot, True)
            if isinstance(item, dict) and item:
                return item
        except Exception:
            pass
        return None

    def _MakeCandidate(self, item):
        name = _item_name(item)
        if name not in UPGRADE_SOURCES:
            return None
        native = _norm_native(item.get("enchantData"))
        mods = _norm_mod(item.get("modEnchantData"))
        if not native and not mods:
            return None
        return {
            "name": name,
            "enchantData": native,
            "modEnchantData": mods,
            "time": time.time(),
        }

    def _Remember(self, playerId, slot, cand):
        if not isinstance(cand, dict):
            return
        cand = dict(cand)
        cand["slot"] = slot
        cand["time"] = time.time()
        grid = self.mGrid.get(playerId)
        if grid is None:
            grid = {}
            self.mGrid[playerId] = grid
        grid[slot] = cand
        self.mRecent[playerId] = cand

    def _ForgetSlot(self, playerId, slot):
        grid = self.mGrid.get(playerId)
        if grid:
            grid.pop(slot, None)

    def _FindSource(self, playerId, expected):
        now = time.time()
        # 1) 先读当前合成格：事件触发时材料可能还在
        for slot in CRAFT_SLOTS:
            item = self._GetUIItem(playerId, slot)
            if _item_name(item) != expected:
                continue
            cand = self._MakeCandidate(item)
            if cand:
                self._Remember(playerId, slot, cand)
                print("===Upgrade=== 从合成格读到升级材料 %s（槽位 %d）"
                      % (expected, slot))
                return cand
        # 2) 缓存里找（合成格可能在事件前就被清空）
        grid = self.mGrid.get(playerId) or {}
        for slot in CRAFT_SLOTS:
            cand = grid.get(slot)
            if not cand or cand.get("name") != expected:
                continue
            if now - float(cand.get("time") or 0) > RECENT_TTL:
                continue
            print("===Upgrade=== 从合成格缓存找到升级材料 %s（槽位 %d）"
                  % (expected, slot))
            return cand
        # 3) 最近放进合成格的武器
        cand = self.mRecent.get(playerId)
        if cand and cand.get("name") == expected \
                and now - float(cand.get("time") or 0) <= RECENT_TTL:
            print("===Upgrade=== 从最近记录找到升级材料 %s" % expected)
            return cand
        return None

    # ------------------------------------------------------------------ 事件
    def OnUIItemChanged(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        try:
            slot = int(args.get("slot"))
        except Exception:
            return
        if not playerId or slot not in CRAFT_SLOTS:
            return
        item = args.get("newItemDict")
        live = self._GetUIItem(playerId, slot)
        if _item_name(live):
            item = live
        cand = self._MakeCandidate(item)
        if cand:
            self._Remember(playerId, slot, cand)
            print("===Upgrade=== 合成格记录到可升级武器 %s（槽位 %d，原版附魔=%s，自定义=%s）"
                  % (cand["name"], slot, cand["enchantData"], cand["modEnchantData"]))
        else:
            # 引擎可能先把材料从合成格清掉再抛 CraftItemOutputChangeServerEvent：
            # 清掉时把最近候选的时间刷新一下，留给紧接着的合成事件兜底
            grid = self.mGrid.get(playerId) or {}
            old = grid.get(slot)
            if old and old.get("name") in UPGRADE_SOURCES:
                keep = dict(old)
                keep["time"] = time.time()
                self.mRecent[playerId] = keep
            self._ForgetSlot(playerId, slot)

    def OnCraftOutput(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        itemDict = args.get("itemDict") or {}
        result = _item_name(itemDict)
        expected = UPGRADE_MAP.get(result)
        if not playerId or not expected:
            return
        cand = self._FindSource(playerId, expected)
        if not cand:
            return
        pending = {
            "result": result,
            "source": expected,
            "enchantData": list(cand.get("enchantData") or []),
            "modEnchantData": list(cand.get("modEnchantData") or []),
            "created": time.time(),
            "readyAt": 0.0,
            "slot": None,
            "tries": 0,
        }
        self.mPending.setdefault(playerId, []).append(pending)
        self.mRecent.pop(playerId, None)
        print("===Upgrade=== 检测到金属升级 %s -> %s，待转移附魔：原版=%s 自定义=%s"
              % (expected, result, pending["enchantData"], pending["modEnchantData"]))
        self._EnsureTimer()

    def OnInventoryChanged(self, args):
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId")
        try:
            slot = int(args.get("slot"))
        except Exception:
            return
        if not playerId:
            return
        name = _item_name(args.get("newItemDict"))
        if not name:
            return
        pendings = self.mPending.get(playerId)
        if not pendings:
            return
        for p in pendings:
            if p.get("slot") is not None:
                continue
            if p.get("result") != name:
                continue
            p["slot"] = slot
            p["readyAt"] = time.time() + REPAIR_DELAY
            print("===Upgrade=== 新武器 %s 已进入背包槽位 %d，准备补写附魔"
                  % (name, slot))
            self._EnsureTimer()
            break

    # ------------------------------------------------------------------ 定时补写
    def _EnsureTimer(self):
        if self.mTimerRunning:
            return
        self.mTimerRunning = True
        try:
            compFactory.CreateGame(LEVEL_ID).AddTimer(CHECK_INTERVAL, self._Tick)
        except Exception as e:
            self.mTimerRunning = False
            print("===Upgrade=== 定时器启动失败: %s" % (e,))

    def _Tick(self):
        self.mTimerRunning = False
        now = time.time()
        for playerId in list(self.mPending.keys()):
            arr = self.mPending.get(playerId) or []
            remain = []
            for p in arr:
                if now - float(p.get("created") or now) > PENDING_TTL:
                    print("===Upgrade=== 待补写记录超时丢弃：%s" % p.get("result"))
                    continue
                readyAt = float(p.get("readyAt") or 0)
                if readyAt and now < readyAt:
                    remain.append(p)
                    continue
                done = False
                if p.get("slot") is not None:
                    done = self._ApplyAtSlot(playerId, int(p["slot"]), p)
                elif now - float(p.get("created") or now) >= 0.35:
                    # 兜底：背包变化事件没抓到具体槽位时，扫一遍背包
                    done = self._ScanInventory(playerId, p)
                if not done:
                    remain.append(p)
            if remain:
                self.mPending[playerId] = remain
            else:
                self.mPending.pop(playerId, None)
        if self.mPending:
            self._EnsureTimer()

    def _ApplyAtSlot(self, playerId, slot, pending):
        try:
            comp = compFactory.CreateItem(playerId)
            item = comp.GetPlayerItem(self.mPosType, slot, True)
        except Exception as e:
            print("===Upgrade=== 读取背包槽位 %d 失败: %s" % (slot, e))
            pending["readyAt"] = time.time() + CHECK_INTERVAL
            return False
        if _item_name(item) != pending.get("result"):
            # 可能还没真正写入，或玩家把武器挪走了
            if time.time() - float(pending.get("created") or 0) < 1.5:
                pending["readyAt"] = time.time() + CHECK_INTERVAL
                return False
            return self._ScanInventory(playerId, pending)
        return self._AddMissing(comp, playerId, slot, item, pending)

    def _ScanInventory(self, playerId, pending):
        try:
            comp = compFactory.CreateItem(playerId)
        except Exception:
            return False
        matches = []
        for slot in range(36):
            try:
                item = comp.GetPlayerItem(self.mPosType, slot, True)
            except Exception:
                continue
            if _item_name(item) != pending.get("result"):
                continue
            hasEnch = bool(item.get("enchantData") or item.get("modEnchantData"))
            matches.append((0 if hasEnch else 1, slot, item))
        if not matches:
            return False
        # 刚合成出来的新武器是白板，优先补写到没有附魔的那一把，避免误写到背包里的旧同名武器
        matches.sort(key=lambda x: -x[0])
        _, slot, item = matches[0]
        print("===Upgrade=== 在背包槽位 %d 找到新武器 %s"
              % (slot, pending.get("result")))
        return self._AddMissing(comp, playerId, slot, item, pending)

    def _AddMissing(self, comp, playerId, slot, item, pending):
        existingMod = {}
        existingNative = {}
        for mid, lvl in _norm_mod(item.get("modEnchantData")):
            existingMod[mid] = max(existingMod.get(mid, 0), lvl)
        for eid, lvl in _norm_native(item.get("enchantData")):
            existingNative[eid] = max(existingNative.get(eid, 0), lvl)
        try:
            for mid, lvl in _norm_mod(comp.GetInvItemModEnchantData(slot) or []):
                existingMod[mid] = max(existingMod.get(mid, 0), lvl)
        except Exception:
            pass
        try:
            for eid, lvl in _norm_native(comp.GetInvItemEnchantData(slot) or []):
                existingNative[eid] = max(existingNative.get(eid, 0), lvl)
        except Exception:
            pass

        failed = 0
        attempted = 0
        for mid, lvl in pending.get("modEnchantData") or []:
            if existingMod.get(mid, 0) >= lvl:
                continue
            attempted += 1
            ok = False
            try:
                ok = comp.AddModEnchantToInvItem(slot, mid, int(lvl))
            except Exception as e:
                print("===Upgrade=== 写自定义附魔 %s 失败: %s" % (mid, e))
            print("===Upgrade=== 槽位 %d 写入自定义附魔 %s lv=%d -> %s"
                  % (slot, mid, lvl, ok))
            if ok is False:
                failed += 1
        for eid, lvl in pending.get("enchantData") or []:
            if existingNative.get(eid, 0) >= lvl:
                continue
            attempted += 1
            ok = False
            try:
                ok = comp.AddEnchantToInvItem(slot, int(eid), int(lvl))
            except Exception as e:
                print("===Upgrade=== 写原版附魔 %s 失败: %s" % (eid, e))
            print("===Upgrade=== 槽位 %d 写入原版附魔 %s lv=%d -> %s"
                  % (slot, eid, lvl, ok))
            if ok is False:
                failed += 1

        try:
            gotMod = comp.GetInvItemModEnchantData(slot)
            gotNative = comp.GetInvItemEnchantData(slot)
            print("===Upgrade=== 附魔转移完成 %s 槽位 %d：原版=%s 自定义=%s"
                  % (pending.get("result"), slot, gotNative, gotMod))
        except Exception:
            pass

        if failed and attempted and pending.get("tries", 0) < MAX_ADD_TRIES:
            pending["tries"] = pending.get("tries", 0) + 1
            pending["readyAt"] = time.time() + CHECK_INTERVAL
            failed = 0  # 留给下一轮重试
            return attempted == 0
        self._ForgetSlot(playerId, slot)
        return True