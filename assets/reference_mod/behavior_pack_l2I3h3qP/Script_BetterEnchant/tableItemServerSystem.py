# -*- coding: utf-8 -*-
"""高阶附魔台 —— 台面摆件 + 打火石附魔

交互：
- 手持物品右键方块   -> 从手上拿走 1 个，放到台面上（生成不可拾取的展示物品实体）
- 空手右键方块       -> 把台面上的物品还给玩家
- 手持打火石点击方块 -> 开始附魔，2 秒后结算（附魔期间不能取回物品，也不会真的点火）
- 破坏方块           -> 台面上的物品掉落，展示实体销毁

（附魔界面已移除，这里不弹任何界面）

数据存在 Level ExtraData 里，展示实体只在有玩家靠近（24 格内）时存在，
避免存档里残留“可被捡走的假物品”造成刷物品。
"""
import math
import random
import time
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
levelId = serverApi.GetLevelId()

TABLE_BLOCK = "mymod:high_enchanting_table"
SAVE_KEY = "better_enchant_het_table"
NEAR_DIST = 24
USE_COOLDOWN = 0.4
DISPLAY_OFFSET_Y = 1.12     # 展示物悬浮基准高度（台面 0.75 + 摊开的书 0.06，再留一点空隙）
DISPLAY_BOB_AMP = 0.06      # 上下漂浮幅度（格）
DISPLAY_BOB_SPEED = 2.2     # 漂浮速度（弧度/秒）
DISPLAY_ANIM_STEP = 0.05    # 漂浮动画刷新间隔（秒）

MOD_NAME = "Script_BetterEnchant"
PARTICLE_CLIENT_SYSTEM = "HetParticleClientSystem"

FLINT_STEEL = "minecraft:flint_and_steel"
ENCHANT_TIME = 2.0          # 附魔耗时（秒），期间不能取回
TREASURE_CHANCE = 0.05      # 宝藏附魔基础概率 5%
TREASURE_STEP = 0.005       # 每多 1 个有效书架（0~15），宝藏概率 +0.5%
TREASURE_CAP = 0.80         # 宝藏概率上限（15 个书架时 5% + 15×0.5% = 12.5%，远未到上限）
CURSE_CHANCE = 0.10         # 每次附魔有 10% 概率附带一条诅咒附魔
ROMAN = (u"", u"I", u"II", u"III", u"IV", u"V")

# 书架字形粒子：把「附近有玩家 + 有有效书架」的台子每秒下发给客户端
GLYPH_EVENT = "HETGlyphState"
# 屏幕提示：服务端发给客户端，由客户端 Game 组件直接显示在物品栏上方，
# 不依赖服务端 SetOneTipMessage（打火石点击那条路径服务端提示发不出去）
TIP_EVENT = "HETScreenTip"
GLYPH_RANGE = 16.0          # 玩家离台子多近才播粒子（略放远一点，避免站边缘一走开就断）
GLYPH_INTERVAL = 2.0        # 每隔多久重发一次状态（客户端靠它续命）
SHELF_TTL = 2.0             # 书架扫描缓存时间
MAX_SHELVES = 15

# 附魔池：(附魔ID, 最高等级)。普通池 / 宝藏池分开抽
BOW_COMMON = [("quickdraw:bow_power", 5), ("quickdraw:bow_punch", 2),
              ("quickdraw:bow_flame", 1), ("quickdraw:bow_unbreaking", 3)]
# 连发只能给弩，放在弩的宝藏池；万箭齐发只能给弓，只放在弓的宝藏池
CROSS_COMMON = list(BOW_COMMON)
CROSS_TREASURE = [("quickdraw:burst", 5), ("quickdraw:infinity", 1)]
WISDOM_ID = "wisdom:wisdom"          # 聪慧：斧 / 弓 / 剑，宝藏附魔
BOW_TREASURE = [("quickdraw:quick_draw", 3), ("quickdraw:arrow_rain", 5),
                ("quickdraw:infinity", 1), (WISDOM_ID, 3)]
ARMOR_COMMON = [("endure:advanced_protection", 3),
                ("endure:greater_thorns", 3), ("endure:indestructible", 1)]
PURIFY_ID = "purify:purify"          # 净化：宝藏附魔，四件护甲可叠负面减免/溢出转正面时长
ARMOR_TREASURE = [("mingdao:last_stand", 3), (PURIFY_ID, 3)]
NIGHT_VISION_ID = "endure:night_vision"
PAIN_MASK_ID = "painmask:pain_mask"  # 痛苦面具：普通附魔，只能头盔
# 头盔普通池多一条痛苦面具；胸甲/护腿/靴子仍用 ARMOR_COMMON
HELMET_COMMON = ARMOR_COMMON + [(PAIN_MASK_ID, 1)]
# 夜视只给头盔：胸甲/护腿/靴子的宝藏池仍只有名刀司命
HELMET_TREASURE = ARMOR_TREASURE + [(NIGHT_VISION_ID, 1)]
ADV_PROT_ID = "endure:advanced_protection"
CHAIN_ID = "chainmine:chain_mining"
LUCKY_ID = "luckymine:lucky_mine"
AUTO_SMELT_ID = "autosmelt:auto_smelt"
DISPOSABLE_ID = "disposable:disposable"   # 一次性用品？：三叉戟普通附魔，与激流互斥
THUNDER_ID = "thunder:thunder_strike"     # 落雷：三叉戟普通附魔
NATIVE_RIPTIDE = 30                       # 原版附魔 ID：激流
NATIVE_CHANNELING = 32                    # 原版附魔 ID：引雷
NATIVE_INFINITY = 22                      # 原版附魔 ID：无限
TRIDENT_COMMON = [(DISPOSABLE_ID, 1), (THUNDER_ID, 1)]
TRIDENT_TREASURE = [("beheading:beheading", 3)]
VENOM_ID = "venom:venom"             # 淬毒：只能给斧 / 剑
BUTCHERY_ID = "butchery:butchery"    # 屠宰场：普通附魔，剑 / 斧，只对动物增伤 / 多经验
HARVEST_ID = "harvest:xp_harvest"    # 经验大丰收：普通附魔，镐，挖矿经验 +20%×等级
LAVA_WALKER_ID = "lavawalker:lava_walker"  # 熔岩行者：只能给靴子
DOUBLE_JUMP_ID = "doublejump:double_jump"  # 二段跳：只能给靴子
WEAKNESS_ID = "weakness:weakness"    # 软弱无力：诅咒，剑/弓/斧/锄/弩，造成伤害减半
BRITTLE_ID = "endure:brittle"        # 易损：诅咒，所有带耐久的物品，耐久消耗大幅增加
AXE_COMMON = [(VENOM_ID, 1), (BUTCHERY_ID, 3), (CHAIN_ID, 3), (AUTO_SMELT_ID, 1)]  # 斧：淬毒 / 屠宰场 / 连锁 / 自动冶炼（诅咒走独立概率池）
AXE_TREASURE = [("beheading:beheading", 3), (WISDOM_ID, 3)]
PICK_COMMON = [(CHAIN_ID, 3), (LUCKY_ID, 1), (HARVEST_ID, 3), (AUTO_SMELT_ID, 1)]  # 镐：普通池有连锁 / 幸运 / 经验大丰收 / 自动冶炼（幸运与连锁、经验大丰收、精准采集互斥）
PICK_TREASURE = []
# 剑：原版剑附魔照常从原版池抽；模组额外提供普通「淬毒」「屠宰场」与宝藏「聪慧」
SWORD_COMMON = [(VENOM_ID, 1), (BUTCHERY_ID, 3)]
SWORD_TREASURE = [(WISDOM_ID, 3)]
# 锄：原版锄附魔照常从原版池抽；模组提供普通「富营养化」
ENRICH_ID = "enrich:enrichment"
HOE_COMMON = [(ENRICH_ID, 1)]
HOE_TREASURE = []
# 靴子：普通池在通用护甲池基础上多两条「熔岩行者」「二段跳」
BOOTS_COMMON = ARMOR_COMMON + [(LAVA_WALKER_ID, 1), (DOUBLE_JUMP_ID, 1)]

# 诅咒池：每次附魔有 CURSE_CHANCE 概率额外抽 1 条，不与普通/宝藏池混在一起
CURSE_ARMOR = [(BRITTLE_ID, 1)]
CURSE_WEAPON = [(WEAKNESS_ID, 1), (BRITTLE_ID, 1)]
CURSE_PICK = [(BRITTLE_ID, 1)]
CURSE_TRIDENT = [(BRITTLE_ID, 1)]
CURSE_BOOK = [(WEAKNESS_ID, 1), (BRITTLE_ID, 1)]


def _MergePools(*groups):
    out = []
    seen = set()
    for group in groups:
        for pair in group:
            if pair[0] in seen:
                continue
            seen.add(pair[0])
            out.append(pair)
    return out


# 普通书（minecraft:book）放进高阶附魔台：可以从全部自定义附魔里随机附魔，已有冲突检测
BOOK_COMMON = _MergePools(
    BOW_COMMON, CROSS_COMMON, ARMOR_COMMON, HELMET_COMMON, BOOTS_COMMON,
    AXE_COMMON, PICK_COMMON, SWORD_COMMON, HOE_COMMON, TRIDENT_COMMON,
    [(PURIFY_ID, 3), (NIGHT_VISION_ID, 1), (PAIN_MASK_ID, 1),
     (LAVA_WALKER_ID, 1), (DOUBLE_JUMP_ID, 1)],
)
BOOK_TREASURE = _MergePools(
    BOW_TREASURE, CROSS_TREASURE, ARMOR_TREASURE, HELMET_TREASURE,
    AXE_TREASURE, SWORD_TREASURE, TRIDENT_TREASURE,
)

BEHEADING_ID = "beheading:beheading"
NATIVE_LOOTING = 14                                      # 原版附魔 ID：抢夺
PRECISION_ENCHANT_ID = 16                                # 原版附魔 ID：精准采集
NATIVE_PROTECTION = 0                                    # 原版附魔 ID：保护

