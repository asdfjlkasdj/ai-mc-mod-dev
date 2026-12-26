# -*- coding: utf-8 -*-
"""更好的附魔 —— 公共常量（服务端 / 客户端共用）

原来这些常量散在「更多饰品」工程的 questCommon.py 里（那里面还有任务书、饰品栏、
背包等与附魔无关的东西）。这里只保留附魔系统真正用到的部分：
- 模块名与系统名（注册、跨系统调用、UI 注册都要用）
- 自定义弓 / 弩的物品 ID 表与手感数值
- 伤害数字、准星 HUD 的 UI key / 类路径 / 事件名
"""

MOD_NAME = "Script_BetterEnchant"
CLIENT_SYSTEM_NAME = "EnchantClientSystem"
SERVER_SYSTEM_NAME = "EnchantServerSystem"

# 伤害数字 HUD（只显示自己打出的伤害）
DAMAGE_UI_KEY = "damageHud"
DAMAGE_UI_CLS = "Script_BetterEnchant.damageHud.DamageHudScreen"
DAMAGE_UI_DEF = "damageHud.main"
DAMAGE_NUMBER_EVENT = "DamageNumberClientEvent"
DAMAGE_SERVER_SYSTEM_NAME = "DamageServerSystem"

# 弓的瞄准准星（只在拉弓蓄力 / 弩已上弦时显示）
CROSSHAIR_UI_KEY = "crosshairHud"
CROSSHAIR_UI_CLS = "Script_BetterEnchant.crosshairHud.CrosshairHudScreen"
CROSSHAIR_UI_DEF = "crosshairHud.main"
TRIPLE_BOW_ITEM_ID = "triple_bow:bow"

# 四把进阶金属弓：键为物品 ID，值为（伤害加成, 满蓄 tick, 中文名）
METAL_BOWS = {
    "metal_bow:iron_bow": (1.0, 20, u"铁弓"),
    "metal_bow:gold_bow": (1.0, 10, u"金弓"),
    "metal_bow:diamond_bow": (2.0, 20, u"钻石弓"),
    "metal_bow:obsidian_bow": (2.5, 20, u"黑曜石弓"),
}

# 所有「由脚本接管发射」的弓（客户端准星、服务端发射都按这张表判断）
BOW_ITEM_IDS = (TRIPLE_BOW_ITEM_ID,) + tuple(METAL_BOWS.keys())

# 四把弩：键为物品 ID，值为（伤害加成, 满拉弦 tick, 中文名）
CROSSBOWS = {
    "metal_crossbow:iron_crossbow": (1.0, 25, u"铁弩"),
    "metal_crossbow:gold_crossbow": (1.0, 13, u"金弩"),
    "metal_crossbow:diamond_crossbow": (2.0, 25, u"钻石弩"),
    "metal_crossbow:netherite_crossbow": (2.5, 25, u"下界合金弩"),
}

CROSSBOW_ITEM_IDS = tuple(CROSSBOWS.keys())

# 已上弦版本：拉满弦后把手上的弩换成这几个 ID，贴图固定是满弦带箭那一帧，
# 再点一下右键才发射（和原版弩一样）。值是被换下来的本体 ID。
CROSSBOW_CHARGED = {
    "metal_crossbow:iron_crossbow_charged": "metal_crossbow:iron_crossbow",
    "metal_crossbow:gold_crossbow_charged": "metal_crossbow:gold_crossbow",
    "metal_crossbow:diamond_crossbow_charged": "metal_crossbow:diamond_crossbow",
    "metal_crossbow:netherite_crossbow_charged": "metal_crossbow:netherite_crossbow",
}
CROSSBOW_CHARGED_IDS = tuple(CROSSBOW_CHARGED.keys())
CROSSBOW_CHARGED_OF = dict((v, k) for k, v in CROSSBOW_CHARGED.items())

