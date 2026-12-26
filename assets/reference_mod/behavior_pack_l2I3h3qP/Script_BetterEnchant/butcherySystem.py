# -*- coding: utf-8 -*-
"""屠宰场（butchery:butchery）普通附魔服务端逻辑

- 最高 III 级，只能附在剑 / 斧上
- 只对动物生效（猪、羊、牛、马、狗、猫等被动动物）
- 近战攻击动物：伤害 +30% × 等级
- 击杀动物：额外经验 +40% × 等级
  （引擎没有直接改掉落经验的事件，按 wisdomSystem.BASE_XP 的基础经验补发专属经验球）
- 对其他生物（玩家、村民、铁傀儡、敌对生物、骷髅马 / 僵尸马等）完全不生效
"""
import mod.server.extraServerApi as serverApi

try:
    from Script_BetterEnchant import wisdomSystem as wisdom
except ImportError:
    try:
        import wisdomSystem as wisdom
    except Exception:
        wisdom = None

ServerSystem = serverApi.GetServerSystemCls()
compFactory = serverApi.GetEngineCompFactory()

ENCHANT_ID = "butchery:butchery"
DAMAGE_PER_LEVEL = 0.30
XP_PER_LEVEL = 0.40

# 动物白名单（不含敌对生物、亡灵马、村民、傀儡等）
ANIMAL_TYPES = set([
    # 常见家畜 / 宠物
    "pig", "sheep", "cow", "mooshroom", "mushroom_cow", "horse", "donkey",
    "mule", "llama", "trader_llama", "wolf", "cat", "ocelot", "fox",
    "rabbit", "chicken",
    # 其他陆生动物
    "bee", "turtle", "panda", "polar_bear", "axolotl", "goat", "frog",
    "tadpole", "camel", "sniffer", "armadillo", "parrot", "bat", "strider",
    # 水生动物
    "dolphin", "squid", "glow_squid",
    "cod", "salmon", "tropical_fish", "pufferfish",
])

# wisdomSystem 里没有的动物基础经验兜底
FALLBACK_BASE_XP = {
    "mooshroom": 2, "mushroom_cow": 2,
}


class ButcheryServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(ButcheryServerSystem, self).__init__(namespace, systemName)
        print("===Butchery=== 屠宰场服务端系统加载成功")
        self.ListenEvent()

    def ListenEvent(self):
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ActuallyHurtServerEvent",
                            self, self.OnActuallyHurt)
        self.ListenForEvent(ns, sn, "MobDieEvent", self, self.OnMobDie)

    # ------------------------------------------------------------------ 工具
    def _CleanId(self, value):
        if value is None or isinstance(value, bool):
            return None
        key = str(value)
        if key in ("", "-1", "None", "none", "nil"):
            return None
        return key

    def _TypeName(self, entityId):
        try:
            comp = compFactory.CreateEngineType(entityId)
            return comp.GetEngineTypeStr() if comp else ""
        except Exception:
            return ""

    def _ShortType(self, entityId):
        raw = self._TypeName(entityId)
        if not raw:
            return ""
        low = str(raw).lower()
        if ":" in low:
            low = low.split(":", 1)[1]
        return low

    def _IsAnimal(self, entityId):
        return self._ShortType(entityId) in ANIMAL_TYPES

    def _HeldItem(self, entityId):
        try:
            comp = compFactory.CreateItem(entityId)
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

    def _ItemName(self, item):
        if not isinstance(item, dict):
            return ""
        name = item.get("newItemName") or item.get("itemName") or ""
        if name == "minecraft:air":
            return ""
        return str(name)

    def _IsSwordOrAxe(self, name):
        if not name:
            return False
        raw = name.lower()
        if ":" in raw:
            raw = raw.split(":", 1)[1]
        return raw.endswith("_sword") or raw.endswith("_axe")

    def _ModLevel(self, item):
        if not isinstance(item, dict):
            return 0
        for entry in item.get("modEnchantData") or []:
            try:
                if entry[0] == ENCHANT_ID:
                    return max(0, int(entry[1]))
            except Exception:
                continue
        return 0

    def _PlayerList(self):
        try:
            return [str(p) for p in (serverApi.GetPlayerList() or [])]
        except Exception:
            return []

    def _BaseXp(self, mobType):
        raw = str(mobType or "").lower()
        short = raw.split(":", 1)[1] if ":" in raw else raw
        if short in FALLBACK_BASE_XP:
            return int(FALLBACK_BASE_XP[short])
        if wisdom is not None:
            try:
                table = getattr(wisdom, "BASE_XP", {}) or {}
                if short in table:
                    return int(table[short])
                return int(getattr(wisdom, "DEFAULT_XP", 2))
            except Exception:
                pass
        return 2

    def _GetPos(self, entityId):
        try:
            comp = compFactory.CreatePos(entityId)
            return comp.GetFootPos() or comp.GetPos()
        except Exception:
            return None

    # ------------------------------------------------------------------ 伤害加成
    def OnActuallyHurt(self, args):
        if not isinstance(args, dict):
            return
        victimId = self._CleanId(args.get("entityId"))
        if not victimId:
            return
        try:
            damage = float(args.get("damage") or 0)
        except (TypeError, ValueError):
            return
        if damage <= 0:
            return

        cause = str(args.get("cause") or "").lower()
        if cause and cause != "entity_attack":
            return
        if self._CleanId(args.get("projectileId")):
            return

        attacker = self._CleanId(args.get("srcId") or args.get("attacker")
                                 or args.get("damageSrcId"))
        if not attacker or attacker == victimId:
            return
        players = self._PlayerList()
        if players and attacker not in players:
            return

        # 只对动物生效，且必须是近战手持剑 / 斧
        if not self._IsAnimal(victimId):
            return
        item = self._HeldItem(attacker)
        if not item or not self._IsSwordOrAxe(self._ItemName(item)):
            return
        lv = self._ModLevel(item)
        if lv <= 0:
            return

        newDamage = damage * (1.0 + DAMAGE_PER_LEVEL * lv)
        try:
            args["damage"] = newDamage
        except Exception:
            return
        print("===Butchery=== %s 屠宰场 %d 级 对 %s 伤害 %.2f -> %.2f"
              % (attacker, lv, self._ShortType(victimId), damage, newDamage))

    # ------------------------------------------------------------------ 击杀经验加成
    def OnMobDie(self, args):
        if not isinstance(args, dict):
            return
        mobId = self._CleanId(args.get("id"))
        attacker = self._CleanId(args.get("attacker"))
        if not mobId or not attacker or mobId == attacker:
            return
        players = self._PlayerList()
        if attacker not in players:
            return
        if not self._IsAnimal(mobId):
            return
        item = self._HeldItem(attacker)
        if not item or not self._IsSwordOrAxe(self._ItemName(item)):
            return
        lv = self._ModLevel(item)
        if lv <= 0:
            return

        mobType = self._TypeName(mobId)
        base = self._BaseXp(mobType)
        if base <= 0:
            return
        bonus = int(base * XP_PER_LEVEL * lv + 0.5)
        if bonus <= 0:
            bonus = 1

        pos = self._GetPos(mobId) or self._GetPos(attacker)
        if not pos:
            return
        spawnPos = (pos[0], pos[1] + 0.5, pos[2])
        ok = False
        try:
            expComp = compFactory.CreateExp(attacker)
            ok = bool(expComp.CreateExperienceOrb(bonus, spawnPos, True))
        except Exception as e:
            print("===Butchery=== 生成额外经验球异常: %s" % (e,))
        print("===Butchery=== %s 用屠宰场击杀 %s，基础经验=%d 等级=%d 额外经验球=%d ok=%s"
              % (attacker, mobType, base, lv, bonus, ok))