ARMOR_KEYS = ("_helmet", "_chestplate", "_leggings", "_boots")

# 原版物品的附魔池（数值 ID 来自 EnchantType 枚举：0 保护 … 26 经验修补 …）
VANILLA_NAMES = {
    0: u"保护", 1: u"火焰保护", 2: u"摔落保护", 3: u"爆炸保护", 4: u"弹射物保护",
    5: u"荆棘", 6: u"水下呼吸", 7: u"深海探索者", 8: u"水下速掘", 9: u"锋利",
    10: u"亡灵杀手", 11: u"节肢杀手", 12: u"击退", 13: u"火焰附加", 14: u"抢夺",
    15: u"效率", 16: u"精准采集", 17: u"耐久", 18: u"时运", 19: u"力量",
    20: u"冲击", 21: u"火矢", 22: u"无限", 23: u"海之眷顾", 24: u"饵钓",
    25: u"冰霜行者", 26: u"经验修补", 27: u"绑定诅咒", 28: u"消失诅咒",
    29: u"穿刺", 30: u"激流", 31: u"忠诚", 32: u"引雷", 33: u"多重射击",
    34: u"穿透", 35: u"快速装填", 36: u"灵魂疾行", 37: u"迅捷潜行", 38: u"风爆",
}
V_SWORD = [(9, 5), (10, 5), (11, 5), (12, 2), (13, 2), (14, 3), (17, 3), (26, 1)]
V_TOOL = [(15, 5), (16, 1), (18, 3), (17, 3), (26, 1)]
V_BOW = [(19, 5), (20, 2), (21, 1), (22, 1), (17, 3), (26, 1)]
V_CROSSBOW = [(33, 1), (34, 4), (35, 3), (17, 3), (26, 1)]
V_TRIDENT = [(29, 5), (30, 3), (31, 3), (32, 1), (17, 3), (26, 1)]
V_FISHING = [(23, 3), (24, 3), (17, 3), (26, 1)]
V_DURABLE = [(17, 3), (26, 1)]
V_ARMOR_HEAD = [(0, 4), (1, 4), (3, 4), (4, 4), (5, 3), (6, 3), (8, 1), (17, 3), (26, 1)]
V_ARMOR_CHEST = [(0, 4), (1, 4), (3, 4), (4, 4), (5, 3), (17, 3), (26, 1)]
V_ARMOR_LEGS = [(0, 4), (1, 4), (3, 4), (4, 4), (5, 3), (17, 3), (26, 1)]
V_ARMOR_FEET = [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4), (5, 3), (7, 3), (17, 3), (26, 1)]
V_ARMOR_FEET_TREASURE = [(25, 1)]     # 冰霜行者
V_BOOK_COMMON = [(0, 4), (9, 5), (10, 5), (11, 5), (12, 2), (13, 2), (15, 5),
                 (16, 1), (17, 3), (18, 3), (19, 5), (20, 2), (21, 1),
                 (29, 5), (33, 1), (34, 4), (35, 3)]
V_BOOK_TREASURE = [(14, 3), (22, 1), (23, 3), (25, 1), (30, 3), (31, 3), (32, 1)]
V_DURABLE_NAMES = ("elytra", "shield", "shears", "flint_and_steel",
                   "carrot_on_a_stick", "warped_fungus_on_a_stick", "brush")


def vanilla_pool(name):
    """原版物品按类别给出的原版附魔池（数值 ID）；返回 [] 表示不吃原版附魔"""
    n = name or ""
    if not n.startswith("minecraft:"):
        return []
    short = n.split(":", 1)[1]
    if short == "bow":
        return V_BOW
    if short == "crossbow":
        return V_CROSSBOW
    if short == "trident":
        return V_TRIDENT
    if short == "fishing_rod":
        return V_FISHING
    if short.endswith("_sword"):
        return V_SWORD
    if short.endswith("_pickaxe") or short.endswith("_axe") \
            or short.endswith("_shovel") or short.endswith("_hoe"):
        return V_TOOL
    if short in V_DURABLE_NAMES:
        return V_DURABLE
    return []


def vanilla_native_pools(name):
    """原版物品能吃的原版附魔：(普通池, 宝藏池)。盔甲和书单独处理"""
    n = name or ""
    if not n.startswith("minecraft:"):
        return [], []
    short = n.split(":", 1)[1]
    if short == "book":
        return list(V_BOOK_COMMON), list(V_BOOK_TREASURE)
    pool = vanilla_pool(n)
    if pool:
        return list(pool), []
    if short == "turtle_helmet" or short.endswith("_helmet"):
        return list(V_ARMOR_HEAD), []
    if short.endswith("_chestplate"):
        return list(V_ARMOR_CHEST), []
    if short.endswith("_leggings"):
        return list(V_ARMOR_LEGS), []
    if short.endswith("_boots"):
        return list(V_ARMOR_FEET), list(V_ARMOR_FEET_TREASURE)
    return [], []


def roll_enchant_level(max_level, enchant_level):
    """按附魔等级（1~30，书架越多越高）抽这一条附魔的等级，比原版稍微慷慨一点"""
    if max_level <= 1:
        return 1
    ratio = min(1.0, enchant_level / 30.0 * 1.15 + 0.10)
    roll = random.uniform(0.40, 1.0)
    lv = int(round(1 + (max_level - 1) * ratio * roll + 0.30))
    return max(1, min(max_level, lv))


def total_exp_for_level(level):
    """原版 Minecraft 升到指定等级所需的累计经验点（0 级为 0）。"""
    lv = max(0, int(level))
    if lv <= 16:
        return lv * lv + 6 * lv
    if lv <= 31:
        return int(2.5 * lv * lv - 40.5 * lv + 360.0)
    return int(4.5 * lv * lv - 162.5 * lv + 2220.0)


def enchant_exp_cost(enchant_level):
    """附魔台附魔一次消耗的经验点：相当于从当前台子等级降到低 5 级的经验差。
    满级台（30 级）消耗 1395 - 910 = 485 点，正好让 30 级玩家降到 25 级。"""
    lv = max(1, min(30, int(enchant_level)))
    low = max(0, lv - 5)
    return max(1, total_exp_for_level(lv) - total_exp_for_level(low))

# 打火石点火落点（按 Bedrock 的 face 枚举：0下 1上 2北 3南 4西 5东）
FACE_OFFSET = {0: (0, -1, 0), 1: (0, 1, 0), 2: (0, 0, -1),
               3: (0, 0, 1), 4: (-1, 0, 0), 5: (1, 0, 0)}


def _ids(attr):
    if common is None:
        return set()
    try:
        return set(getattr(common, attr, ()) or ())
    except Exception:
        return set()


BOW_IDS = _ids("BOW_ITEM_IDS")
CROSSBOW_IDS = _ids("CROSSBOW_ITEM_IDS") | _ids("CROSSBOW_CHARGED_IDS")
if not BOW_IDS or not CROSSBOW_IDS:
    # 万一同包导入失败，用硬编码兜底，别让附魔池变成空的
    print("===HET=== enchantCommon 没读到武器列表，用硬编码兜底")
    BOW_IDS = set(["triple_bow:bow", "metal_bow:iron_bow", "metal_bow:gold_bow",
                   "metal_bow:diamond_bow", "metal_bow:obsidian_bow"])
    CROSSBOW_IDS = set(["metal_crossbow:iron_crossbow", "metal_crossbow:gold_crossbow",
                        "metal_crossbow:diamond_crossbow",
                        "metal_crossbow:netherite_crossbow",
                        "metal_crossbow:iron_crossbow_charged",
                        "metal_crossbow:gold_crossbow_charged",
                        "metal_crossbow:diamond_crossbow_charged",
                        "metal_crossbow:netherite_crossbow_charged"])

ENCHANT_NAMES = {}
if common is not None:
    try:
        for _ench in (getattr(common, "ENCHANTS", []) or []):
            ENCHANT_NAMES[_ench.get("id")] = _ench.get("name")
    except Exception:
        ENCHANT_NAMES = {}


def is_helmet(name):
    """只有头盔能吃夜视：原版头盔（含海龟壳）和自定义 *_helmet"""
    if not name:
        return False
    low = name.lower()
    return low.endswith("_helmet") or low.endswith(":helmet")


def is_boots(name):
    """只有靴子能吃熔岩行者：原版靴子和自定义 *_boots"""
    if not name:
        return False
    low = name.lower()
    return low.endswith("_boots") or low.endswith(":boots")


def enchant_category(name):
    """这件物品能吃哪一池附魔：bow / crossbow / armor / book / 空"""
    if not name:
        return ""
    if name == "minecraft:book":
        return "book"
    if name in BOW_IDS:
        return "bow"
    if name == "minecraft:bow":
        return "vanilla_bow"
    if name in CROSSBOW_IDS:
        return "crossbow"
    if name == "minecraft:crossbow":
        return "vanilla_crossbow"
    if name == "minecraft:trident":
        return "trident"
    low = name.lower()
    for key in ARMOR_KEYS:
        if key in low:
            return "armor"
    if name.startswith("minecraft:") and name.endswith("_axe"):
        return "axe"
    if name.startswith("minecraft:") and name.endswith("_pickaxe"):
        return "pickaxe"
    if name.startswith("minecraft:") and name.endswith("_sword"):
        return "sword"
    if name.startswith("minecraft:") and name.endswith("_hoe"):
        return "hoe"
    return ""


def existing_level(item, enchId):
    for pair in (item.get("modEnchantData") or []):
        try:
            if pair and pair[0] == enchId:
                return int(pair[1])
        except Exception:
            continue
    return 0


