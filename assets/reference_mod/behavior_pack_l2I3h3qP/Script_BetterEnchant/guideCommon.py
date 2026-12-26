# -*- coding: utf-8 -*-
"""更好的附魔 —— 图鉴数据、物品与 UI 常量。

界面分四页：附魔图鉴、武器图鉴、道具图鉴、玩法指南。
所有页面共用本文件的数据，改内容只改这里。
"""
try:
    from Script_BetterEnchant import enchantCommon as common
except Exception:
    try:
        import enchantCommon as common
    except Exception:
        common = None

MOD_NAME = "Script_BetterEnchant"
SERVER_SYSTEM_NAME = "EnchantGuideServerSystem"
CLIENT_SYSTEM_NAME = "EnchantGuideClientSystem"

GUIDE_ITEM = "mymod:enchant_guide_book"
GUIDE_ITEM_NAME = u"更好的附魔"

BOOK_UI_KEY = "enchantGuideBook"
BOOK_UI_CLS = "Script_BetterEnchant.enchantGuideBookScreen.EnchantGuideBookScreen"
BOOK_UI_DEF = "enchantGuideBook.main"

DETAIL_UI_KEY = "enchantGuideDetail"
DETAIL_UI_CLS = "Script_BetterEnchant.enchantGuideDetailScreen.EnchantGuideDetailScreen"
DETAIL_UI_DEF = "enchantGuideDetail.main"

OPEN_EVENT = "OpenEnchantGuideClientEvent"

CHAPTER_COUNT = 4
ENCHANT_SLOT_COUNT = 29
WEAPON_SLOT_COUNT = 9
ITEM_SLOT_COUNT = 5
GUIDE_SLOT_COUNT = 6

RANK_COLOR = {
    "treasure": (1.0, 0.84, 0.42, 1.0),
    "common": (1.0, 1.0, 1.0, 1.0),
    "curse": (1.0, 0.38, 0.36, 1.0),
}
RANK_NAME = {
    "treasure": u"宝藏",
    "common": u"普通",
    "curse": u"诅咒",
}

# ----------------------------------------------------------------------
# 附魔图鉴（名称 / 等级 / 位置 来自 enchantCommon，补齐短介绍和详细说明）
# ----------------------------------------------------------------------
_ENCHANT_SHORT = {
    "quickdraw:quick_draw": u"满蓄力时间大幅减少",
    "quickdraw:arrow_rain": u"50% 概率分裂散箭",
    "quickdraw:infinity": u"不消耗箭矢",
    "quickdraw:bow_power": u"弓和弩都可以附魔",
    "quickdraw:bow_punch": u"箭矢额外击退",
    "quickdraw:bow_flame": u"点燃目标 5 秒",
    "quickdraw:bow_unbreaking": u"概率不掉耐久",
    "quickdraw:burst": u"50% 触发・0.05s 连射",
    "mingdao:last_stand": u"致命伤锁血・无敌・60s 冷却",
    "endure:indestructible": u"耐久耗尽不销毁，自动卸下",
    "endure:brittle": u"装备耐久损耗翻倍",
    "weakness:weakness": u"武器伤害减半",
    "endure:greater_thorns": u"概率反弹 2/4/6 伤害",
    "endure:advanced_protection": u"更高的减伤",
    "endure:night_vision": u"获得夜视效果",
    "purify:purify": u"减少负面效果时间",
    "beheading:beheading": u"击杀概率掉落头颅",
    "chainmine:chain_mining": u"连锁采集矿石 / 原木",
    "luckymine:lucky_mine": u"矿石概率不会消失",
    "autosmelt:auto_smelt": u"按熔炉配方自动冶炼",
    "harvest:xp_harvest": u"挖矿经验 +20%x",
    "venom:venom": u"命中附加 5 秒中毒",
    "butchery:butchery": u"对动物增伤・击杀动物多经验",
    "lavawalker:lava_walker": u"脚边岩浆变岩浆块・免伤",
    "doublejump:double_jump": u"空中可以再跳一次",
    "wisdom:wisdom": u"击杀经验增加",
    "disposable:disposable": u"范围 30 伤害・留下附魔书",
    "thunder:thunder_strike": u"召唤落雷・雨天伤害 ×1.5",
    "painmask:pain_mask": u"周围 5 格同伤",
    "enrich:enrichment": u"右键土方块 / 草方块锄成营养耕地",
}

