# -*- coding: utf-8 -*-
"""更好的附魔 —— Mod 入口

注册的服务端系统：
- WeaponServerSystem   弓 / 弩发射与 8 个武器系附魔
- AdvancedProtectionServerSystem  高级保护（必须早于名刀与伤害数字注册）
- MingdaoServerSystem  名刀司命
- EndureServerSystem   不可摧毁 / 易损
- NightVisionServerSystem  夜视
- ThornsServerSystem   高级荆棘
- DamageServerSystem   伤害数字 + 训练人偶

客户端系统：
- EnchantClientSystem  蓄力 / 松手上报、准星、伤害数字、charged 弩点击发射

注意：Mod 名 / 系统名必须和 enchantCommon.py 里的常量一字不差，
这里故意写死字符串，免得入口文件再去 import 包内模块（加载顺序上更稳）。
"""
from mod.common.mod import Mod
import mod.server.extraServerApi as serverApi
import mod.client.extraClientApi as clientApi

MOD_NAME = "Script_BetterEnchant"

CLIENT_SYSTEM_NAME = "EnchantClientSystem"
CLIENT_SYSTEM_PATH = "Script_BetterEnchant.enchantClientSystem.EnchantClientSystem"

PARTICLE_CLIENT_SYSTEM_NAME = "HetParticleClientSystem"
PARTICLE_CLIENT_SYSTEM_PATH = "Script_BetterEnchant.hetParticleClientSystem.HetParticleClientSystem"

HELD_RENDER_CLIENT_SYSTEM_NAME = "HeldRenderClientSystem"
HELD_RENDER_CLIENT_SYSTEM_PATH = "Script_BetterEnchant.heldRenderClientSystem.HeldRenderClientSystem"

CARNIVAL_CLIENT_SYSTEM_NAME = "CarnivalClientSystem"
CARNIVAL_CLIENT_SYSTEM_PATH = "Script_BetterEnchant.carnivalClientSystem.CarnivalClientSystem"