# 所有由脚本接管发射的远程武器
RANGED_ITEM_IDS = BOW_ITEM_IDS + CROSSBOW_ITEM_IDS + CROSSBOW_CHARGED_IDS
# 客户端松手 → 通知服务端发射（手机端引擎的松手事件不触发时兜底）
WEAPON_SHOOT_EVENT = "TripleBowShootRequest"
# 靴子「二段跳」：客户端按下跳跃键 → 通知服务端空中再跳一次
DOUBLE_JUMP_EVENT = "DoubleJumpRequest"
# 原版音效播放：服务端通知客户端用原版音效名播放
SOUND_EVENT = "BetterEnchantPlaySound"
WEAPON_SERVER_SYSTEM_NAME = "WeaponServerSystem"
TABLE_SERVER_SYSTEM_NAME = "TableItemServerSystem"
BOW_SOUND = "random.bow"
ENCHANT_TABLE_SOUND = "block.enchanting_table.use"

# 附魔图鉴数据（不做任务书界面，但保留一份清单方便以后扩展 / 写说明）
ENCHANT_RANK_COLOR = {
    "treasure": (1.0, 0.78, 0.0),
    "common": (1.0, 1.0, 1.0),
    "curse": (1.0, 0.25, 0.25),
}
ENCHANT_RANK_NAME = {
    "treasure": u"宝藏",
    "common": u"普通",
    "curse": u"诅咒",
}
ENCHANTS = [
    {"id": "quickdraw:quick_draw", "name": u"快速拉弓", "levels": u"I–III",
     "rank": "treasure", "where": u"弓",
     "desc": u"满蓄力门槛 -30% / -50% / -90%"},
    {"id": "quickdraw:arrow_rain", "name": u"万箭齐发", "levels": u"I–V",
     "rank": "treasure", "where": u"弓",
     "desc": u"每支箭 50% 概率额外分裂出「等级」支散箭"},
    {"id": "quickdraw:infinity", "name": u"无尽", "levels": u"I",
     "rank": "treasure", "where": u"弓 / 弩",
     "desc": u"不消耗箭矢"},
    {"id": "quickdraw:bow_power", "name": u"力量", "levels": u"I–V",
     "rank": "common", "where": u"弓 / 弩",
     "desc": u"箭矢伤害 ×1.25 / ×1.5 / ×1.75 / ×2.0 / ×2.25"},
    {"id": "quickdraw:bow_punch", "name": u"冲击", "levels": u"I–II",
     "rank": "common", "where": u"弓 / 弩",
     "desc": u"箭矢命中额外击退"},
    {"id": "quickdraw:bow_flame", "name": u"火矢", "levels": u"I",
     "rank": "common", "where": u"弓 / 弩",
     "desc": u"箭矢命中点燃目标 5 秒"},
    {"id": "quickdraw:bow_unbreaking", "name": u"耐久", "levels": u"I–III",
     "rank": "common", "where": u"弓 / 弩",
     "desc": u"每级 lv/(lv+1) 概率本次不掉耐久"},
    {"id": "quickdraw:burst", "name": u"连发", "levels": u"I–V",
     "rank": "treasure", "where": u"弩",
     "desc": u"50% 概率触发，之后每 0.05s 连射 1 支，共追加「等级」支"},
    {"id": "mingdao:last_stand", "name": u"名刀司命", "levels": u"I–III",
     "rank": "treasure", "where": u"头盔 / 胸甲 / 护腿 / 靴子",
     "desc": u"受到致命伤害锁血到 1 点进入无敌时间，60s 冷却"},
    {"id": "endure:indestructible", "name": u"不可摧毁", "levels": u"I",
     "rank": "common", "where": u"头盔 / 胸甲 / 护腿 / 靴子",
     "desc": u"耐久耗尽不销毁，自动卸下放进背包"},
    {"id": "endure:brittle", "name": u"易损", "levels": u"I",
     "rank": "curse", "where": u"所有带耐久的物品",
     "desc": u"装备耐久损耗加倍"},
    {"id": "weakness:weakness", "name": u"软弱无力", "levels": u"I",
     "rank": "curse", "where": u"剑 / 弓 / 斧 / 锄 / 弩",
     "desc": u"武器造成的伤害减半"},
    {"id": "endure:greater_thorns", "name": u"高级荆棘", "levels": u"I–III",
     "rank": "common", "where": u"头盔 / 胸甲 / 护腿 / 靴子",
     "desc": u"反弹的伤害更疼"},
    {"id": "endure:advanced_protection", "name": u"高级保护", "levels": u"I–III",
     "rank": "common", "where": u"头盔 / 胸甲 / 护腿 / 靴子",
     "desc": u"更高的减伤"},
    {"id": "endure:night_vision", "name": u"夜视", "levels": u"I",
     "rank": "treasure", "where": u"头盔",
     "desc": u"获得夜视效果"},
    {"id": "purify:purify", "name": u"净化", "levels": u"I–III",
     "rank": "treasure", "where": u"头盔 / 胸甲 / 护腿 / 靴子",
     "desc": u"每级减少负面效果时间 20%，四件装备可叠加；减免超过 100% 的部分等量增加正面效果时间"},
    {"id": "beheading:beheading", "name": u"斩首", "levels": u"I–III",
     "rank": "treasure", "where": u"斧 / 三叉戟",
     "desc": u"击杀生物概率掉落对应头颅"},
    {"id": "chainmine:chain_mining", "name": u"连锁采集", "levels": u"I–III",
     "rank": "common", "where": u"镐 / 斧",
     "desc": u"连锁采集方块"},
    {"id": "luckymine:lucky_mine", "name": u"幸运一直挖", "levels": u"I",
     "rank": "common", "where": u"镐",
     "desc": u"挖矿 10% 概率让触发的矿石在 5 秒内每次挖掉都立刻原地刷新（冷却 5 秒）"},
    {"id": "autosmelt:auto_smelt", "name": u"自动冶炼", "levels": u"I",
     "rank": "common", "where": u"镐 / 斧",
     "desc": u"挖下来的方块按熔炉配方自动冶炼"},
    {"id": "harvest:xp_harvest", "name": u"经验大丰收", "levels": u"I–III",
     "rank": "common", "where": u"镐",
     "desc": u"挖矿掉落的经验 +20%×等级（与幸运一直挖冲突）"},
    {"id": "venom:venom", "name": u"淬毒", "levels": u"I",
     "rank": "common", "where": u"斧 / 剑",
     "desc": u"命中目标时给目标附加 5 秒中毒效果"},
    {"id": "butchery:butchery", "name": u"屠宰场", "levels": u"I–III",
     "rank": "common", "where": u"剑 / 斧",
     "desc": u"对动物伤害 +30%×等级，击杀动物经验 +40%×等级"},
    {"id": "lavawalker:lava_walker", "name": u"熔岩行者", "levels": u"I",
     "rank": "common", "where": u"靴子",
     "desc": u"靠近岩浆时将脚边 2 格范围内的岩浆变成岩浆块，并免疫岩浆块伤害"},
    {"id": "doublejump:double_jump", "name": u"二段跳", "levels": u"I",
     "rank": "common", "where": u"靴子",
     "desc": u"在空中可以再跳一次"},
    {"id": "wisdom:wisdom", "name": u"聪慧", "levels": u"I–III",
     "rank": "treasure", "where": u"斧 / 弓 / 剑",
     "desc": u"击杀生物掉落的经验增加"},
    {"id": "disposable:disposable", "name": u"一次性用品？", "levels": u"I",
     "rank": "common", "where": u"三叉戟",
     "desc": u"投出的三叉戟落地或命中时，对附近 3×3 范围造成 30 点无视护甲伤害，随后三叉戟消失并留下一本带全部附魔的附魔书"},
    {"id": "thunder:thunder_strike", "name": u"落雷", "levels": u"I",
     "rank": "common", "where": u"三叉戟",
     "desc": u"投出的三叉戟命中或落地会召唤落雷，且三叉戟在雨天或雷雨天的伤害 ×1.5"},
    {"id": "painmask:pain_mask", "name": u"痛苦面具", "levels": u"I",
     "rank": "common", "where": u"头盔",
     "desc": u"受到伤害时，周围 5 格内的所有其他生物受到等量伤害"},
    {"id": "enrich:enrichment", "name": u"富营养化", "levels": u"I",
     "rank": "common", "where": u"锄",
     "desc": u"右键泥土 / 草方块锄成营养耕地，营养耕地上成熟收获作物会额外产出一个小经验球"},
]

