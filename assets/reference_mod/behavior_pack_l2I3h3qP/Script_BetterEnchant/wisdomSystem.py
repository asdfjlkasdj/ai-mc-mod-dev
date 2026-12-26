# -*- coding: utf-8 -*-
"""聪慧（wisdom:wisdom）服务端逻辑

- 宝藏附魔，最高 III 级，可附在斧 / 弓 / 剑上
- 击杀生物掉落的经验增加 20% + 10% × 等级
  （I 级 +30%，II 级 +40%，III 级 +50%）
- 引擎没有直接修改生物掉落经验的事件，这里按生物类型的基础经验值补发
  等量的额外经验球（专属经验球，只有击杀者能捡）
- 支持近战（斧/剑）与弓箭击杀：监听抛射物生成，记录箭的发射者与当时武器等级
"""
import math

import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import enchantCommon as common
except ImportError:
    import enchantCommon as common

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "wisdom:wisdom"
BASE_RATE = 0.20
PER_LEVEL = 0.10
MAX_TRACKED_PROJECTILES = 800

# 各生物的基础经验值（3D 版掉落经验的大致值；表中没有的按 2 点算）
BASE_XP = {
    # 敌对生物
    "zombie": 5, "zombie_villager": 5, "zombie_villager_v2": 5,
    "husk": 5, "drowned": 5, "skeleton": 5, "stray": 5, "bogged": 5,
    "wither_skeleton": 5, "creeper": 5, "spider": 5, "cave_spider": 5,
    "enderman": 5, "witch": 5, "pillager": 5, "vindicator": 5,
    "evoker": 10, "illusioner": 5, "ravager": 20, "vex": 3,
    "blaze": 10, "ghast": 5, "magma_cube": 2, "slime": 2,
    "silverfish": 5, "endermite": 3, "guardian": 10,
    "elder_guardian": 10, "shulker": 5, "phantom": 5, "warden": 5,
    "breeze": 5, "piglin": 5, "piglin_brute": 5, "hoglin": 5,
    "zoglin": 5, "zombified_piglin": 5,
    # Boss
    "wither": 50, "ender_dragon": 12000,
    # 动物 / 其它
    "chicken": 2, "cow": 2, "pig": 2, "sheep": 2, "rabbit": 2,
    "horse": 2, "donkey": 2, "mule": 2, "llama": 2, "wolf": 2,
    "cat": 2, "ocelot": 2, "fox": 2, "bee": 2, "turtle": 2,
    "panda": 2, "polar_bear": 2, "axolotl": 2, "goat": 2,
    "frog": 2, "camel": 2, "sniffer": 2, "armadillo": 2,
    "parrot": 2, "dolphin": 2, "squid": 2, "glow_squid": 2,
    "cod": 2, "salmon": 2, "tropical_fish": 2, "pufferfish": 2,
    "strider": 2,
    # 不掉经验的
    "bat": 0, "allay": 0, "villager": 0, "villager_v2": 0,
    "wandering_trader": 0, "iron_golem": 0, "snow_golem": 0,
    "skeleton_horse": 0, "zombie_horse": 0, "trader_llama": 0,
    "tadpole": 0, "armor_stand": 0, "npc": 0, "player": 0,
}
DEFAULT_XP = 2


class WisdomServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(WisdomServerSystem, self).__init__(namespace, systemName)
        print("===Wisdom=== 聪慧服务端系统加载成功")
        # 抛射物 entityId -> (玩家 entityId, 发射时武器上的聪慧等级)
        self.mProjectiles = {}
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "MobDieEvent", self, self.OnMobDie)
        self.ListenForEvent(ns, sn, "SpawnProjectileServerEvent",
                            self, self.OnProjectileSpawn)

    # ------------------------------------------------------------------ 工具
    def _GetHandItem(self, playerId):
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

    def _ModLevel(self, itemDict):
        if not itemDict:
            return 0
        for entry in itemDict.get("modEnchantData") or []:
            try:
                if entry[0] == ENCHANT_ID:
                    return max(0, int(entry[1]))
            except Exception:
                continue
        return 0

    def _IsEligibleWeapon(self, name):
        """聪慧只能附在斧头、弓、剑上；弩不算。"""
        if not name:
            return False
        try:
            bows = set(getattr(common, "BOW_ITEM_IDS", ()) or ())
        except Exception:
            bows = set()
        if name in bows:
            return True
        if not name.startswith("minecraft:"):
            return False
        short = name.split(":", 1)[1]
        if short == "bow":
            return True
        return short.endswith("_axe") or short.endswith("_sword")

    def _TypeName(self, entityId):
        try:
            comp = compFactory.CreateEngineType(entityId)
            return comp.GetEngineTypeStr() if comp else ""
        except Exception:
            return ""

    def _BaseXp(self, mobType):
        if not mobType:
            return DEFAULT_XP
        short = str(mobType).lower()
        if ":" in short:
            short = short.split(":", 1)[1]
        if short in BASE_XP:
            return int(BASE_XP[short])
        return DEFAULT_XP

    def _GetPos(self, entityId):
        try:
            comp = compFactory.CreatePos(entityId)
            return comp.GetFootPos() or comp.GetPos()
        except Exception:
            return None

    def _GetDim(self, entityId):
        try:
            return compFactory.CreateDimension(entityId).GetEntityDimensionId()
        except Exception:
            try:
                return compFactory.CreateDimension(entityId).GetPlayerDimensionId()
            except Exception:
                return 0

    # ------------------------------------------------------------------ 抛射物登记
    def OnProjectileSpawn(self, args):
        """玩家满不满足条件先记下来：弓射出的箭 -> 发射者 + 当时聪慧等级。"""
        if not isinstance(args, dict):
            return
        projectileId = args.get("projectileId")
        spawnerId = args.get("spawnerId")
        if not projectileId or not spawnerId:
            return
        proto = str(args.get("projectileIdentifier") or "").lower()
        if "arrow" not in proto:
            return
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            players = []
        spawnerId = str(spawnerId)
        if spawnerId not in players:
            return
        item = self._GetHandItem(spawnerId)
        if not item:
            return
        name = item.get("newItemName") or item.get("itemName") or ""
        if not self._IsEligibleWeapon(name):
            return
        lv = self._ModLevel(item)
        if lv <= 0:
            return
        if len(self.mProjectiles) > MAX_TRACKED_PROJECTILES:
            self.mProjectiles.clear()
        self.mProjectiles[str(projectileId)] = (spawnerId, lv)
        print("===Wisdom=== 登记弓箭 %s -> %s 聪慧 %d 级"
              % (projectileId, spawnerId, lv))

    # ------------------------------------------------------------------ 击杀
    def OnMobDie(self, args):
        if not isinstance(args, dict):
            return
        mobId = args.get("id")
        attacker = args.get("attacker")
        if not mobId or not attacker:
            return
        mobId = str(mobId)
        attacker = str(attacker)
        if mobId == attacker:
            return
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            players = []

        playerId = None
        lv = 0
        if attacker in players:
            # 近战：斧 / 剑
            item = self._GetHandItem(attacker)
            if item:
                name = item.get("newItemName") or item.get("itemName") or ""
                if self._IsEligibleWeapon(name):
                    got = self._ModLevel(item)
                    if got > 0:
                        playerId, lv = attacker, got
        else:
            # 远程：从抛射物登记表里找发射者和发射时的附魔等级
            info = self.mProjectiles.pop(attacker, None)
            if info:
                pid, plv = info
                if pid in players and plv > 0:
                    playerId, lv = pid, plv
        if not playerId or lv <= 0:
            return

        mobType = self._TypeName(mobId)
        base = self._BaseXp(mobType)
        if base <= 0:
            return
        rate = BASE_RATE + PER_LEVEL * lv
        bonus = max(1, int(base * rate + 0.5))
        if bonus <= 0:
            return

        pos = self._GetPos(mobId) or self._GetPos(playerId)
        if not pos:
            return
        dim = self._GetDim(mobId)
        spawnPos = (pos[0], pos[1] + 0.5, pos[2])
        ok = False
        try:
            expComp = compFactory.CreateExp(playerId)
            ok = bool(expComp.CreateExperienceOrb(bonus, spawnPos, True))
        except Exception as e:
            print("===Wisdom=== 生成额外经验球异常: %s" % (e,))
        print("===Wisdom=== %s 用 %s 击杀，基础经验=%d 聪慧=%d级 额外经验球=%d ok=%s"
              % (playerId, mobType, base, lv, bonus, ok))