_ENCHANT_DETAIL = {
    "quickdraw:quick_draw": u"拉弓满蓄力所需时间减少 30% / 50% / 90%。\n只降低满蓄力门槛，不改变箭矢最大伤害。",
    "quickdraw:arrow_rain": u"每支射出的箭有 50% 概率额外分裂出x支散箭。",
    "quickdraw:infinity": u"弓、弩射击不消耗箭矢；背包里仍需至少保留 1 支箭。\n与「无限」冲突。",
    "quickdraw:bow_power": u"提高箭矢伤害：I 级 ×1.25，II 级 ×1.5，III 级 ×1.75，IV 级 ×2.0，V 级 ×2.25。\n弓、弩均可附魔。",
    "quickdraw:bow_punch": u"箭矢命中时产生额外击退，等级越高击退越强。",
    "quickdraw:bow_flame": u"箭矢命中目标后点燃目标 5 秒。",
    "quickdraw:bow_unbreaking": u"每级有 lv/(lv+1) 概率本次射击不掉耐久：\nI 级 50%，II 级约 66.7%，III 级 75%。",
    "quickdraw:burst": u"弩射击有 50% 概率触发连发，之后每 0.05 秒追加射出一支，共追加x支。",
    "mingdao:last_stand": u"受到致命伤害时锁血到 1 点并进入无敌。\n每个部位无敌时长为 0.5 + 0.5x 秒，四件同时触发可叠加。\n每个部位独立冷却 60 秒，死亡后重置。",
    "endure:indestructible": u"装备耐久耗尽时不会销毁，自动卸下并放回背包。",
    "endure:brittle": u"装备耐久损耗翻倍。\n属于诅咒附魔。",
    "weakness:weakness": u"手持带有该附魔的剑、弓、斧、锄、弩时，造成的伤害减半。\n属于诅咒附魔。",
    "endure:greater_thorns": u"受到攻击时，有 15%x 概率反弹 2x 点伤害：\nI 级 2 点，II 级 4 点，III 级 6 点。",
    "endure:advanced_protection": u"单件提供 4.0 / 4.8 / 5.6 点保护系数，四件叠加最高 90% 减伤：\n与「保护」冲突。",
    "endure:night_vision": u"戴在头上时持续获得夜视效果",
    "purify:purify": u"每级减少 20% 负面效果时间，四件装备等级相加。\n达到 100% 时免疫负面效果；超过 100% 的部分按每 10% 延长正面效果时间 10%。",
    "beheading:beheading": u"击杀生物有 25% + 5%x 概率掉落对应头颅。\n与「抢夺」冲突；斧和三叉戟可附魔。",
    "chainmine:chain_mining": u"镐连锁矿石、斧连锁原木；总计连锁 2 + 2x 块（含亲手挖掉的那块）。",
    "luckymine:lucky_mine": u"挖矿有 10% 概率触发；触发后 5 秒内，只有触发时的那块矿石被挖掉立刻原地重生。\n与「连锁采集」「精准采集」「经验大丰收」冲突。",
    "autosmelt:auto_smelt": u"镐挖矿物 / 石头时按熔炉配方自动冶炼；斧砍原木 / 木头时烧成木炭。",
    "harvest:xp_harvest": u"用镐挖掉会掉落经验的矿石时，额外获得基础经验 × 20%x：\nI 级 +20%，II 级 +40%，III 级 +60%。\n对煤、钻石、绿宝石、青金石、红石、下界石英、下界金矿和刷怪笼生效；带精准采集时不生效。\n与「幸运一直挖」冲突。",
    "venom:venom": u"剑或斧命中目标时，给目标附加 5 秒中毒 I。",
    "butchery:butchery": u"剑或斧近战攻击动物时，伤害 +30%x：\nI 级 +30%，II 级 +60%，III 级 +90%。\n击杀动物额外获得基础经验 × 40%x 的经验球。\n只对猪、牛、羊、鸡、马、狗、猫等动物生效；玩家、村民、傀儡、敌对生物和骷髅马 / 僵尸马不生效。",
    "lavawalker:lava_walker": u"可在岩浆上行走\n并免疫岩浆块伤害。",
    "doublejump:double_jump": u"穿靴子时可以在空中再跳一次。",
    "wisdom:wisdom": u"击杀生物获得的经验增加 20% + 10%x：\nI 级 30%，II 级 40%，III 级 50%。\n近战和弓箭击杀均生效。",
    "disposable:disposable": u"投出的三叉戟命中或落地时，对附近 3×3 范围造成 30 点无视护甲伤害，\n随后三叉戟消失并留下一本带全部附魔的附魔书。\n与「激流」冲突。",
    "thunder:thunder_strike": u"投出的三叉戟命中或落地会召唤落雷，非雷雨天也能触发。\n处于雨天或雷雨天时，三叉戟的伤害 ×1.5。\n与原版「引雷」冲突。",
    "painmask:pain_mask": u"佩戴者受到伤害时，周围 5 格内所有其他生物都会受到等量伤害。",
    "enrich:enrichment": u"手持带该附魔的锄头右键泥土或草方块，锄成一块营养耕地（外观与普通耕地一致）。\n营养耕地上种植的作物成熟收获时，会额外产出一个小经验球；耕地被踩成泥土或毁坏后效果失效。",
}


