# -*- coding: utf-8 -*-
"""使用原版附魔台时，自定义普通附魔给的等级低一点

监听 OnItemPutInEnchantingModelServerEvent：玩家把可附魔物品放到原版附魔台时，
把附魔台选项里属于自定义「普通」多级附魔的等级整体下调 1 级（最低 I 级）。
高级保护 / 荆棘 / 连锁采集 / 经验大丰收 / 力量 / 冲击 / 耐久 / 屠宰场。
"""
import mod.server.extraServerApi as serverApi

ServerSystem = serverApi.GetServerSystemCls()

# 自定义普通附魔里有多级的（单级的无法再降）
COMMON_MULTI_ENCHANTS = set((
    "quickdraw:bow_power",
    "quickdraw:bow_punch",
    "quickdraw:bow_unbreaking",
    "endure:advanced_protection",
    "endure:greater_thorns",
    "chainmine:chain_mining",
    "harvest:xp_harvest",
    "butchery:butchery",
))


def _LowerOption(option):
    if not isinstance(option, dict):
        return False
    modData = option.get("modEnchantData")
    if not modData:
        return False
    changed = False
    newData = []
    for entry in modData:
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            enchId = str(entry[0])
            try:
                lvl = int(entry[1])
            except (TypeError, ValueError):
                lvl = 1
            if enchId in COMMON_MULTI_ENCHANTS and lvl > 1:
                lvl -= 1
                changed = True
            newData.append(tuple([entry[0], lvl]) if isinstance(entry, tuple) else [entry[0], lvl])
        elif isinstance(entry, dict):
            enchId = str(entry.get("id") or entry.get("name") or entry.get("enchantId") or "")
            try:
                lvl = int(entry.get("level") or entry.get("lvl") or 1)
            except (TypeError, ValueError):
                lvl = 1
            item = dict(entry)
            if enchId in COMMON_MULTI_ENCHANTS and lvl > 1:
                lvl -= 1
                changed = True
            if "level" in item:
                item["level"] = lvl
            elif "lvl" in item:
                item["lvl"] = lvl
            newData.append(item)
        else:
            newData.append(entry)
    if changed:
        option["modEnchantData"] = newData
    return changed


class EnchantTuningServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(EnchantTuningServerSystem, self).__init__(namespace, systemName)
        print("===EnchantTuning=== 原版附魔台自定义附魔等级调整已加载")
        self.ListenForEvent(
            serverApi.GetEngineNamespace(),
            serverApi.GetEngineSystemName(),
            "OnItemPutInEnchantingModelServerEvent",
            self,
            self.OnPutItemInTable,
        )

    def OnPutItemInTable(self, args):
        if not isinstance(args, dict):
            return
        options = args.get("options")
        if not isinstance(options, (list, tuple)):
            return
        changed = False
        for option in options:
            if _LowerOption(option):
                changed = True
        if changed:
            args["change"] = True