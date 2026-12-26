# -*- coding: utf-8 -*-
"""富营养化（enrich:enrichment）服务端逻辑

- 手持带「富营养化」的锄头右键泥土 / 草方块：像原版锄头一样锄成普通耕地，
  同时把这块耕地的坐标记入存档（营养耕地 = 记录在案的普通耕地）
- 被踩成泥土 / 被挖掉 / 被替换后记录失效
- 营养耕地上成熟收获作物时额外产出一个小经验球，由 HarvestNightServerSystem 统一处理

坐标记录用字符串集合存在 Level ExtraData 里，只在锄地 / 破坏方块 / 收获时读写，
不做任何按 tick 的全图扫描，耕地数量多也不会造成卡顿。
"""
import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()
levelId = serverApi.GetLevelId()

ENRICH_ID = "enrich:enrichment"
TRACK_KEY = "better_enchant_nutrient_soil"
TARGET_BLOCKS = (
    "minecraft:dirt",
    "minecraft:grass",
    "minecraft:grass_block",
)
ABOVE_ALLOW = ("air", "", "short_grass", "tallgrass", "fern", "snow_layer")


def _ShortName(name):
    if not name:
        return ""
    raw = str(name).lower()
    return raw.split(":", 1)[1] if ":" in raw else raw


def _HasEnchant(itemDict, enchId):
    if not isinstance(itemDict, dict):
        return False
    for entry in itemDict.get("modEnchantData") or []:
        if isinstance(entry, dict):
            mid = entry.get("id") or entry.get("name") or entry.get("enchantId")
            lvl = entry.get("level") or entry.get("lvl") or 1
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            mid, lvl = entry[0], entry[1]
        else:
            continue
        if str(mid) == enchId:
            try:
                return int(lvl) > 0
            except (TypeError, ValueError):
                return True
    return False


class EnrichmentServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(EnrichmentServerSystem, self).__init__(namespace, systemName)
        print("===Enrichment=== 富营养化服务端系统加载成功")
        self.mBlockInfo = None
        self.mTracked = None
        self.mDirty = False
        self.mFlushStarted = False
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ItemUseOnAfterServerEvent",
            self,
            self.OnItemUseOnAfter,
        )
        # 兜底：使用前事件里也记一次（原版锄地由引擎完成，我们不拦截）
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ServerItemUseOnEvent",
            self,
            self.OnItemUseOnBefore,
        )
        # 真正可靠的原版方块右键事件：需要先把泥土/草方块加进交互白名单
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ServerBlockUseEvent",
            self,
            self.OnBlockUse,
        )
        try:
            wl = compFactory.CreateBlockUseEventWhiteList(levelId)
            for name in ("minecraft:dirt", "minecraft:grass", "minecraft:grass_block"):
                wl.AddBlockItemListenForUseEvent(name)
        except Exception as e:
            print("===Enrichment=== 注册泥土/草方块右键监听失败: %s" % (e,))
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "ServerPlayerTryDestroyBlockEvent",
            self,
            self.OnBlockDestroy,
        )

    # ------------------------------------------------------------------ 存档记录
    def _SoilKey(self, dim, x, y, z):
        return "%d|%d|%d|%d" % (int(dim), int(x), int(y), int(z))

    def _LoadTracked(self):
        if self.mTracked is not None:
            return self.mTracked
        data = None
        try:
            data = compFactory.CreateExtraData(levelId).GetExtraData(TRACK_KEY)
        except Exception:
            data = None
        self.mTracked = set(str(k) for k in data) if isinstance(data, (list, tuple)) else set()
        return self.mTracked

    def _MarkDirty(self):
        """标记改动，每秒统一写一次存档，避免短时间内大量锄地反复序列化整份记录"""
        self.mDirty = True
        if self.mFlushStarted:
            return
        try:
            compFactory.CreateGame(levelId).AddRepeatedTimer(1.0, self._FlushTracked)
            self.mFlushStarted = True
        except Exception:
            # 定时器不可用时退回立即保存
            self._FlushTracked()

    def _FlushTracked(self):
        if not self.mDirty:
            return
        self.mDirty = False
        try:
            compFactory.CreateExtraData(levelId).SetExtraData(TRACK_KEY, list(self.mTracked or ()))
        except Exception as e:
            self.mDirty = True
            print("===Enrichment=== 保存营养耕地记录失败: %s" % (e,))

    def _Forget(self, dim, x, y, z):
        tracked = self._LoadTracked()
        key = self._SoilKey(dim, x, y, z)
        if key in tracked:
            tracked.discard(key)
            self._MarkDirty()
            return True
        return False

    # ------------------------------------------------------------------ 事件
    def OnBlockDestroy(self, args):
        """挖掉记录过的耕地时清除记录，之后放普通耕地不再给加成"""
        if not isinstance(args, dict) or args.get("cancel"):
            return
        try:
            x = int(args.get("x"))
            y = int(args.get("y"))
            z = int(args.get("z"))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(str(args.get("playerId"))).GetPlayerDimensionId()
            except Exception:
                return
        try:
            key = self._SoilKey(dim, x, y, z)
        except (TypeError, ValueError):
            return
        if key not in self._LoadTracked():
            return
        short = _ShortName(args.get("fullName") or args.get("blockName") or "")
        if short not in ("farmland", ""):
            return
        self._Forget(dim, x, y, z)

    def _GetHeldItem(self, playerId, args):
        itemDict = (args or {}).get("itemDict")
        if isinstance(itemDict, dict) and itemDict:
            if _HasEnchant(itemDict, ENRICH_ID):
                return itemDict
        try:
            itemComp = compFactory.CreateItem(playerId)
            carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
            held = itemComp.GetEntityItem(carried, 0, True)
            if isinstance(held, dict):
                return held
        except Exception:
            pass
        return itemDict if isinstance(itemDict, dict) else {}

    def OnBlockUse(self, args):
        """右键泥土/草方块：手中的锄头带富营养化就记录该坐标（原版锄地照常进行）"""
        if not isinstance(args, dict):
            return
        playerId = args.get("playerId") or args.get("entityId")
        if not playerId:
            return
        clicked = _ShortName(args.get("blockName") or "")
        if clicked not in ("dirt", "grass", "grass_block"):
            return
        try:
            x = int(args.get("x"))
            y = int(args.get("y"))
            z = int(args.get("z"))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(str(playerId)).GetPlayerDimensionId()
            except Exception:
                return
        try:
            dim = int(dim)
            key = self._SoilKey(dim, x, y, z)
        except (TypeError, ValueError):
            return
        held = self._GetHeldItem(str(playerId), args)
        hasEnrich = bool(held) and _HasEnchant(held, ENRICH_ID)
        tracked = self._LoadTracked()
        if hasEnrich:
            if key not in tracked:
                tracked.add(key)
                self._MarkDirty()
            print("===Enrichment=== 记录营养耕地 %s" % (key,))
        elif key in tracked:
            tracked.discard(key)
            self._MarkDirty()

    def OnItemUseOnBefore(self, args):
        """使用前兜底：富营养化锄头点泥土/草方块时先记坐标（原版锄地照常进行）"""
        if not isinstance(args, dict):
            return
        playerId = args.get("entityId") or args.get("playerId")
        if not playerId:
            return
        held = args.get("itemDict")
        if not isinstance(held, dict) or not held:
            held = self._GetHeldItem(str(playerId), args)
        if not held or not _HasEnchant(held, ENRICH_ID):
            return
        try:
            x = int(args.get("x", args.get("blockX", 0)))
            y = int(args.get("y", args.get("blockY", 0)))
            z = int(args.get("z", args.get("blockZ", 0)))
            dim = int(args.get("dimensionId", 0))
        except (TypeError, ValueError):
            return
        clicked = _ShortName(args.get("blockName") or "")
        if clicked not in ("dirt", "grass", "grass_block"):
            return
        tracked = self._LoadTracked()
        key = self._SoilKey(dim, x, y, z)
        if key not in tracked:
            tracked.add(key)
            self._MarkDirty()

    def OnItemUseOnAfter(self, args):
        """玩家用物品点击方块之后：原版锄头已经把泥土/草方块锄成耕地，这里只负责记录/清除坐标"""
        if not isinstance(args, dict):
            return
        playerId = args.get("entityId") or args.get("playerId")
        if not playerId:
            return
        playerId = str(playerId)
        held = args.get("itemDict")
        if not isinstance(held, dict) or not held:
            held = self._GetHeldItem(playerId, args)
        hasEnrich = bool(held) and _HasEnchant(held, ENRICH_ID)
        try:
            x = int(args.get("x", args.get("blockX", 0)))
            y = int(args.get("y", args.get("blockY", 0)))
            z = int(args.get("z", args.get("blockZ", 0)))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                return
        try:
            dim = int(dim)
        except (TypeError, ValueError):
            return
        clicked = _ShortName(args.get("blockName") or "")
        if clicked not in ("dirt", "grass", "grass_block"):
            return
        if self.mBlockInfo is None:
            try:
                self.mBlockInfo = compFactory.CreateBlockInfo(levelId)
            except Exception:
                return
        try:
            info = self.mBlockInfo.GetBlockNew((x, y, z), dim) or {}
        except Exception:
            info = {}
        nowName = _ShortName(info.get("name") or "")
        key = self._SoilKey(dim, x, y, z)
        tracked = self._LoadTracked()
        if nowName == "farmland" and hasEnrich:
            # 富营养化锄头刚锄出来的原版耕地：记录坐标
            if key not in tracked:
                tracked.add(key)
                self._MarkDirty()
            print("===Enrichment=== 记录营养耕地 %s" % (key,))
        else:
            # 没变成耕地，或被普通锄头重新锄过：旧记录作废
            if key in tracked:
                tracked.discard(key)
                self._MarkDirty()