def _build_enchants():
    out = []
    source = getattr(common, "ENCHANTS", None) or []
    for item in source:
        enchId = item.get("id", "")
        row = dict(item)
        row["short"] = _ENCHANT_SHORT.get(enchId, item.get("desc", u""))
        row["desc"] = _ENCHANT_DETAIL.get(enchId, item.get("desc", u""))
        out.append(row)
    return out


ENCHANTS = _build_enchants()

# 附魔图鉴按装备部位分类：同一条附魔会在多个部位重复出现，方便玩家按部位查看
_ENCHANT_BY_ID = dict((e.get("id"), e) for e in ENCHANTS)
ENCHANT_CATEGORY_SPECS = [
    (u"弓", [
        "quickdraw:quick_draw", "quickdraw:arrow_rain", "quickdraw:infinity",
        "quickdraw:bow_power", "quickdraw:bow_punch", "quickdraw:bow_flame",
        "quickdraw:bow_unbreaking", "endure:brittle", "weakness:weakness", "wisdom:wisdom",
    ]),
    (u"弩", [
        "quickdraw:infinity", "quickdraw:bow_power", "quickdraw:bow_punch",
        "quickdraw:bow_flame", "quickdraw:bow_unbreaking", "quickdraw:burst",
        "endure:brittle", "weakness:weakness",
    ]),
    (u"剑", [
        "endure:brittle", "weakness:weakness", "venom:venom",
        "butchery:butchery", "wisdom:wisdom",
    ]),
    (u"斧", [
        "endure:brittle", "weakness:weakness", "beheading:beheading",
        "chainmine:chain_mining", "autosmelt:auto_smelt", "venom:venom",
        "butchery:butchery", "wisdom:wisdom",
    ]),
    (u"镐", [
        "endure:brittle", "chainmine:chain_mining", "luckymine:lucky_mine",
        "autosmelt:auto_smelt", "harvest:xp_harvest",
    ]),
    (u"锄", [
        "enrich:enrichment", "endure:brittle", "weakness:weakness",
    ]),
    (u"三叉戟", [
        "endure:brittle", "beheading:beheading", "disposable:disposable",
        "thunder:thunder_strike",
    ]),
    (u"盔甲通用（头/胸/腿/靴）", [
        "mingdao:last_stand", "endure:indestructible", "endure:brittle",
        "endure:greater_thorns", "endure:advanced_protection", "purify:purify",
    ]),
    (u"头盔（含盔甲通用）", [
        "mingdao:last_stand", "endure:indestructible", "endure:brittle",
        "endure:greater_thorns", "endure:advanced_protection", "endure:night_vision",
        "purify:purify", "painmask:pain_mask",
    ]),
    (u"靴子（含盔甲通用）", [
        "mingdao:last_stand", "endure:indestructible", "endure:brittle",
        "endure:greater_thorns", "endure:advanced_protection", "purify:purify",
        "lavawalker:lava_walker", "doublejump:double_jump",
    ]),
]