def add_enchant(item, enchId, level):
    """往 modEnchantData 里写（已有则取高，不降级）。返回是否新加了这一条"""
    data = item.get("modEnchantData")
    if not isinstance(data, list):
        data = []
        item["modEnchantData"] = data
    for index, pair in enumerate(data):
        try:
            if pair and pair[0] == enchId:
                if int(pair[1]) < level:
                    data[index] = [enchId, level]
                return False
        except Exception:
            continue
    data.append([enchId, level])
    return True


def existing_native_level(item, enchId):
    for pair in (item.get("enchantData") or []):
        try:
            if pair and int(pair[0]) == int(enchId):
                return int(pair[1])
        except Exception:
            continue
    return 0


def add_native_enchant(item, enchId, level):
    """给原版附魔 enchantData 写一条（已有则取高，不降级）"""
    data = item.get("enchantData")
    if not isinstance(data, list):
        data = []
        item["enchantData"] = data
    for index, pair in enumerate(data):
        try:
            if pair and int(pair[0]) == int(enchId):
                if int(pair[1]) < level:
                    data[index] = [int(enchId), int(level)]
                return False
        except Exception:
            continue
    data.append([int(enchId), int(level)])
    return True


def pos_key(dim, pos):
    return "%d|%d|%d|%d" % (dim, int(pos[0]), int(pos[1]), int(pos[2]))


def item_name(item):
    """引擎返回的物品字典主键是 itemName，只有部分输入接口用 newItemName，这里统一取"""
    if not item:
        return ""
    name = item.get("newItemName") or item.get("itemName") or ""
    if name == "minecraft:air":
        return ""
    return name


def has_enchant(item):
    """物品已经带附魔（原版 enchantData 或 自定义 modEnchantData 任意一个非空）"""
    if not item:
        return False
    for key in ("modEnchantData", "enchantData"):
        try:
            if len(item.get(key) or []) > 0:
                return True
        except Exception:
            continue
    return False


# 所有能附魔的物品都能放：原版附魔台能附的都收（剑/工具/盔甲/弓/弩/三叉戟/钓竿/书/盾/鞘翅/打火石等）
# 外加本模组的自定义弓弩与自定义盔甲
VANILLA_ENCHANTABLE_SHORT = ("book", "bow", "crossbow", "trident", "fishing_rod",
                             "shield", "elytra", "flint_and_steel", "shears",
                             "carrot_on_a_stick", "warped_fungus_on_a_stick",
                             "brush", "turtle_helmet")
VANILLA_ENCHANTABLE_SUFFIX = ("_sword", "_axe", "_pickaxe", "_shovel", "_hoe",
                              "_helmet", "_chestplate", "_leggings", "_boots")


def is_enchantable(name):
    if not name:
        return False
    if name in BOW_IDS or name in CROSSBOW_IDS:
        return True
    if name.startswith("minecraft:"):
        short = name.split(":", 1)[1]
        if short in VANILLA_ENCHANTABLE_SHORT:
            return True
        for suf in VANILLA_ENCHANTABLE_SUFFIX:
            if short.endswith(suf):
                return True
        return False
    low = name.lower()
    for key in ARMOR_KEYS:
        if key in low:
            return True
    return False


ITEM_KEYS_KEEP = ("customTips", "extraId", "userData", "durability", "itemLock")


def _tuple_pairs(value, firstInt=False):
    """enchantData / modEnchantData 引擎要求 list(tuple(...))；存档回来是 list(list)，统一转回 tuple，
    否则引擎会静默丢掉这些附魔"""
    out = []
    for pair in (value or []):
        try:
            if not pair or len(pair) < 2:
                continue
            first = int(pair[0]) if firstInt else pair[0]
            out.append((first, int(pair[1])))
        except Exception:
            continue
    return out


def to_api_item(item, count=None):
    """转成引擎输入接口认的物品字典（newItemName / newAuxValue 这套）"""
    if not item:
        return {}
    try:
        aux = int(item.get("newAuxValue", item.get("auxValue", 0)) or 0)
    except (TypeError, ValueError):
        aux = 0
    if count is None:
        try:
            count = int(item.get("count", 1) or 1)
        except (TypeError, ValueError):
            count = 1
    out = {"newItemName": item_name(item), "newAuxValue": aux, "count": count}
    for key in ITEM_KEYS_KEEP:
        value = item.get(key)
        if value is not None and value != [] and value != {}:
            out[key] = value
    # 附魔数据必须是 tuple 列表，否则引擎给物品/生成实体时会把它丢掉
    ed = _tuple_pairs(item.get("enchantData"), True)
    if ed:
        out["enchantData"] = ed
    med = _tuple_pairs(item.get("modEnchantData"), False)
    if med:
        out["modEnchantData"] = med
    return out


def safe_json(value):
    """写 ExtraData 前把物品字典洗成可序列化的基本类型，避免存档时静默失败"""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if isinstance(k, str):
                out[k] = safe_json(v)
        return out
    if isinstance(value, (list, tuple)):
        return [safe_json(v) for v in value]
    if isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value
    try:
        return int(value)
    except Exception:
        return None


