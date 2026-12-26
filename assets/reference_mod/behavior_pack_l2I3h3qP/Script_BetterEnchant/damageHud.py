# -*- coding: utf-8 -*-
"""伤害数字 HUD

- 只有本地玩家打出的伤害才显示（服务端已经过滤过攻击者）
- 12 个 label 分 4 档颜色：白（<5）/ 黄（5-10）/ 橙（10-20）/ 红（>=20）
- 另 4 个金色 label 专门给暴击用（满蓄力射出的箭），字更大更醒目
- 出现时先放大再回到正常大小，然后向上飘同时淡出
"""
import random
import time

from mod.client.ui.screenNode import ScreenNode

SLOT_COUNT = 16
PER_TIER = 3
CRIT_BASE = 12          # 暴击专用槽位 d12..d15
CRIT_SLOTS = 4

LIFE = 0.85            # 一个数字活多久（秒）
RISE = 46.0            # 总共向上飘多少像素
POP_TIME = 0.1         # 弹出放大占用的时间
POP_SCALE = 1.45       # 弹出时的最大缩放
FADE_FROM = 0.55       # 生命走到这个比例后开始淡出
START_Y = -30.0        # 起始高度：比准星略高一点，往上飘不挡准星
SPREAD_X = 26.0        # 左右随机范围，避免同一次多段伤害完全重叠


def _TierOf(damage):
    if damage >= 20.0:
        return 3
    if damage >= 10.0:
        return 2
    if damage >= 5.0:
        return 1
    return 0


class DamageHudScreen(ScreenNode):
    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        # slot -> (文字, 起始时间, 起始 x)
        self.mActive = {}

    def Create(self):
        for i in range(SLOT_COUNT):
            self.SetVisible(self._Path(i), False)

    def _Path(self, slot):
        return "/dmgRoot/d%d" % slot

    def AddDamage(self, damage, crit=False):
        try:
            damage = float(damage)
        except (TypeError, ValueError):
            return
        if damage <= 0.0:
            return

        if crit:
            candidates = [CRIT_BASE + k for k in range(CRIT_SLOTS)]
        else:
            tier = _TierOf(damage)
            candidates = [tier * PER_TIER + k for k in range(PER_TIER)]

        now = time.time()
        slot = None
        for c in candidates:
            data = self.mActive.get(c)
            if data is None or now - data[1] > LIFE:
                slot = c
                break
        if slot is None:
            # 这一档全都在用：抢最早那个
            slot = min(candidates, key=lambda c: self.mActive[c][1])

        text = self._Format(damage)
        control = self.GetBaseUIControl(self._Path(slot))
        if control is None:
            return
        label = control.asLabel()
        if label is not None:
            try:
                label.SetText(text)
            except Exception:
                pass
        x0 = random.uniform(-SPREAD_X, SPREAD_X)
        try:
            control.SetPosition((x0, START_Y))
        except Exception:
            pass
        popScale = POP_SCALE + 0.25 if crit else POP_SCALE
        self._SetScale(control, popScale)
        self._SetAlpha(control, 1.0)
        self.SetVisible(self._Path(slot), True)
        self.mActive[slot] = (text, now, x0, popScale)

    def _Format(self, damage):
        if damage >= 10.0 or abs(damage - round(damage)) < 0.05:
            return u"%d" % int(round(damage))
        return u"%.1f" % damage

    def _SetAlpha(self, control, alpha):
        try:
            control.SetAlpha(float(alpha))
        except Exception:
            pass

    def _SetScale(self, control, scale):
        try:
            control.SetScale((scale, scale))
        except Exception:
            pass

    def Update(self):
        if not self.mActive:
            return
        now = time.time()
        for slot in list(self.mActive.keys()):
            text, start, x0, popScale = self.mActive[slot]
            age = now - start
            path = self._Path(slot)
            if age > LIFE:
                self.SetVisible(path, False)
                del self.mActive[slot]
                continue
            control = self.GetBaseUIControl(path)
            if control is None:
                continue

            ratio = age / LIFE
            # 先快后慢地往上飘
            y = START_Y - RISE * (ratio ** 0.7)
            try:
                control.SetPosition((x0, y))
            except Exception:
                pass

            # 弹出后回落到 1.0
            if age < POP_TIME:
                scale = popScale - (popScale - 1.0) * (age / POP_TIME)
                self._SetScale(control, scale)
            else:
                self._SetScale(control, 1.0)

            if ratio > FADE_FROM:
                alpha = 1.0 - (ratio - FADE_FROM) / (1.0 - FADE_FROM)
                self._SetAlpha(control, max(0.0, alpha))