ENCHANT_CATEGORIES = []
ENCHANT_CARDS = []
for _cat_title, _cat_ids in ENCHANT_CATEGORY_SPECS:
    _cat_enchants = []
    for _eid in _cat_ids:
        _e = _ENCHANT_BY_ID.get(_eid)
        if _e is not None:
            _cat_enchants.append(_e)
            ENCHANT_CARDS.append(_e)
    ENCHANT_CATEGORIES.append({"title": _cat_title, "enchants": _cat_enchants})

ENCHANT_CARD_COUNT = len(ENCHANT_CARDS)


# ----------------------------------------------------------------------
# 武器图鉴
# ----------------------------------------------------------------------
def _ring_recipe(base, material):
    grid = []
    for i in range(9):
        grid.append(base if i == 4 else material)
    return grid


def _table_recipe():
    grid = []
    for i in range(9):
        if i == 4:
            grid.append("minecraft:enchanting_table")
        elif i in (0, 2, 6, 8):
            grid.append("minecraft:amethyst_block")
        else:
            grid.append("minecraft:crying_obsidian")
    return grid


def _triple_bow_recipe():
    grid = [None] * 9
    for i in (1, 3, 5, 7):
        grid[i] = "minecraft:ghast_tear"
    grid[0] = "minecraft:zombie_head"
    grid[2] = "minecraft:skeleton_skull"
    grid[6] = "minecraft:wither_skeleton_skull"
    grid[8] = "mymod:lightning_creeper_model"
    grid[4] = "minecraft:bow"
    return grid


def _xp_book_recipe():
    grid = [None] * 9
    for i in (1, 3, 5, 7):
        grid[i] = "minecraft:ender_pearl"
    grid[4] = "minecraft:book"
    return grid


WEAPONS = [
    {
        "id": "triple_bow:bow", "name": u"三发弓", "rank": "treasure",
        "summary": u"一次三箭・消耗三箭",
        "desc": u"一次拉弓射出 3 支箭，并消耗 3 支箭。",
        "recipeText": u"工作台：中间弓，上下左右恶魂之泪，四个角分别是僵尸模型、骷髅模型、凋零骷髅模型、闪电苦力怕模型",
        "recipeGrid": _triple_bow_recipe(),
    },
    {
        "id": "metal_bow:iron_bow", "name": u"铁弓", "rank": "common",
        "summary": u"伤害 +1・耐久 384・满蓄力 1.0 秒",
        "desc": u"伤害比原版弓 +1；耐久 384；满蓄力 1.0 秒。\n升级后可把附魔带到金弓。",
        "recipeText": u"工作台：8 个铁锭围住原版弓",
        "recipeGrid": _ring_recipe("minecraft:bow", "minecraft:iron_ingot"),
    },
    {
        "id": "metal_bow:gold_bow", "name": u"金弓", "rank": "common",
        "summary": u"伤害 +1・耐久 192・满蓄力 0.5 秒",
        "desc": u"伤害与铁弓相同（+1）；耐久 192（铁弓的一半）；\n满蓄力 0.5 秒（10 tick）。",
        "recipeText": u"工作台：8 个金锭围住铁弓",
        "recipeGrid": _ring_recipe("metal_bow:iron_bow", "minecraft:gold_ingot"),
    },
    {
        "id": "metal_bow:diamond_bow", "name": u"钻石弓", "rank": "common",
        "summary": u"伤害 +2・耐久 768・满蓄力 1.0 秒",
        "desc": u"伤害比铁弓 +1（比原版 +2）；耐久 768；满蓄力 1.0 秒。",
        "recipeText": u"工作台：8 颗钻石围住金弓",
        "recipeGrid": _ring_recipe("metal_bow:gold_bow", "minecraft:diamond"),
    },
    {
        "id": "metal_bow:obsidian_bow", "name": u"黑曜石弓", "rank": "common",
        "summary": u"伤害 +2.5・耐久 1024・满蓄力 1.0 秒",
        "desc": u"伤害比钻石弓 +0.5（比原版 +2.5）；耐久 1024；满蓄力 1.0 秒。\n进阶链：弓 → 铁弓 → 金弓 → 钻石弓 → 黑曜石弓。",
        "recipeText": u"工作台：8 块黑曜石围住钻石弓",
        "recipeGrid": _ring_recipe("metal_bow:diamond_bow", "minecraft:obsidian"),
    },
    {
        "id": "metal_crossbow:iron_crossbow", "name": u"铁弩", "rank": "common",
        "summary": u"伤害 +1・耐久 512・拉满 1.25 秒",
        "desc": u"伤害比原版弩 +1；耐久 512；拉满 1.25 秒。\n拉满上弦后再点一下发射。",
        "recipeText": u"工作台：8 个铁锭围住原版弩",
        "recipeGrid": _ring_recipe("minecraft:crossbow", "minecraft:iron_ingot"),
    },
    {
        "id": "metal_crossbow:gold_crossbow", "name": u"金弩", "rank": "common",
        "summary": u"伤害 +1・耐久 256・拉满 0.65 秒",
        "desc": u"伤害与铁弩相同；耐久 256；\n拉满 0.65 秒（13 tick）。",
        "recipeText": u"工作台：8 个金锭围住铁弩",
        "recipeGrid": _ring_recipe("metal_crossbow:iron_crossbow", "minecraft:gold_ingot"),
    },
    {
        "id": "metal_crossbow:diamond_crossbow", "name": u"钻石弩", "rank": "common",
        "summary": u"伤害 +2・耐久 896・拉满 1.25 秒",
        "desc": u"伤害比铁弩 +1；耐久 896；拉满 1.25 秒。",
        "recipeText": u"工作台：8 颗钻石围住金弩",
        "recipeGrid": _ring_recipe("metal_crossbow:gold_crossbow", "minecraft:diamond"),
    },
    {
        "id": "metal_crossbow:netherite_crossbow", "name": u"下界合金弩", "rank": "common",
        "summary": u"伤害 +2.5・耐久 1152・拉满 1.25 秒",
        "desc": u"伤害比钻石弩 +0.5（比原版 +2.5）；耐久 1152；拉满 1.25 秒。\n进阶链：弩 → 铁弩 → 金弩 → 钻石弩 → 下界合金弩。",
        "recipeText": u"工作台：8 个下界合金锭围住钻石弩",
        "recipeGrid": _ring_recipe("metal_crossbow:diamond_crossbow", "minecraft:netherite_ingot"),
    },
]