class TableItemServerSystem(ServerSystem):

    def __init__(self, namespace, systemName):
        super(TableItemServerSystem, self).__init__(namespace, systemName)
        self.mTables = {}       # key -> {"item":dict, "dim":int, "pos":tuple, "eid":entityId}
        self.mDisplay = {}      # str(entityId) -> key
        self.mLastUse = {}
        self.mBusy = {}         # key -> {"pid":playerId, "end":时间戳}
        self.mGlyphSig = {}     # playerId -> 上次下发的状态签名（书架数/是否附魔中/是否有物品）
        self.mStateDirty = False  # 台子状态变了（放上/取下/附魔开始结束），立刻推给客户端
        self.mFlintLock = {}    # playerId -> 上次打火石点击时间（两个事件去重）
        self.mShelfCache = {}   # key -> {"time":时间戳, "list":[[x,y,z],...]}
        self.mKnown = {}        # key -> (dim, pos)：玩家碰过的台子（台面空也要有粒子）
        self.mShelfLog = {}     # key -> 上次打印的书架数量
        self.mScanAt = {}       # playerId -> 上次扫描附近台子的时间
        self.mGlyphSent = {}    # playerId -> 上次下发粒子状态的时间
        self.mGlyphOn = {}      # playerId -> 是否正在播粒子
        self.mSeen = {}         # playerId -> 1：碰过台子的玩家（GetPlayerList 失效时兜底）
        self.mGame = compFactory.CreateGame(levelId)
        self.mItemLevel = compFactory.CreateItem(levelId)
        self._Load()
        ns = serverApi.GetEngineNamespace()
        sn = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sn, "ServerBlockUseEvent", self, self.OnBlockUse)
        # 打火石点方块走的是“物品对块使用”事件，这条才是主路径（ret=True 能掐掉点火）
        self.ListenForEvent(ns, sn, "ServerItemUseOnEvent", self, self.OnItemUseOn)
        # 万一上面那条被引擎吞了，这条“使用之后”一定会来，做兜底触发
        self.ListenForEvent(ns, sn, "ItemUseOnAfterServerEvent", self, self.OnItemUseOnAfter)
        # 有些版本还会走“交互”事件，一起听，靠冷却去重
        self.ListenForEvent(ns, sn, "ServerPlayerInteractBlockEvent", self, self.OnInteract)
        self.ListenForEvent(ns, sn, "ServerPlayerTryDestroyBlockEvent", self, self.OnTryDestroyBlock)
        self.ListenForEvent(ns, sn, "ServerPlayerTryTouchEvent", self, self.OnTryTouch)
        # 客户端拦下打火石点火后直接发这条过来（主路径，不依赖引擎的使用事件）
        self.ListenForEvent(MOD_NAME, PARTICLE_CLIENT_SYSTEM, "HETFlintUse",
                            self, self.OnFlintUse)
        # 注意：不用 AddRepeatedTimer —— 实测它的回调在这个环境里从没进来过，
        # 主循环改由引擎每帧自动调用的 Update() 驱动（见 Update / OnTick）
        self.mPumpAt = 0.0
        self.mHeartbeatAt = 0.0
        # 自定义方块也登记进“使用事件白名单”，否则部分版本 ServerBlockUseEvent 不触发
        try:
            compFactory.CreateBlockUseEventWhiteList(levelId).AddBlockItemListenForUseEvent(TABLE_BLOCK)
        except Exception:
            pass

    def _EnsureState(self):
        """MCStudio 热重载时不会重跑 __init__，旧实例上会缺新加的字典，这里补齐"""
        for name in ("mTables", "mDisplay", "mLastUse", "mBusy", "mFlintLock",
                     "mShelfCache", "mKnown", "mShelfLog", "mScanAt",
                     "mGlyphSent", "mGlyphOn", "mSeen", "mGlyphSig"):
            if not isinstance(getattr(self, name, None), dict):
                setattr(self, name, {})
        if getattr(self, "mGame", None) is None:
            self.mGame = compFactory.CreateGame(levelId)
        if getattr(self, "mItemLevel", None) is None:
            self.mItemLevel = compFactory.CreateItem(levelId)

    def Update(self):
        """引擎每帧自动调用的 Update（ModSDK 的 System 基类方法）。

        主循环：
        - 每 0.05 秒：台面展示物上下漂浮（武器/物品悬在书上空）
        - 状态有变化（放上/取下/开始附魔/附魔结束）：立刻同步给客户端（书本开合 + 粒子强弱）
        - 每 0.25 秒：结算到点的附魔
        - 每 1 秒：心跳（摆件同步 / 扫台子 / 下发书架粒子状态）
        """
        now = time.time()
        try:
            if now - getattr(self, "mAnimAt", 0) >= DISPLAY_ANIM_STEP:
                self.mAnimAt = now
                self._AnimateDisplays(now)
            if getattr(self, "mStateDirty", False):
                self.mStateDirty = False
                try:
                    self._PushNow()
                except Exception:
                    pass
            if now - getattr(self, "mPumpAt", 0) < 0.25:
                return
            self.mPumpAt = now
            self._EnsureState()
            if now - getattr(self, "mHeartbeatAt", 0) >= 1.0:
                self.mHeartbeatAt = now
                self.OnTick()
            else:
                self._FinishDueNow()
        except Exception as e:
            # 每帧都可能进来，报错做个 5 秒节流免得刷屏
            if now - getattr(self, "mUpdateErrAt", 0) > 5.0:
                self.mUpdateErrAt = now
                print("===HET=== Update 异常 %s" % (e,))

    def _AnimateDisplays(self, now):
        """让台面上的展示物上下漂浮（服务器端改实体坐标，靠近的玩家都能看到）"""
        tables = getattr(self, "mTables", None)
        if not isinstance(tables, dict) or not tables:
            return
        for key, entry in list(tables.items()):
            eid = entry.get("eid")
            if not eid:
                continue
            pos = entry.get("pos")
            if not pos:
                continue
            phase = entry.get("phase")
            if phase is None:
                phase = (hash(key) % 628) / 100.0
                entry["phase"] = phase
            y = pos[1] + DISPLAY_OFFSET_Y + DISPLAY_BOB_AMP * math.sin(now * DISPLAY_BOB_SPEED + phase)
            try:
                compFactory.CreatePos(eid).SetPos((pos[0] + 0.5, y, pos[2] + 0.5))
            except Exception:
                pass

    # ------------------------------------------------------------------ 存档
    def _Load(self):
        try:
            comp = compFactory.CreateExtraData(levelId)
            raw = comp.GetExtraData(SAVE_KEY)
        except Exception:
            raw = None
        if not isinstance(raw, dict):
            return
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            item = value.get("item")
            pos = value.get("pos")
            dim = value.get("dim")
            if not item or not pos or dim is None:
                continue
            if not item_name(item):
                continue
            self.mTables[key] = {
                "item": item,
                "dim": int(dim),
                "pos": (int(pos[0]), int(pos[1]), int(pos[2])),
                "eid": None,
            }
            self._Remember(key, int(dim), pos)

    def _Save(self):
        data = {}
        for key, entry in self.mTables.items():
            data[key] = {
                "item": entry["item"],
                "dim": entry["dim"],
                "pos": [entry["pos"][0], entry["pos"][1], entry["pos"][2]],
            }
        try:
            compFactory.CreateExtraData(levelId).SetExtraData(SAVE_KEY, safe_json(data))
        except Exception:
            pass

    # ------------------------------------------------------------------ 工具
    def _Tip(self, playerId, text):
        """给玩家屏幕提示：先发给客户端直接显示在物品栏上方，再补聊天框一行。

        打火石点击走的是客户端上报事件，服务端的 SetOneTipMessage 在这条路径上
        不会出现在界面；改成服务端下发 TIP_EVENT、客户端调用自己的 SetTipMessage，
        放回/取走和打火石两条路径就都走同一套界面提示了。
        """
        if not playerId:
            return
        clientSent = False
        try:
            self.NotifyToClient(playerId, TIP_EVENT, {"text": text})
            clientSent = True
        except Exception as e:
            print("===HET=== 客户端屏幕提示发送失败: %s" % (e,))
        # 聊天框再发一行，避免只盯聊天框时漏看
        chatSent = False
        try:
            compFactory.CreateMsg(levelId).NotifyOneMessage(playerId, text, u"§f")
            chatSent = True
        except Exception:
            try:
                compFactory.CreateMsg(playerId).NotifyOneMessage(playerId, text, u"§f")
                chatSent = True
            except Exception as e:
                print("===HET=== 聊天提示发送失败: %s" % (e,))
        # 客户端事件没发出去时才退回服务端 tip 兜底
        if not clientSent:
            try:
                compFactory.CreateGame(playerId).SetOneTipMessage(playerId, text)
            except Exception as e:
                print("===HET=== 服务端屏幕 tip 兜底也失败: %s" % (e,))
                if not chatSent:
                    print((u"===HET=== 提示未送达 %s" % text).encode("utf-8"))

    def _GetHandItem(self, playerId):
        comp = None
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

    def _SetHandItem(self, playerId, itemDict):
        try:
            comp = compFactory.CreateItem(playerId)
        except Exception:
            return
        carried = serverApi.GetMinecraftEnum().ItemPosType.CARRIED
        api = to_api_item(itemDict) if itemDict else None
        payloads = [api]
        if api is None:
            # 清空手持：先试 None，不行再用 air
            payloads.append({"newItemName": "minecraft:air", "newAuxValue": 0, "count": 0})
        for payload in payloads:
            try:
                if comp.SetEntityItem(carried, payload, 0):
                    return
            except Exception:
                continue
        try:
            print("===HET=== 改手持失败 player=%s" % (playerId,))
        except Exception:
            pass

    def _IsAlive(self, entityId):
        if not entityId:
            return False
        try:
            return compFactory.CreatePos(entityId).GetPos() is not None
        except Exception:
            return False

    # ------------------------------------------------------------------ 展示实体
    def _SpawnDisplay(self, key):
        entry = self.mTables.get(key)
        if not entry:
            return
        pos = entry["pos"]
        src = entry["item"]
        item = to_api_item(src, 1)   # 里面已把 enchantData / modEnchantData 转成 tuple 列表
        if not item.get("newItemName"):
            return
        spawnPos = (pos[0] + 0.5, pos[1] + DISPLAY_OFFSET_Y, pos[2] + 0.5)
        eid = None
        try:
            eid = self.CreateEngineItemEntity(item, entry["dim"], spawnPos)
        except Exception:
            eid = None
        if not eid:
            try:
                eid = serverApi.CreateEngineItemEntity(item, entry["dim"], spawnPos)
            except Exception:
                eid = None
        if not eid:
            return
        entry["eid"] = eid
        if entry.get("phase") is None:
            entry["phase"] = (hash(key) % 628) / 100.0
        self.mDisplay[str(eid)] = key
        try:
            compFactory.CreateActorMotion(eid).SetMotion((0.0, 0.0, 0.0))
        except Exception:
            pass

    def _RemoveDisplay(self, key):
        entry = self.mTables.get(key)
        if not entry:
            return
        eid = entry.get("eid")
        entry["eid"] = None
        if not eid:
            return
        self.mDisplay.pop(str(eid), None)
        try:
            self.DestroyEntity(eid)
        except Exception:
            pass

    # ------------------------------------------------------------------ 放置 / 取回
    def _Place(self, playerId, key, pos, dim, handItem, quiet=False):
        # 只有能附魔的物品（跟原版附魔台一样）才能放上台面
        name = item_name(handItem)
        if not is_enchantable(name):
            print("===HET=== 不能附魔的物品不能上台 %s" % (name,))
            if not quiet:
                self._Tip(playerId, u"§e这件物品不能附魔，附魔台只收能附魔的物品")
            return
        # 已经附魔过的物品不允许再放上台面
        if has_enchant(handItem):
            print("===HET=== 已附魔的物品不能上台 %s" % item_name(handItem))
            if not quiet:
                self._Tip(playerId, u"§e这件物品已经附魔过了，不能再放上附魔台")
            return
        item = dict(handItem)
        try:
            count = int(item.get("count", 1) or 1)
        except (TypeError, ValueError):
            count = 1
        item["count"] = 1
        left = dict(handItem)
        left["count"] = count - 1
        self._SetHandItem(playerId, left if left["count"] > 0 else {})
        self.mTables[key] = {"item": item, "dim": dim, "pos": pos, "eid": None}
        self._SpawnDisplay(key)
        self._Save()
        self.mStateDirty = True
        if not quiet:
            self._Tip(playerId, "§a物品已放上台面")
        print("===HET=== 物品进槽 %s x%d" % (item_name(item), count))

    def PutFromHand(self, playerId, key):
        """界面里点空物品槽时调用：把手上 1 个物品放进槽里（等价原版的拖进槽）"""
        if self.mTables.get(key):
            return False
        parts = str(key).split("|")
        if len(parts) != 4:
            return False
        try:
            dim = int(parts[0])
            pos = (int(parts[1]), int(parts[2]), int(parts[3]))
        except (TypeError, ValueError):
            return False
        handItem = self._GetHandItem(playerId)
        if not item_name(handItem):
            return False
        try:
            count = int(handItem.get("count", 0) or 0)
        except (TypeError, ValueError):
            count = 0
        if count <= 0:
            return False
        self._Place(playerId, key, pos, dim, handItem, quiet=True)
        return True

    def _Take(self, playerId, key, entry):
        self._FinishIfDue(key)
        left = self._BusyLeft(key)
        if left > 0:
            self._Tip(playerId, u"§d附魔还没结束，还要 %d 秒才能取回"
                      % max(1, int(left + 0.5)))
            return
        item = to_api_item(entry["item"])
        ok = self._GiveItemToPlayer(playerId, item)
        if not ok:
            try:
                self.mItemLevel.SpawnItemToLevel(item, entry["dim"], entry["pos"])
            except Exception:
                pass
        self._RemoveDisplay(key)
        self.mTables.pop(key, None)
        self._Save()
        self.mStateDirty = True
        self._Tip(playerId, "§e已取回台面上的物品")

    def _GiveItemToPlayer(self, playerId, item):
        """把物品（连同附魔）放进玩家背包。

        附魔不直接塞在物品字典里交给引擎（实测引擎会把它丢掉），
        而是先给白板物品，再用 AddEnchantToInvItem / AddModEnchantToInvItem 写到具体槽位上。
        """
        ed = list(item.get("enchantData") or [])
        med = list(item.get("modEnchantData") or [])
        print("===HET=== 取回物品 %s 原版附魔=%s 自定义附魔=%s"
              % (item_name(item), ed, med))
        plain = dict(item)
        plain.pop("enchantData", None)
        plain.pop("modEnchantData", None)
        try:
            comp = compFactory.CreateItem(playerId)
        except Exception:
            comp = None
            return False
        enum = serverApi.GetMinecraftEnum()
        slot = -1
        try:
            for i in range(36):
                it = comp.GetPlayerItem(enum.ItemPosType.INVENTORY, i, True)
                if it is None or not item_name(it):
                    slot = i
                    break
        except Exception:
            slot = -1
        ok = False
        try:
            if slot >= 0:
                ok = comp.SpawnItemToPlayerInv(plain, playerId, slot)
            else:
                ok = comp.SpawnItemToPlayerInv(plain, playerId)
        except Exception:
            ok = False
        if not ok or slot < 0:
            # 槽位探测/指定失败：退回整包给引擎（至少物品能回去）
            try:
                ok2 = comp.SpawnItemToPlayerInv(item, playerId)
                if ok2:
                    print("===HET=== 取回走整包生成（附魔靠物品字典）")
                    return True
            except Exception:
                pass
            return ok
        for eid, lvl in ed:
            try:
                comp.AddEnchantToInvItem(slot, int(eid), int(lvl))
            except Exception as e:
                print("===HET=== 写原版附魔失败 %s %s" % (eid, e))
        for mid, lvl in med:
            try:
                comp.AddModEnchantToInvItem(slot, mid, int(lvl))
            except Exception as e:
                print("===HET=== 写自定义附魔失败 %s %s" % (mid, e))
        try:
            got = comp.GetInvItemEnchantData(slot)
            gotm = comp.GetInvItemModEnchantData(slot)
            print("===HET=== 附魔已写入槽位 %d：原版=%s 自定义=%s" % (slot, got, gotm))
        except Exception:
            pass
        return True

    # ------------------------------------------------------------------ 对外接口
    def GetEntry(self, key):
        return self.mTables.get(key)

    def SetItem(self, key, itemDict):
        """附魔改完物品后回写：更新存档并重刷台面上的展示实体"""
        entry = self.mTables.get(key)
        if not entry:
            return
        entry["item"] = itemDict
        self._RemoveDisplay(key)
        self._SpawnDisplay(key)
        self._Save()

    def TakeItem(self, playerId, key):
        entry = self.mTables.get(key)
        if not entry:
            return
        self._Take(playerId, key, entry)

    # ------------------------------------------------------------------ 打火石附魔
    def _NearestTable(self, playerId):
        """兜底：客户端没带上坐标时，在玩家附近找一个高阶附魔台"""
        try:
            p = compFactory.CreatePos(playerId).GetPos()
            dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
        except Exception:
            return None, None
        if not p:
            return None, None
        try:
            blockComp = compFactory.CreateBlockInfo(levelId)
        except Exception:
            return None, None
        base = (int(p[0]), int(p[1]), int(p[2]))
        best = None
        bestDist = 999
        for dx in range(-4, 5):
            for dy in range(-3, 4):
                for dz in range(-4, 5):
                    spot = (base[0] + dx, base[1] + dy, base[2] + dz)
                    try:
                        info = blockComp.GetBlockNew(spot, dim)
                    except Exception:
                        continue
                    if isinstance(info, dict) and (info.get("name") or "") == TABLE_BLOCK:
                        dist = dx * dx + dy * dy + dz * dz
                        if dist < bestDist:
                            bestDist = dist
                            best = spot
        return best, dim

    def OnFlintUse(self, args):
        """客户端拦下打火石点火后直接发来的“开始附魔”请求（主路径）"""
        self._EnsureState()
        playerId = args.get("playerId")
        if not playerId:
            return
        self.mSeen[playerId] = 1
        pos = None
        try:
            if args.get("x") is not None and args.get("y") is not None and args.get("z") is not None:
                pos = (int(args.get("x")), int(args.get("y")), int(args.get("z")))
        except (TypeError, ValueError):
            pos = None
        dim = args.get("dimensionId")
        if pos is None:
            pos, dim = self._NearestTable(playerId)
            if pos is None:
                print("===HET=== 打火石请求里没坐标，附近也没找到台子")
                return
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                return
        now = time.time()
        if now - self.mFlintLock.get(playerId, 0) < 0.3:
            return
        self.mFlintLock[playerId] = now
        key = pos_key(dim, pos)
        print("===HET=== 收到打火石附魔请求 %s @ %s" % (pos, dim))
        self._Remember(key, dim, pos)
        self._NoFire(dim, pos, args.get("face"), force=True)
        self._StartEnchant(playerId, key, pos, dim, self.mTables.get(key))

    def _BusyLeft(self, key):
        info = getattr(self, "mBusy", {}).get(key)
        if not info:
            return 0.0
        return max(0.0, info.get("end", 0) - time.time())

    def _FinishIfDue(self, key):
        """到点了就当场结算（不依赖计时器回调）"""
        info = getattr(self, "mBusy", {}).get(key)
        if info and time.time() >= info.get("end", 0):
            self._FinishEnchant(info.get("pid"), key)

    def _GetLevel(self, playerId):
        """读取玩家当前经验等级；接口都拿不到时返回 None（调用方跳过经验校验，别把人卡死）"""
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

    def _GetTotalExp(self, playerId):
        """读取玩家累计总经验点；接口拿不到时返回 None。"""
        try:
            comp = compFactory.CreateExp(playerId)
            fn = getattr(comp, "GetPlayerTotalExp", None)
            if callable(fn):
                value = fn()
                if value is not None and int(value) >= 0:
                    return int(value)
        except Exception:
            pass
        return None

    def _SetTotalExp(self, playerId, exp):
        try:
            comp = compFactory.CreateExp(playerId)
            fn = getattr(comp, "SetPlayerTotalExp", None)
            if callable(fn):
                return bool(fn(int(max(0, exp))))
        except Exception as e:
            print("===HET=== 修改玩家总经验失败 %s" % (e,))
        return False

    def _RefundExp(self, playerId, amount):
        """把扣除的经验点原样退回（加在当前总经验上，不会吞掉期间获得的经验）。"""
        amount = int(amount or 0)
        if amount <= 0 or not playerId:
            return False
        cur = self._GetTotalExp(playerId)
        if cur is not None:
            return self._SetTotalExp(playerId, cur + amount)
        try:
            comp = compFactory.CreateExp(playerId)
            fn = getattr(comp, "AddPlayerExperience", None)
            if callable(fn):
                return bool(fn(amount))
        except Exception as e:
            print("===HET=== 退还经验失败 %s" % (e,))
        return False

    def _StartEnchant(self, playerId, key, pos, dim, entry):
        left = self._BusyLeft(key)
        if left > 0:
            self._Tip(playerId, u"§d正在附魔，还要 %d 秒" % max(1, int(left + 0.5)))
            return
        if not entry:
            self._Tip(playerId, u"§7先把要附魔的物品放到台面上，再用打火石点")
            return
        # 书架越多：附魔等级越高、消耗的经验点越多、宝藏概率越高
        now = time.time()
        try:
            shelves = len(self._Shelves(key, entry, now))
        except Exception:
            shelves = 0
        shelves = max(0, min(MAX_SHELVES, shelves))
        enchant_lv = min(30, 1 + 2 * shelves)      # 附魔等级：0 书架=1，15 书架=30
        cost = enchant_exp_cost(enchant_lv)          # 消耗经验点：满级台 485 点（30 级→25 级）
        cur_exp = self._GetTotalExp(playerId)
        cur_lv = self._GetLevel(playerId)
        charged = False
        if cur_exp is None:
            print("===HET=== 读取玩家总经验失败，这次跳过经验校验 ===")
        elif cur_exp < cost:
            lv_text = (u"%d 级" % cur_lv) if cur_lv is not None else u"未知等级"
            self._Tip(playerId, u"§c经验不够！当前附魔台 %d 级附魔需要 §6%d 点经验§c，你当前只有 §6%d 点经验（%s）§c，不能附魔！（满级台约消耗 485 点，相当于从 30 级降到 25 级）"
                      % (enchant_lv, cost, cur_exp, lv_text))
            print((u"===HET=== 经验不够 台等级=%d 需要经验点=%d 当前经验点=%d 当前等级=%s 书架=%d"
                   % (enchant_lv, cost, cur_exp, lv_text, shelves)).encode("utf-8"))
            return
        else:
            if not self._SetTotalExp(playerId, cur_exp - cost):
                self._Tip(playerId, u"§c扣除经验失败，附魔取消")
                return
            charged = True
        self.mBusy[key] = {"pid": playerId, "end": time.time() + ENCHANT_TIME,
                           "shelves": shelves, "cost": cost, "charged": charged}
        self.mStateDirty = True
        treasure = min(TREASURE_CAP, TREASURE_CHANCE + TREASURE_STEP * shelves)
        self._Tip(playerId, u"§d附魔开始：当前附魔台 %d 级附魔（书架 %d 个），需要并扣除 %d 点经验，%d 秒后完成"
                  % (enchant_lv, shelves, cost, int(ENCHANT_TIME)))
        print("===HET=== 开始附魔 %s 书架=%d 附魔等级=%d 扣经验点=%d 宝藏概率=%.1f%% 剩余 %.1f 秒"
              % (key, shelves, enchant_lv, cost, treasure * 100.0, ENCHANT_TIME))
        # 不用一次性 AddTimer（这个版本带参数的回调不一定会来），交给 0.25 秒的循环检查结算

    def _FinishDueNow(self):
        now = time.time()
        busy = getattr(self, "mBusy", None)
        if not isinstance(busy, dict) or not busy:
            return
        for key in list(busy.keys()):
            info = busy.get(key)
            if not info:
                continue
            if key not in self.mTables:
                busy.pop(key, None)      # 台子没了，别留个永远结算不了的锁
                continue
            if now >= info.get("end", 0):
                self._FinishEnchant(info.get("pid"), key)

    def _FinishEnchant(self, playerId, key):
        busy = getattr(self, "mBusy", None)
        info = None
        if isinstance(busy, dict):
            info = busy.pop(key, None)
        self.mStateDirty = True
        shelves = 0
        cost = 0
        charged = False
        if isinstance(info, dict):
            shelves = int(info.get("shelves", 0) or 0)
            cost = int(info.get("cost", 0) or 0)
            charged = bool(info.get("charged"))
        entry = self.mTables.get(key)
        if not entry:
            print("===HET=== 结算时台子已空 %s" % (key,))
            if charged and cost and playerId:
                self._RefundExp(playerId, cost)      # 台子没了没附成，把扣的经验点退回去
            return
        src = entry["item"]
        print("===HET=== 开始结算 %s 物品=%s 书架=%d" % (key, item_name(src), shelves))
        item, gained = self._EnchantItem(src, shelves)
        if not item:
            if charged and cost and playerId:
                self._RefundExp(playerId, cost)      # 没附成（已满/不支持），退回经验点
            if enchant_category(item_name(src)) or vanilla_native_pools(item_name(src))[0] \
                    or vanilla_native_pools(item_name(src))[1]:
                self._Tip(playerId, u"§7这件物品的附魔已经满了（已退还经验）")
                print("===HET=== 附魔已满 %s" % item_name(src))
            else:
                self._Tip(playerId, u"§7这件物品没法用附魔台附魔（已退还经验）")
                print("===HET=== 没法附魔的物品 %s" % item_name(src))
            return
        self.SetItem(key, item)
        names = []
        for disp, level in gained:
            names.append(u"%s %s" % (disp, ROMAN[min(int(level), 5)]))
        self._Tip(playerId, u"§6附魔完成：§r" + u"§6、".join(names))
        # 原版附魔台完成音效
        if playerId:
            try:
                self.NotifyToClient(playerId, common.SOUND_EVENT, {
                    "sound": common.ENCHANT_TABLE_SOUND,
                    "entityId": playerId,
                })
            except Exception as e:
                print("===HET=== 播放附魔音效失败: %s" % (e,))
        # 注意：格式串必须用 unicode，否则 py2 下 "中文 %s" % u"中文" 会抛 UnicodeDecodeError
        print((u"===HET=== 附魔完成 %s -> %s" % (item_name(item), u",".join(names))).encode("utf-8"))

    NATIVE_CONFLICTS = {
        0: (1, 3, 4), 1: (0, 3, 4), 3: (0, 1, 4), 4: (0, 1, 3),       # 四种保护
        9: (10, 11), 10: (9, 11), 11: (9, 10),                         # 锋利 / 亡灵杀手 / 节肢杀手
        7: (25,), 25: (7,),                                            # 深海探索者 / 冰霜行者
        16: (18,), 18: (16,),                                          # 精准采集 / 时运
        22: (26,), 26: (22,),                                          # 无限 / 经验修补
        30: (31, 32), 31: (30,), 32: (30,),                            # 激流与忠诚/引雷
        33: (34,), 34: (33,),                                          # 多重射击 / 穿透
    }

    def _NativeConflictBlocked(self, item, eid):
        try:
            eid = int(eid)
        except (TypeError, ValueError):
            return False
        for other in self.NATIVE_CONFLICTS.get(eid, ()):
            if existing_native_level(item, other) > 0:
                return True
        return False

    def _ConflictBlocked(self, item, eid, is_mod):
        """斩首与抢夺互斥；幸运一直挖与连锁采集、精准采集、经验大丰收互斥；高级保护与原版保护互斥；
        一次性用品？与激流互斥；落雷与原版引雷互斥；无尽与原版无限互斥"""
        try:
            if (not is_mod) and self._NativeConflictBlocked(item, eid):
                return True
            if is_mod and eid == BEHEADING_ID and existing_native_level(item, NATIVE_LOOTING) > 0:
                return True
            if (not is_mod) and int(eid) == NATIVE_LOOTING and existing_level(item, BEHEADING_ID) > 0:
                return True
            if is_mod and eid == LUCKY_ID and existing_level(item, CHAIN_ID) > 0:
                return True
            if is_mod and eid == LUCKY_ID and existing_native_level(item, PRECISION_ENCHANT_ID) > 0:
                return True
            if is_mod and eid == LUCKY_ID and existing_level(item, HARVEST_ID) > 0:
                return True
            if is_mod and eid == HARVEST_ID and existing_level(item, LUCKY_ID) > 0:
                return True
            if is_mod and eid == CHAIN_ID and existing_level(item, LUCKY_ID) > 0:
                return True
            if (not is_mod) and int(eid) == PRECISION_ENCHANT_ID and existing_level(item, LUCKY_ID) > 0:
                return True
            if is_mod and eid == ADV_PROT_ID and existing_native_level(item, NATIVE_PROTECTION) > 0:
                return True
            if (not is_mod) and int(eid) == NATIVE_PROTECTION and existing_level(item, ADV_PROT_ID) > 0:
                return True
            if is_mod and eid == DISPOSABLE_ID and existing_native_level(item, NATIVE_RIPTIDE) > 0:
                return True
            if (not is_mod) and int(eid) == NATIVE_RIPTIDE and existing_level(item, DISPOSABLE_ID) > 0:
                return True
            if is_mod and eid == THUNDER_ID and existing_native_level(item, NATIVE_CHANNELING) > 0:
                return True
            if (not is_mod) and int(eid) == NATIVE_CHANNELING and existing_level(item, THUNDER_ID) > 0:
                return True
            if is_mod and eid == "quickdraw:infinity" and existing_native_level(item, NATIVE_INFINITY) > 0:
                return True
            if (not is_mod) and int(eid) == NATIVE_INFINITY and existing_level(item, "quickdraw:infinity") > 0:
                return True
        except Exception:
            pass
        return False

    def _CursePool(self, category):
        """按物品种类给出可附着的诅咒池。"""
        if category == "armor":
            return CURSE_ARMOR
        if category == "pickaxe":
            return CURSE_PICK
        if category == "trident":
            return CURSE_TRIDENT
        if category in ("bow", "crossbow", "vanilla_bow", "vanilla_crossbow",
                        "axe", "sword", "hoe"):
            return CURSE_WEAPON
        if category == "book":
            return CURSE_BOOK
        return []

    def _PickEligible(self, pool, item, cur_get, is_mod):
        """从池子里过滤掉已满级和冲突附魔后随机抽 1 条。"""
        ok = []
        for pair in pool:
            eid, mx = pair
            if cur_get(item, eid) >= mx:
                continue
            if self._ConflictBlocked(item, eid, is_mod):
                continue
            ok.append(pair)
        if not ok:
            return None
        return random.choice(ok)

    def _RollEnchantPool(self, commons, treasures, item, cur_get, treasure_chance, is_mod):
        """从一个附魔池里抽 1 条：
        - 先按宝藏概率决定这次走宝藏池还是普通池；
        - 没触发宝藏概率时不会歪到宝藏池（除非该来源没有普通附魔）"""
        def ok(pair):
            eid, mx = pair
            if cur_get(item, eid) >= mx:
                return False
            return not self._ConflictBlocked(item, eid, is_mod)

        got_treasure = bool(treasures) and random.random() < treasure_chance
        source = treasures if got_treasure else commons
        pool = [p for p in source if ok(p)]
        if not pool and got_treasure:
            # 宝藏池都满级了才退回普通池（仍然只能抽没满的）
            pool = [p for p in commons if ok(p)]
        if not pool:
            return None
        return random.choice(pool)

    def _EnchantItem(self, srcItem, shelves=0):
        """按物品类别 + 书架等级 抽 1~3 条附魔。
        - 书架数 shelves(0~15) 决定：附魔等级 enchant_lv = min(30, 1+2*shelves)、
          宝藏概率 = 5% + 0.5%*shelves
        - 每次附魔先按 CURSE_CHANCE 判定是否附带 1 条诅咒附魔（有适用诅咒时才判定）
        - 自定义物品（模组弓/弩/盔甲）走自定义附魔池；原版物品走原版附魔池；
          原版盔甲两边都能抽到（模组盔甲附魔 + 原版保护/耐久等）
        返回 (新物品, [(附魔名, 等级)])"""
        name = item_name(srcItem)
        try:
            shelves = int(shelves or 0)
        except (TypeError, ValueError):
            shelves = 0
        shelves = max(0, min(MAX_SHELVES, shelves))
        enchant_lv = min(30, 1 + 2 * shelves)
        treasure_chance = min(TREASURE_CAP, TREASURE_CHANCE + TREASURE_STEP * shelves)
        category = enchant_category(name)
        mod_common, mod_treasure = [], []
        if category == "bow":
            mod_common, mod_treasure = BOW_COMMON, BOW_TREASURE
        elif category == "crossbow":
            mod_common, mod_treasure = CROSS_COMMON, CROSS_TREASURE
        elif category == "armor":
            if is_helmet(name):
                mod_common, mod_treasure = HELMET_COMMON, HELMET_TREASURE
            elif is_boots(name):
                mod_common, mod_treasure = BOOTS_COMMON, ARMOR_TREASURE
            else:
                mod_common, mod_treasure = ARMOR_COMMON, ARMOR_TREASURE
        elif category == "axe":
            mod_common, mod_treasure = AXE_COMMON, AXE_TREASURE
        elif category == "pickaxe":
            mod_common, mod_treasure = PICK_COMMON, PICK_TREASURE
        elif category == "sword":
            mod_common, mod_treasure = SWORD_COMMON, SWORD_TREASURE
        elif category == "hoe":
            mod_common, mod_treasure = HOE_COMMON, HOE_TREASURE
        elif category == "vanilla_bow":
            mod_common, mod_treasure = [], [(WISDOM_ID, 3)]
        elif category == "vanilla_crossbow":
            mod_common, mod_treasure = [], [("quickdraw:infinity", 1)]
        elif category == "trident":
            mod_common, mod_treasure = TRIDENT_COMMON, TRIDENT_TREASURE
        elif category == "book":
            mod_common, mod_treasure = BOOK_COMMON, BOOK_TREASURE
        native_common, native_treasure = vanilla_native_pools(name)
        has_mod = bool(mod_common or mod_treasure)
        has_native = bool(native_common or native_treasure)
        if not has_mod and not has_native:
            return None, []
        item = dict(srcItem)
        tries = random.choice((1, 1, 2, 2, 3))
        curse_pool = self._CursePool(category)
        curse_pending = bool(curse_pool) and random.random() < CURSE_CHANCE
        gained = []
        for _i in range(tries):
            if curse_pending:
                curse_pending = False
                picked = self._PickEligible(curse_pool, item, existing_level, True)
                if picked is not None:
                    eid, maxLevel = picked
                    lv = roll_enchant_level(maxLevel, enchant_lv)
                    if add_enchant(item, eid, lv):
                        gained.append((ENCHANT_NAMES.get(eid, eid), lv))
                    continue
            use_mod = has_mod and ((not has_native) or random.random() < 0.5)
            picked = None
            if use_mod:
                # 模组池没抽到（例如斧子宝藏池满级/冲突）就退回原版池照常抽效率/耐久等
                picked = self._RollEnchantPool(mod_common, mod_treasure, item,
                                               existing_level, treasure_chance, True)
                if picked is None and has_native:
                    use_mod = False
            if picked is None and (not use_mod) and has_native:
                picked = self._RollEnchantPool(native_common, native_treasure, item,
                                               existing_native_level, treasure_chance, False)
            if picked is None:
                continue
            eid, maxLevel = picked
            cur_get = existing_level if use_mod else existing_native_level
            cur = cur_get(item, eid)
            lv = roll_enchant_level(maxLevel, enchant_lv)
            if lv <= cur:
                lv = min(maxLevel, cur + 1)
            if use_mod:
                if add_enchant(item, eid, lv):
                    gained.append((ENCHANT_NAMES.get(eid, eid), lv))
            else:
                if add_native_enchant(item, eid, lv):
                    gained.append((VANILLA_NAMES.get(eid, str(eid)), lv))
        if not gained:
            return None, []
        if name == "minecraft:book":
            # 普通书附魔后变成附魔书（附魔存在 enchantData 里）
            item["newItemName"] = "minecraft:enchanted_book"
            item["itemName"] = "minecraft:enchanted_book"
            item["newAuxValue"] = 0
        if item_name(item) in ("minecraft:enchanted_book", "minecraft:book"):
            common.apply_book_tips(item)
        return item, gained

    # ------------------------------------------------------------------ 打火石不点火
    def _FireSpots(self, pos, face):
        pos = (int(pos[0]), int(pos[1]), int(pos[2]))
        spots = [pos, (pos[0], pos[1] + 1, pos[2])]
        try:
            offset = FACE_OFFSET.get(int(face))
        except (TypeError, ValueError):
            offset = None
        if offset:
            spots.append((pos[0] + offset[0], pos[1] + offset[1], pos[2] + offset[2]))
        return spots

    @staticmethod
    def _IsFire(dim, pos):
        try:
            info = compFactory.CreateBlockInfo(levelId).GetBlockNew(pos, dim)
        except Exception:
            return False
        if isinstance(info, dict):
            return (info.get("name") or "") == "minecraft:fire"
        return False

    def _NoFire(self, dim, pos, face, force=False):
        """打火石本来会在点击面旁边生一团火：记下现在哪些位置已经是火，0.2 秒后清掉新冒出来的
        force=True 时不看“点之前有没有火”，直接把落点上的火清掉（用于“之后”事件）"""
        spots = self._FireSpots(pos, face)
        if force:
            before = []
        else:
            before = [p for p in spots if self._IsFire(dim, p)]
        try:
            self.mGame.AddTimer(0.2, self._SweepFire, dim, spots, before)
        except Exception:
            pass

    def _SweepFire(self, dim, spots, before):
        keep = set(before)
        for p in spots:
            if p in keep:
                continue
            if self._IsFire(dim, p):
                try:
                    compFactory.CreateBlockInfo(levelId).SetBlockNew(
                        p, {"name": "minecraft:air", "aux": 0}, 0, dim)
                    print("===HET=== 打火石点出的火已清掉 %s" % (p,))
                except Exception as e:
                    print("===HET=== 清火失败 %s %s" % (p, e))

    # ------------------------------------------------------------------ 事件
    def OnBlockUse(self, args):
        self._EnsureState()
        if args.get("blockName") != TABLE_BLOCK:
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        self.mSeen[playerId] = 1
        now = time.time()
        if now - self.mLastUse.get(playerId, 0) < USE_COOLDOWN:
            return
        self.mLastUse[playerId] = now
        pos = (args.get("x", 0), args.get("y", 0), args.get("z", 0))
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                return
        key = pos_key(dim, pos)
        self._Remember(key, dim, pos)
        entry = self.mTables.get(key)
        handItem = self._GetHandItem(playerId)
        handName = item_name(handItem)
        print("===HET=== 右键台子 %s 手持=%s" % (pos, handName))

        # 打火石：开始附魔，顺便取消这次使用，别让它点火
        if handName == FLINT_STEEL:
            args["cancel"] = True
            if now - self.mFlintLock.get(playerId, 0) >= USE_COOLDOWN:
                self.mFlintLock[playerId] = now
                self._NoFire(dim, pos, args.get("face"))
                self._StartEnchant(playerId, key, pos, dim, entry)
            return

        if entry:
            self._FinishIfDue(key)
            left = self._BusyLeft(key)
            if left > 0:
                self._Tip(playerId, u"§d附魔还没结束，还要 %d 秒才能取回"
                          % max(1, int(left + 0.5)))
                return
            # 台面上已有物品：空手右键取回，手上还拿着东西就提示一下
            if not handName:
                self._Take(playerId, key, entry)
            else:
                self._Tip(playerId, "§e台面上已经有物品了，空手右键可以取回")
            return
        if not handName:
            self._Tip(playerId, "§7手持要附魔的物品右键，可以放到台面上")
            return
        self._Place(playerId, key, pos, dim, handItem)

    def OnItemUseOn(self, args):
        """物品对块使用（打火石走这里）。args["ret"] = True 会把这次使用拦掉，原版就不会点火"""
        self._EnsureState()
        playerId = args.get("entityId") or args.get("playerId")
        if not playerId:
            return
        try:
            pos = (int(args.get("x", 0)), int(args.get("y", 0)), int(args.get("z", 0)))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                return
        try:
            info = compFactory.CreateBlockInfo(levelId).GetBlockNew(pos, dim)
        except Exception:
            info = None
        if not isinstance(info, dict) or (info.get("name") or "") != TABLE_BLOCK:
            return
        handName = item_name(self._GetHandItem(playerId))
        print("===HET=== 物品对块使用 %s @ %s 手持=%s" % (pos, dim, handName))
        if handName != FLINT_STEEL:
            return
        args["ret"] = True      # 拦掉原版点火
        now = time.time()
        if now - self.mFlintLock.get(playerId, 0) < USE_COOLDOWN:
            return
        self.mFlintLock[playerId] = now
        key = pos_key(dim, pos)
        self._NoFire(dim, pos, args.get("face"))
        self._StartEnchant(playerId, key, pos, dim, self.mTables.get(key))

    def OnItemUseOnAfter(self, args):
        """物品对块使用“之后”一定触发：兜底把附魔开起来，并清掉这一下点出来的火"""
        self._EnsureState()
        if (args.get("blockName") or "") != TABLE_BLOCK:
            return
        playerId = args.get("entityId")
        if not playerId:
            return
        handName = item_name(args.get("itemDict") or {}) or item_name(self._GetHandItem(playerId))
        print("===HET=== 物品对块使用后 (%s,%s,%s) 手持=%s"
              % (args.get("x"), args.get("y"), args.get("z"), handName))
        if handName != FLINT_STEEL:
            return
        now = time.time()
        if now - self.mFlintLock.get(playerId, 0) < USE_COOLDOWN:
            return   # 前面的 ServerItemUseOnEvent 已经处理过这一下
        self.mFlintLock[playerId] = now
        try:
            pos = (int(args.get("x", 0)), int(args.get("y", 0)), int(args.get("z", 0)))
        except (TypeError, ValueError):
            return
        dim = args.get("dimensionId")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                dim = 0
        key = pos_key(dim, pos)
        # 这条是“之后”，火可能已经点着了，强制清
        self._NoFire(dim, pos, args.get("face"), force=True)
        self._StartEnchant(playerId, key, pos, dim, self.mTables.get(key))

    def OnInteract(self, args):
        """打火石点方块走这里：cancel 掉原版点火，改成开始附魔"""
        self._EnsureState()
        name = args.get("blockName") or args.get("fullName")
        if name != TABLE_BLOCK:
            return
        playerId = args.get("playerId")
        if not playerId:
            return
        if item_name(self._GetHandItem(playerId)) != FLINT_STEEL:
            return
        args["cancel"] = True
        now = time.time()
        if now - self.mFlintLock.get(playerId, 0) < USE_COOLDOWN:
            return   # 和 ServerBlockUseEvent 重复到达，只处理一次
        self.mFlintLock[playerId] = now
        pos = (args.get("x", 0), args.get("y", 0), args.get("z", 0))
        dim = args.get("dimensionId")
        if dim is None:
            dim = args.get("dimension")
        if dim is None:
            try:
                dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            except Exception:
                return
        key = pos_key(dim, pos)
        self._NoFire(dim, pos, args.get("face"))
        self._StartEnchant(playerId, key, pos, dim, self.mTables.get(key))

    def OnTryDestroyBlock(self, args):
        self._EnsureState()
        if args.get("fullName") != TABLE_BLOCK:
            return
        pos = (args.get("x", 0), args.get("y", 0), args.get("z", 0))
        playerId = args.get("playerId")
        try:
            dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
        except Exception:
            dim = 0
        key = pos_key(dim, pos)
        entry = self.mTables.get(key)
        if not entry:
            return
        # 附魔中途被拆：先把附魔结算掉，别让玩家白等 2 秒
        if self._BusyLeft(key) > 0:
            self._FinishEnchant(playerId, key)
            entry = self.mTables.get(key)
            if not entry:
                return
        item = to_api_item(entry["item"])
        try:
            self.mItemLevel.SpawnItemToLevel(item, entry["dim"], entry["pos"])
        except Exception:
            pass
        self._RemoveDisplay(key)
        self.mTables.pop(key, None)
        known = getattr(self, "mKnown", None)
        if isinstance(known, dict):
            known.pop(key, None)
        self._Save()
        self.mStateDirty = True

    def OnTryTouch(self, args):
        eid = args.get("itemEntityId")
        if eid is None:
            eid = args.get("entityId")
        if eid is None:
            eid = args.get("targetId")
        if eid is None:
            return
        if str(eid) in self.mDisplay:
            args["cancel"] = True
            args["pickupDelay"] = 100000

    # ------------------------------------------------------------------ 书架粒子
    def _Remember(self, key, dim, pos):
        """记住玩家碰过的台子：台面空着也要有粒子（原版就是这样）"""
        known = getattr(self, "mKnown", None)
        if not isinstance(known, dict):
            known = {}
            self.mKnown = known
        known[key] = (int(dim), (int(pos[0]), int(pos[1]), int(pos[2])))

    def _ScanAround(self, playerId, pos, now):
        """玩家附近没登记过台子时，顺着人扫一圈（每 5 秒一次），保证走过去就能看到粒子"""
        if now - self.mScanAt.get(playerId, 0) < 5.0:
            return
        self.mScanAt[playerId] = now
        try:
            dim = compFactory.CreateDimension(playerId).GetPlayerDimensionId()
            blockComp = compFactory.CreateBlockInfo(levelId)
        except Exception:
            return
        base = (int(pos[0]), int(pos[1]), int(pos[2]))
        found = 0
        for dx in range(-5, 6):
            for dz in range(-5, 6):
                for dy in range(-3, 4):
                    spot = (base[0] + dx, base[1] + dy, base[2] + dz)
                    try:
                        info = blockComp.GetBlockNew(spot, dim)
                    except Exception:
                        continue
                    if isinstance(info, dict) and (info.get("name") or "") == TABLE_BLOCK:
                        key = pos_key(dim, spot)
                        if key not in self.mKnown:
                            print("===HET=== 扫到附近的台子 %s" % (spot,))
                        self.mKnown[key] = (int(dim), spot)
                        found += 1
                        if found >= 4:
                            return

    def _Shelves(self, key, entry, now):
        """原版有效书架：以台子为中心 5×5、上下一格内的书架，最多算 15 个"""
        cache = self.mShelfCache.get(key)
        if cache and now - cache["time"] < SHELF_TTL:
            return cache["list"]
        pos = entry["pos"]
        dim = entry["dim"]
        base = (int(pos[0]), int(pos[1]), int(pos[2]))
        found = []
        try:
            blockComp = compFactory.CreateBlockInfo(levelId)
        except Exception:
            blockComp = None
        if blockComp is not None:
            for dx in range(-2, 3):
                for dz in range(-2, 3):
                    if dx == 0 and dz == 0:
                        continue
                    for dy in (-1, 0, 1, 2):
                        spot = (base[0] + dx, base[1] + dy, base[2] + dz)
                        try:
                            info = blockComp.GetBlockNew(spot, dim)
                        except Exception:
                            continue
                        if isinstance(info, dict) and (info.get("name") or "") == "minecraft:bookshelf":
                            found.append([spot[0], spot[1], spot[2]])
                            if len(found) >= MAX_SHELVES:
                                break
                    if len(found) >= MAX_SHELVES:
                        break
                if len(found) >= MAX_SHELVES:
                    break
        self.mShelfCache[key] = {"time": now, "list": found}
        if self.mShelfLog.get(key) != len(found):
            self.mShelfLog[key] = len(found)
            print("===HET=== 台子 %s 附近有效书架 %d 个" % (key, len(found)))
        return found

    def _PushGlyphState(self, players, playerPos, playerDim, force=False):
        """把「玩家附近每张台子的状态」下发给客户端：
        - shelves：有效书架坐标（客户端据此播金色字形粒子）
        - open：台面上有没有物品（1=有，书本打开贴台面；0=没东西，书本合上漂浮）
        - busy：是否正在附魔（1=打火石点过、2 秒结算中，粒子变多加速往台心汇聚）
        状态一变（放上/取下/附魔开始与结束）就立刻重发，平时每 GLYPH_INTERVAL 秒续命重发一次。
        """
        now = time.time()
        known = getattr(self, "mKnown", None)
        if not isinstance(known, dict):
            known = {}
            self.mKnown = known
        if not isinstance(getattr(self, "mGlyphSig", None), dict):
            self.mGlyphSig = {}
        targets = dict(known)
        for key, entry in self.mTables.items():
            targets[key] = (entry["dim"], entry["pos"])
        pending = {}
        for key, value in targets.items():
            dim, pos = value[0], value[1]
            for index, pid in enumerate(players):
                if playerDim.get(pid) != dim:
                    continue
                p = playerPos[index]
                if abs(p[0] - pos[0]) > GLYPH_RANGE or abs(p[1] - pos[1]) > GLYPH_RANGE \
                        or abs(p[2] - pos[2]) > GLYPH_RANGE:
                    continue
                shelves = self._Shelves(key, {"pos": pos, "dim": dim}, now)
                busy = 1 if key in self.mBusy else 0
                has_item = 1 if key in self.mTables else 0
                pending.setdefault(pid, []).append({
                    "key": key,
                    "pos": [int(pos[0]), int(pos[1]), int(pos[2])],
                    "shelves": shelves,
                    "busy": busy,
                    "open": has_item,
                })
        for pid in players:
            items = pending.get(pid) or []
            items.sort(key=lambda d: d["key"])
            if not items:
                if self.mGlyphOn.get(pid):
                    self.mGlyphOn[pid] = False
                    self.mGlyphSig[pid] = ""
                    self.NotifyToClient(pid, GLYPH_EVENT, {"tables": []})
                    print("===HET=== 停止下发粒子状态（附近没有台子）")
                continue
            sig = u"|".join([u"%s,%d,%d,%d" % (it["key"], len(it["shelves"]), it["busy"], it["open"])
                             for it in items])
            changed = (sig != self.mGlyphSig.get(pid))
            first = not self.mGlyphOn.get(pid)
            if (not force) and (not first) and (not changed) \
                    and now - self.mGlyphSent.get(pid, 0) < GLYPH_INTERVAL:
                continue
            self.mGlyphOn[pid] = True
            self.mGlyphSent[pid] = now
            self.mGlyphSig[pid] = sig
            self.NotifyToClient(pid, GLYPH_EVENT, {"tables": items})
            if first:
                shelves = len(items[0].get("shelves") or [])
                print("===HET=== 开始下发粒子状态 台数=%d 首个台子书架=%d" % (len(items), shelves))
            elif changed:
                print("===HET=== 台子状态变化 %s" % (sig.encode("utf-8"),))

    def _GatherPlayers(self):
        """拿到当前在线（或记录过）的玩家、坐标、维度"""
        try:
            players = serverApi.GetPlayerList() or []
        except Exception:
            players = []
        if not players:
            players = list(getattr(self, "mSeen", {}).keys())
        activePlayers = []
        activePos = []
        playerDim = {}
        for pid in players:
            try:
                p = compFactory.CreatePos(pid).GetPos()
            except Exception:
                p = None
            try:
                playerDim[pid] = compFactory.CreateDimension(pid).GetPlayerDimensionId()
            except Exception:
                playerDim[pid] = 0
            if p:
                activePlayers.append(pid)
                activePos.append(p)
        return activePlayers, activePos, playerDim

    def _PushNow(self):
        """台子状态一变就立刻推一次（放上/取下物品、附魔开始/结束），不用等 1 秒心跳"""
        self._EnsureState()
        activePlayers, activePos, playerDim = self._GatherPlayers()
        if not activePlayers:
            return
        self._PushGlyphState(activePlayers, activePos, playerDim, force=True)

    # ------------------------------------------------------------------ 心跳
    def OnTick(self):
        self._EnsureState()
        if not getattr(self, "mTickLogged", False):
            self.mTickLogged = True
            print("===HET=== 心跳已启动（Update 驱动） 已登记台子=%d 有物品的台子=%d"
                  % (len(self.mKnown), len(self.mTables)))
        # 计时器万一来不了，这里按截止时间兜底结算，绝不让物品被永久锁住
        now = time.time()
        for key in list(self.mBusy.keys()):
            info = self.mBusy.get(key)
            if not info:
                continue
            if now >= info.get("end", 0):
                self._FinishEnchant(info.get("pid"), key)
        activePlayers, activePos, playerDim = self._GatherPlayers()
        for index, pid in enumerate(activePlayers):
            try:
                self._ScanAround(pid, activePos[index], time.time())
            except Exception:
                pass
        for key, entry in list(self.mTables.items()):
            pos = entry.get("pos")
            if not pos:
                continue
            near = False
            for p in activePos:
                if abs(p[0] - pos[0]) <= NEAR_DIST and abs(p[2] - pos[2]) <= NEAR_DIST \
                        and abs(p[1] - pos[1]) <= NEAR_DIST:
                    near = True
                    break
            alive = self._IsAlive(entry.get("eid"))
            if near and not alive:
                self._SpawnDisplay(key)
            elif (not near) and alive:
                self._RemoveDisplay(key)
        try:
            self._PushGlyphState(activePlayers, activePos, playerDim)
        except Exception as e:
            print("===HET=== 粒子状态下发异常 %s" % (e,))

    def Destroy(self):
        for key in list(self.mTables.keys()):
            self._RemoveDisplay(key)
        ServerSystem.Destroy(self)