# 原版附魔中文名（只用于附魔书 tips；与 tableItemServerSystem.VANILLA_NAMES 保持一致）
NATIVE_ENCHANT_NAMES = {
    0: u"保护", 1: u"火焰保护", 2: u"摔落保护", 3: u"爆炸保护", 4: u"弹射物保护",
    5: u"荆棘", 6: u"水下呼吸", 7: u"深海探索者", 8: u"水下速掘", 9: u"锋利",
    10: u"亡灵杀手", 11: u"节肢杀手", 12: u"击退", 13: u"火焰附加", 14: u"抢夺",
    15: u"效率", 16: u"精准采集", 17: u"耐久", 18: u"时运", 19: u"力量",
    20: u"冲击", 21: u"火矢", 22: u"无限", 23: u"海之眷顾", 24: u"饵钓",
    25: u"冰霜行者", 26: u"经验修补", 27: u"绑定诅咒", 28: u"消失诅咒",
    29: u"穿刺", 30: u"激流", 31: u"忠诚", 32: u"引雷", 33: u"多重射击",
    34: u"穿透", 35: u"快速装填", 36: u"灵魂疾行", 37: u"迅捷潜行", 38: u"风爆",
}
ENCHANT_RANK_HEX = {
    "treasure": u"§6",
    "common": u"§f",
    "curse": u"§c",
}
_ROMAN_LEVELS = (u"", u"I", u"II", u"III", u"IV", u"V", u"VI", u"VII", u"VIII", u"IX", u"X")