# ----------------------------------------------------------------------
# 道具图鉴
# ----------------------------------------------------------------------
ITEMS = [
    {
        "id": "mymod:high_enchanting_table", "name": u"高阶附魔台", "rank": "treasure",
        "summary": u"放上物品，用打火石开始 2 秒附魔",
        "desc": u"右键放上物品、空手右键取回；用打火石点击开始附魔。\n附魔耗时 2 秒，期间不能取回；周围有效书架越多，附魔等级越高。\n基础 5% 出宝藏附魔，每多 1 个书架 +0.5%。\n每次附魔有 10% 概率附出诅咒附魔。\n消耗经验点而非等级：满级附魔台约消耗 485 点经验，相当于让 30 级玩家降到 25 级；台子等级越低消耗越少。经验不足会提示「经验不够」。\n普通的书也可以放入，随机附魔且不会出现冲突附魔。",
        "recipeText": u"工作台：四角紫水晶、四边哭泣黑曜石、中间附魔台",
        "recipeGrid": _table_recipe(),
    },
    {
        "id": "minecraft:enchanted_book", "name": u"附魔书", "rank": "treasure",
        "summary": u"开箱 / 试炼宝库 / 狂欢夜 / 附魔台获得",
        "desc": u"获取途径：探索世界箱子、试炼密室的宝库、狂欢之夜击杀精英怪、\n高阶附魔台附魔（普通的书也可）。\n图书管理员处也可交易获得全部附魔书。",
        "recipeText": u"",
        "recipeGrid": None,
    },
    {
        "id": "xpbook:experience_book", "name": u"经验书", "rank": "common",
        "summary": u"最多存储 30 级经验",
        "desc": u"潜行 + 右键：存入经验（不足 30 级时全部存入）。\n直接右键：取出全部经验，进度归零。最多存储 30 级。",
        "recipeText": u"工作台：中间 1 本书，上下左右各 1 枚末影珍珠",
        "recipeGrid": _xp_book_recipe(),
    },
    {
        "id": "mymod:lightning_creeper_model", "name": u"闪电苦力怕模型", "rank": "treasure",
        "summary": u"击杀闪电苦力怕 10% 掉落",
        "desc": u"击杀闪电苦力怕有 10% 概率掉落；用带斩首的武器击杀时必掉。",
        "recipeText": u"",
        "recipeGrid": None,
    },
    {
        "id": "mymod:enchant_guide_book", "name": u"更好的附魔", "rank": "treasure",
        "summary": u"右键打开本模组的附魔图鉴",
        "desc": u"本模组的介绍书。",
        "recipeText": u"合成方式：1 本书（无序合成）",
        "recipeGrid": None,
    },
]