WEAPON_SERVER_SYSTEM_NAME = "WeaponServerSystem"
WEAPON_SERVER_SYSTEM_PATH = "Script_BetterEnchant.weaponServerSystem.WeaponServerSystem"
ADV_PROT_SERVER_SYSTEM_NAME = "AdvancedProtectionServerSystem"
ADV_PROT_SERVER_SYSTEM_PATH = "Script_BetterEnchant.advancedProtectionSystem.AdvancedProtectionServerSystem"
NIGHT_VISION_SERVER_SYSTEM_NAME = "NightVisionServerSystem"
NIGHT_VISION_SERVER_SYSTEM_PATH = "Script_BetterEnchant.nightVisionSystem.NightVisionServerSystem"
MINGDAO_SERVER_SYSTEM_NAME = "MingdaoServerSystem"
MINGDAO_SERVER_SYSTEM_PATH = "Script_BetterEnchant.mingdaoSystem.MingdaoServerSystem"
ENDURE_SERVER_SYSTEM_NAME = "EndureServerSystem"
ENDURE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.endureSystem.EndureServerSystem"
THORNS_SERVER_SYSTEM_NAME = "ThornsServerSystem"
THORNS_SERVER_SYSTEM_PATH = "Script_BetterEnchant.thornsSystem.ThornsServerSystem"
DAMAGE_SERVER_SYSTEM_NAME = "DamageServerSystem"
DAMAGE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.damageSystem.DamageServerSystem"
TABLE_SERVER_SYSTEM_NAME = "TableItemServerSystem"
TABLE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.tableItemServerSystem.TableItemServerSystem"
BEHEADING_SERVER_SYSTEM_NAME = "BeheadingServerSystem"
BEHEADING_SERVER_SYSTEM_PATH = "Script_BetterEnchant.beheadingSystem.BeheadingServerSystem"
POISON_SERVER_SYSTEM_NAME = "PoisonServerSystem"
POISON_SERVER_SYSTEM_PATH = "Script_BetterEnchant.poisonSystem.PoisonServerSystem"
PURIFY_SERVER_SYSTEM_NAME = "PurifyServerSystem"
PURIFY_SERVER_SYSTEM_PATH = "Script_BetterEnchant.purifySystem.PurifyServerSystem"
WEAKNESS_SERVER_SYSTEM_NAME = "WeaknessServerSystem"
WEAKNESS_SERVER_SYSTEM_PATH = "Script_BetterEnchant.weaknessSystem.WeaknessServerSystem"
BUTCHERY_SERVER_SYSTEM_NAME = "ButcheryServerSystem"
BUTCHERY_SERVER_SYSTEM_PATH = "Script_BetterEnchant.butcherySystem.ButcheryServerSystem"
LAVA_WALKER_SERVER_SYSTEM_NAME = "LavaWalkerServerSystem"
LAVA_WALKER_SERVER_SYSTEM_PATH = "Script_BetterEnchant.lavaWalkerSystem.LavaWalkerServerSystem"
DOUBLE_JUMP_SERVER_SYSTEM_NAME = "DoubleJumpServerSystem"
DOUBLE_JUMP_SERVER_SYSTEM_PATH = "Script_BetterEnchant.doubleJumpSystem.DoubleJumpServerSystem"
CHAIN_MINE_SERVER_SYSTEM_NAME = "ChainMineServerSystem"
CHAIN_MINE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.chainMineSystem.ChainMineServerSystem"
LUCKY_MINE_SERVER_SYSTEM_NAME = "LuckyMineServerSystem"
LUCKY_MINE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.luckyMineSystem.LuckyMineServerSystem"
XP_HARVEST_SERVER_SYSTEM_NAME = "XpHarvestServerSystem"
XP_HARVEST_SERVER_SYSTEM_PATH = "Script_BetterEnchant.xpHarvestSystem.XpHarvestServerSystem"
AUTO_SMELT_SERVER_SYSTEM_NAME = "AutoSmeltServerSystem"
AUTO_SMELT_SERVER_SYSTEM_PATH = "Script_BetterEnchant.autoSmeltSystem.AutoSmeltServerSystem"
WISDOM_SERVER_SYSTEM_NAME = "WisdomServerSystem"
WISDOM_SERVER_SYSTEM_PATH = "Script_BetterEnchant.wisdomSystem.WisdomServerSystem"
XP_BOOK_SERVER_SYSTEM_NAME = "XpBookServerSystem"
XP_BOOK_SERVER_SYSTEM_PATH = "Script_BetterEnchant.xpBookSystem.XpBookServerSystem"
CARNIVAL_SERVER_SYSTEM_NAME = "CarnivalNightServerSystem"
CARNIVAL_SERVER_SYSTEM_PATH = "Script_BetterEnchant.carnivalNightSystem.CarnivalNightServerSystem"
PASTURE_SERVER_SYSTEM_NAME = "PastureNightServerSystem"
PASTURE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.pastureNightSystem.PastureNightServerSystem"
HARVEST_NIGHT_SERVER_SYSTEM_NAME = "HarvestNightServerSystem"
HARVEST_NIGHT_SERVER_SYSTEM_PATH = "Script_BetterEnchant.harvestNightSystem.HarvestNightServerSystem"
UPGRADE_KEEP_ENCHANT_SERVER_SYSTEM_NAME = "UpgradeKeepEnchantServerSystem"
UPGRADE_KEEP_ENCHANT_SERVER_SYSTEM_PATH = "Script_BetterEnchant.upgradeKeepEnchantSystem.UpgradeKeepEnchantServerSystem"
DISPOSABLE_SERVER_SYSTEM_NAME = "DisposableTridentServerSystem"
DISPOSABLE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.disposableTridentSystem.DisposableTridentServerSystem"
THUNDER_SERVER_SYSTEM_NAME = "ThunderTridentServerSystem"
THUNDER_SERVER_SYSTEM_PATH = "Script_BetterEnchant.thunderTridentSystem.ThunderTridentServerSystem"
PAIN_MASK_SERVER_SYSTEM_NAME = "PainMaskServerSystem"
PAIN_MASK_SERVER_SYSTEM_PATH = "Script_BetterEnchant.painMaskSystem.PainMaskServerSystem"
ENCHANT_TIPS_SERVER_SYSTEM_NAME = "EnchantTipsServerSystem"
ENCHANT_TIPS_SERVER_SYSTEM_PATH = "Script_BetterEnchant.enchantTipsSystem.EnchantTipsServerSystem"
GUIDE_SERVER_SYSTEM_NAME = "EnchantGuideServerSystem"
GUIDE_SERVER_SYSTEM_PATH = "Script_BetterEnchant.enchantGuideServerSystem.EnchantGuideServerSystem"
ENRICH_SERVER_SYSTEM_NAME = "EnrichmentServerSystem"
ENRICH_SERVER_SYSTEM_PATH = "Script_BetterEnchant.enrichmentSystem.EnrichmentServerSystem"
TUNING_SERVER_SYSTEM_NAME = "EnchantTuningServerSystem"
TUNING_SERVER_SYSTEM_PATH = "Script_BetterEnchant.enchantTuningSystem.EnchantTuningServerSystem"