def get_enchant_info(ench_id):
    for ench in ENCHANTS:
        if ench.get("id") == ench_id:
            return ench
    return None


def roman_level(level):
    try:
        level = int(level)
    except Exception:
        level = 1
    if level < 1:
        level = 1
    if level < len(_ROMAN_LEVELS):
        return _ROMAN_LEVELS[level]
    return u"%d" % level


def _norm_pairs(data, is_str_key):
    out = []
    if isinstance(data, dict):
        data = list(data.items())
    if not isinstance(data, (list, tuple)):
        return out
    try:
        _string_types = (basestring,)
    except NameError:
        _string_types = (str,)
    # 单条 (id, lv) 也兼容
    if len(data) == 2 and not isinstance(data[1], (list, tuple, dict)):
        if (is_str_key and isinstance(data[0], _string_types)) or \
                ((not is_str_key) and not isinstance(data[0], _string_types)):
            data = [data]
    for entry in data:
        try:
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                key, lv = entry[0], entry[1]
            elif isinstance(entry, dict):
                key = entry.get("id") or entry.get("enchId") or entry.get("name")
                lv = entry.get("level") or entry.get("lv") or 1
            else:
                continue
            if is_str_key:
                key = str(key)
                if not key:
                    continue
            else:
                key = int(key)
            lv = int(lv)
            if lv > 0:
                out.append((key, lv))
        except Exception:
            continue
    return out


def build_book_tips(itemDict):
    """给带自定义附魔的附魔书生成完整 customTips：附魔名 + 位置 + 效果介绍。
    没有自定义附魔时返回 None（保持原版附魔书提示）。"""
    if not isinstance(itemDict, dict):
        return None
    mods = _norm_pairs(itemDict.get("modEnchantData"), True)
    if not mods:
        return None
    natives = _norm_pairs(itemDict.get("enchantData"), False)
    lines = []
    for eid, lv in natives:
        name = NATIVE_ENCHANT_NAMES.get(int(eid), None)
        if name:
            lines.append(u"§7%s %s" % (name, roman_level(lv)))
    for mid, lv in mods:
        info = get_enchant_info(mid)
        if not info:
            continue
        color = ENCHANT_RANK_HEX.get(info.get("rank"), u"§7")
        lines.append(u"%s%s %s" % (color, info.get("name") or mid, roman_level(lv)))
        lines.append(u"§7%s" % (info.get("where") or u""))
        lines.append(u"§7%s" % (info.get("desc") or u""))
    if not lines:
        return None
    return u"\n".join(lines)


def apply_book_tips(itemDict):
    """给附魔书物品字典写入完整 customTips（附魔名 + 位置 + 介绍）。
    生成附魔书时就带上，避免必须移动/拿到手上后才刷新。"""
    tips = build_book_tips(itemDict)
    if tips is not None:
        itemDict["customTips"] = tips
    return itemDict


def build_weapon_tips():
    """自定义弓弩：固定介绍只有「武器」，附魔名交给 %enchanting% 只显示名字。"""
    return u"§9武器%enchanting%"