# ----------------------------------------------------------------------
# 玩法指南
# ----------------------------------------------------------------------
GUIDE_SECTIONS = [
    {
        "title": u"一、经验获取途径？",
        "color": (1.0, 0.88, 0.55, 1.0),
        "body": u"・挖矿：带「经验大丰收」，矿石经验 +20%x\n・击杀：带「聪慧」，击杀经验 +30% / 40% / 50%\n・狂欢之夜：普通怪经验 ×1.5，精英怪 ×3\n・丰收之夜：收获成熟作物，掉落经验球\n・畜牧业之夜：繁殖爆发后，用「屠宰场」集中收割",
    },
    {
        "title": u"畜牧业之夜・屠宰者的盛宴",
        "color": (0.56, 0.88, 0.60, 1.0),
        "body": u"・周围 100 格内：繁殖冷却与幼年成长全部 100% 减免\n・每种动物出生满 30 只幼年体后，恢复正常速度\n・联动「屠宰场」：对动物伤害 +30%x，\n  击杀额外经验 +40%x —— 刷满一群再下刀！",
    },
    {
        "title": u"丰收之夜・种田人的宝库",
        "color": (1.0, 0.76, 0.42, 1.0),
        "body": u"・收获成熟作物掉落经验球，每种作物有限制呦，建议种植多种作物\n・甜浆果、洞穴藤蔓也能右键采收",
    },
    {
        "title": u"狂欢之夜・精英猎杀时刻",
        "color": (0.88, 0.62, 1.0, 1.0),
        "body": u"处于狂欢之夜，怪物掉落经验更多，\n同时击杀精英怪必定掉落一本宝藏附魔书\n和普通附魔书",
    },
    {
        "title": u"二、附魔书获取途径？",
        "color": (0.58, 0.80, 1.0, 1.0),
        "body": u"・开箱子：各处宝箱会刷出附魔书\n・狂欢之夜：击杀精英怪必掉，宝藏书必出 1 本\n・高阶附魔台：书架越多附魔等级越高、越易出宝藏\n・图书管理员：所有附魔书都能交易获得",
    },
    {
        "title": u"三、附魔联动・一加一大于二",
        "color": (0.58, 0.88, 0.90, 1.0),
        "body": u"・畜牧夜 × 屠宰场 × 聪慧：刷满动物集中屠宰，经验存起来\n・连锁采集 × 自动冶炼：连锁矿石 / 原木一起自动烧成成品\n・经验大丰收 × 聪慧 × 夜晚活动：经验收益层层叠加\n・弓：快速射击 + 万箭齐发 + 力量 + 无限 + 连发\n・盔甲：强化保护 + 名刀 + 不灭 + 荆棘 + 净化\n・各种花式搭配等你来探索",
    },
]

CHAPTERS = [
    {"name": u"附魔图鉴", "sub": u"宝藏 / 普通 / 诅咒", "kind": "enchant"},
    {"name": u"武器图鉴", "sub": u"弓与弩 · 五阶进阶", "kind": "weapon"},
    {"name": u"道具图鉴", "sub": u"祭坛 · 附魔书 · 特殊物品", "kind": "item"},
    {"name": u"玩法指南", "sub": u"经验 · 附魔书 · 联动", "kind": "guide"},
]


def get_enchant(index):
    if 0 <= index < len(ENCHANTS):
        return ENCHANTS[index]
    return None


def get_enchant_card(index):
    if 0 <= index < len(ENCHANT_CARDS):
        return ENCHANT_CARDS[index]
    return None


def get_weapon(index):
    if 0 <= index < len(WEAPONS):
        return WEAPONS[index]
    return None


def get_item(index):
    if 0 <= index < len(ITEMS):
        return ITEMS[index]
    return None