GUIDE_CLIENT_SYSTEM_NAME = "EnchantGuideClientSystem"
GUIDE_CLIENT_SYSTEM_PATH = "Script_BetterEnchant.enchantGuideClientSystem.EnchantGuideClientSystem"


@Mod.Binding(name=MOD_NAME, version="0.0.1")
class BetterEnchantModMain(object):

    def __init__(self):
        pass

    @Mod.InitServer()
    def OnServerInit(self):
        print("===Enchant=== modMain InitServer 被调用")
        serverApi.RegisterSystem(MOD_NAME, WEAPON_SERVER_SYSTEM_NAME, WEAPON_SERVER_SYSTEM_PATH)
        # 高级保护要排在名刀司命和伤害数字前面：先减伤，再判断锁血与显示伤害
        serverApi.RegisterSystem(MOD_NAME, ADV_PROT_SERVER_SYSTEM_NAME, ADV_PROT_SERVER_SYSTEM_PATH)
        # 软弱无力接在高级保护之后、名刀司命与伤害数字之前：对最终伤害减半
        serverApi.RegisterSystem(MOD_NAME, WEAKNESS_SERVER_SYSTEM_NAME, WEAKNESS_SERVER_SYSTEM_PATH)
        # 屠宰场接在软弱无力之后：只对动物增伤，击杀动物补发额外经验
        serverApi.RegisterSystem(MOD_NAME, BUTCHERY_SERVER_SYSTEM_NAME, BUTCHERY_SERVER_SYSTEM_PATH)
        # 落雷接在软弱无力之后、净化/名刀司命与伤害数字之前：雨天/雷雨天把三叉戟伤害 ×1.5
        serverApi.RegisterSystem(MOD_NAME, THUNDER_SERVER_SYSTEM_NAME, THUNDER_SERVER_SYSTEM_PATH)
        # 痛苦面具接在落雷之后：按最终受伤数值向周围生物扩散等量伤害
        serverApi.RegisterSystem(MOD_NAME, PAIN_MASK_SERVER_SYSTEM_NAME, PAIN_MASK_SERVER_SYSTEM_PATH)
        # 附魔书 / 自定义武器 tooltip：只改 customTips，不改其他物品数据
        serverApi.RegisterSystem(MOD_NAME, ENCHANT_TIPS_SERVER_SYSTEM_NAME, ENCHANT_TIPS_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, PURIFY_SERVER_SYSTEM_NAME, PURIFY_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, MINGDAO_SERVER_SYSTEM_NAME, MINGDAO_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, ENDURE_SERVER_SYSTEM_NAME, ENDURE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, NIGHT_VISION_SERVER_SYSTEM_NAME, NIGHT_VISION_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, THORNS_SERVER_SYSTEM_NAME, THORNS_SERVER_SYSTEM_PATH)
        # 一次性用品？要在高级保护/软弱无力之后、伤害数字之前：
        # 它负责把范围真实伤害强制校正为 30，再交给伤害数字显示
        serverApi.RegisterSystem(MOD_NAME, DISPOSABLE_SERVER_SYSTEM_NAME, DISPOSABLE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, DAMAGE_SERVER_SYSTEM_NAME, DAMAGE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, TABLE_SERVER_SYSTEM_NAME, TABLE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, BEHEADING_SERVER_SYSTEM_NAME, BEHEADING_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, POISON_SERVER_SYSTEM_NAME, POISON_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, LAVA_WALKER_SERVER_SYSTEM_NAME, LAVA_WALKER_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, DOUBLE_JUMP_SERVER_SYSTEM_NAME, DOUBLE_JUMP_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, CHAIN_MINE_SERVER_SYSTEM_NAME, CHAIN_MINE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, LUCKY_MINE_SERVER_SYSTEM_NAME, LUCKY_MINE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, XP_HARVEST_SERVER_SYSTEM_NAME, XP_HARVEST_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, AUTO_SMELT_SERVER_SYSTEM_NAME, AUTO_SMELT_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, WISDOM_SERVER_SYSTEM_NAME, WISDOM_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, XP_BOOK_SERVER_SYSTEM_NAME, XP_BOOK_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, CARNIVAL_SERVER_SYSTEM_NAME, CARNIVAL_SERVER_SYSTEM_PATH)
        # 畜牧业之夜与丰收夜：与狂欢之夜各自独立判定，可同一晚同时触发
        serverApi.RegisterSystem(MOD_NAME, PASTURE_SERVER_SYSTEM_NAME, PASTURE_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, HARVEST_NIGHT_SERVER_SYSTEM_NAME, HARVEST_NIGHT_SERVER_SYSTEM_PATH)
        serverApi.RegisterSystem(MOD_NAME, UPGRADE_KEEP_ENCHANT_SERVER_SYSTEM_NAME, UPGRADE_KEEP_ENCHANT_SERVER_SYSTEM_PATH)
        # 富营养化：锄头右键泥土/草方块锄成耕地并记录坐标
        serverApi.RegisterSystem(MOD_NAME, ENRICH_SERVER_SYSTEM_NAME, ENRICH_SERVER_SYSTEM_PATH)
        # 原版附魔台：自定义普通附魔等级下调
        serverApi.RegisterSystem(MOD_NAME, TUNING_SERVER_SYSTEM_NAME, TUNING_SERVER_SYSTEM_PATH)
        # 《更多的附魔》图鉴书：首次进世界发书 + 右键通知客户端打开界面
        serverApi.RegisterSystem(MOD_NAME, GUIDE_SERVER_SYSTEM_NAME, GUIDE_SERVER_SYSTEM_PATH)

    @Mod.DestroyServer()
    def OnServerDestroy(self):
        pass

    @Mod.InitClient()
    def OnClientInit(self):
        print("===Enchant=== modMain InitClient 被调用")
        clientApi.RegisterSystem(MOD_NAME, CLIENT_SYSTEM_NAME, CLIENT_SYSTEM_PATH)
        clientApi.RegisterSystem(MOD_NAME, PARTICLE_CLIENT_SYSTEM_NAME, PARTICLE_CLIENT_SYSTEM_PATH)
        clientApi.RegisterSystem(MOD_NAME, HELD_RENDER_CLIENT_SYSTEM_NAME, HELD_RENDER_CLIENT_SYSTEM_PATH)
        clientApi.RegisterSystem(MOD_NAME, CARNIVAL_CLIENT_SYSTEM_NAME, CARNIVAL_CLIENT_SYSTEM_PATH)
        # 《更多的附魔》图鉴书界面：注册主界面 / 详情界面并响应打开事件
        clientApi.RegisterSystem(MOD_NAME, GUIDE_CLIENT_SYSTEM_NAME, GUIDE_CLIENT_SYSTEM_PATH)

    @Mod.DestroyClient()
    def OnClientDestroy(self):
        pass
