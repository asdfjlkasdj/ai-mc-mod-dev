# -*- coding: utf-8 -*-
"""狂欢之夜 / 畜牧业之夜 / 丰收夜 —— 屏幕上方标题 HUD

- 由服务端事件触发，三种夜晚可以同一晚同时触发
- 多条标题进入队列后，按「狂欢之夜 -> 畜牧业之夜 -> 丰收夜」顺序依次播放，
  每条显示 3 秒，绝不重叠
- 狂欢之夜保留左右抖动；畜牧业之夜 / 丰收夜只滑入、轻微浮动、淡出，不抖动
- carnivalRoot 始终可见（只作为定位容器），真正显示/隐藏的是各个横幅子节点，
  这样 ScreenNode.Update 不会因为整个界面被隐藏而停掉，后续每次触发都能再次播放
"""
import math
import time

from mod.client.ui.screenNode import ScreenNode

ROOT_PATH = "/carnivalRoot"
BANNER_PATHS = {
    "carnival": "/carnivalRoot/banner",
    "pasture": "/carnivalRoot/pastureBanner",
    "harvest": "/carnivalRoot/harvestBanner",
}
BANNER_ORDER = {"carnival": 0, "pasture": 1, "harvest": 2}
ALL_BANNERS = (
    BANNER_PATHS["carnival"],
    BANNER_PATHS["pasture"],
    BANNER_PATHS["harvest"],
)
TIP_PATH = "/carnivalRoot/sleepTip"
TIP_SECONDS = 2.4
BASE_Y = 0.0            # 以屏幕正中心为基准（x/y 表示横幅中心点）
BANNER_W = 280.0        # 与 carnival_hud.json 中 banner 的 size 一致
BANNER_H = 75.0

INTRO = 0.30
OUTRO = 0.45
SHAKE_TIME = 0.62       # 滑入后抖动时长（仅狂欢之夜）
SHAKE_AMP = 10.0        # 横向抖动最大像素
SHAKE_FREQ = 42.0       # 抖动角频率，约 4 下
FLOAT_AMP = 1.6
FLOAT_SPEED = 3.2
BATCH_HOLD = 0.5        # 同一晚多个事件同时到达时，稍等一下收集齐再按顺序播


class CarnivalHudScreen(ScreenNode):
    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.mStart = 0.0
        self.mLife = 3.0
        self.mShowing = False
        self.mKind = "carnival"
        self.mPath = BANNER_PATHS["carnival"]
        self.mQueue = []            # [(kind, seconds)]
        self.mBatchUntil = 0.0
        self.mTipUntil = 0.0

    def Create(self):
        for path in ALL_BANNERS:
            self._SetVisible(path, False)
            self._SetPose(path, 0.0, BASE_Y, 1.0, 0.0)
        self._SetVisible(TIP_PATH, False)

    def ShowSleepTip(self, seconds=TIP_SECONDS):
        """在屏幕正中偏下显示红色“现在不能睡觉”提示，由本地 HUD 渲染保证可见。"""
        try:
            seconds = float(seconds)
        except (TypeError, ValueError):
            seconds = TIP_SECONDS
        self.mTipUntil = time.time() + max(0.5, seconds)
        control = self.GetBaseUIControl(TIP_PATH)
        if control is not None:
            try:
                label = control.asLabel()
                if label is not None:
                    label.SetText(u"狂欢之夜：现在不能睡觉！")
            except Exception:
                pass
        self._SetVisible(TIP_PATH, True)

    def Enqueue(self, kind="carnival", seconds=3.0):
        """加入播放队列；同时到达的多条标题会先收集再按固定顺序播放。"""
        kind = str(kind or "carnival")
        if kind not in BANNER_PATHS:
            kind = "carnival"
        try:
            seconds = float(seconds)
        except (TypeError, ValueError):
            seconds = 3.0
        self.mQueue.append((kind, max(1.2, seconds)))
        if not self.mShowing and self.mBatchUntil <= 0.0:
            self.mBatchUntil = time.time() + BATCH_HOLD

    def Show(self, seconds=3.0):
        """兼容旧调用：只显示狂欢之夜。"""
        self.Enqueue("carnival", seconds)

    def _SetVisible(self, path, visible):
        try:
            self.SetVisible(path, bool(visible))
        except Exception:
            pass

    def _StartItem(self, kind, seconds, now):
        path = BANNER_PATHS.get(kind, BANNER_PATHS["carnival"])
        # 先隐藏全部横幅，保证同一时刻只有一个贴图在屏幕上
        for p in ALL_BANNERS:
            self._SetVisible(p, p == path)
        self.mKind = kind
        self.mPath = path
        self.mLife = max(1.2, float(seconds))
        self.mStart = now
        self.mShowing = True
        self.mBatchUntil = 0.0
        self._SetPose(path, 0.0, -80.0, 0.82, 0.0)
        self._SetVisible(path, True)

    def Update(self):
        now = time.time()
        if self.mTipUntil and now >= self.mTipUntil:
            self.mTipUntil = 0.0
            self._SetVisible(TIP_PATH, False)

        if self.mShowing:
            age = now - self.mStart
            if age < self.mLife:
                self._Animate(age)
                return
            # 当前横幅播放完毕：淡出后隐藏，立刻检查队列里的下一条
            self._SetVisible(self.mPath, False)
            self._SetPose(self.mPath, 0.0, BASE_Y, 1.0, 0.0)
            self.mShowing = False
            self.mBatchUntil = 0.0

        if self.mQueue and now >= self.mBatchUntil:
            # 同一批到达的事件按固定顺序播放；后到的追加到队列尾部
            self.mQueue.sort(key=lambda item: BANNER_ORDER.get(item[0], 99))
            kind, seconds = self.mQueue.pop(0)
            self._StartItem(kind, seconds, now)

    def _Animate(self, age):
        life = self.mLife
        # 滑入
        if age < INTRO:
            u = age / INTRO
            ease = 1.0 - (1.0 - u) ** 3
            x = 0.0
            y = -80.0 + (BASE_Y + 80.0) * ease
            scale = 0.82 + 0.20 * ease + 0.06 * math.sin(math.pi * u)
            alpha = min(1.0, u * 3.0)
        else:
            t = age - INTRO
            x = 0.0
            y = BASE_Y + math.sin(t * FLOAT_SPEED) * FLOAT_AMP
            scale = 1.0 + 0.015 * math.sin(t * FLOAT_SPEED)
            alpha = 1.0
            # 只有狂欢之夜左右抖动几下；畜牧业 / 丰收夜不抖动
            if self.mKind == "carnival" and t < SHAKE_TIME:
                u = t / SHAKE_TIME
                decay = (1.0 - u) * (1.0 - u)
                amp = SHAKE_AMP * decay
                x = math.sin(t * SHAKE_FREQ) * amp
                y += math.sin(t * SHAKE_FREQ * 1.37 + 0.6) * amp * 0.35
                scale += 0.025 * math.sin(t * SHAKE_FREQ) * decay

        # 淡出
        left = life - age
        if left < OUTRO:
            u = max(0.0, left / OUTRO)
            alpha = min(alpha, u)
            ease = 1.0 - u
            x *= u
            y -= 12.0 * (ease ** 2)
            scale *= 0.94 + 0.06 * u

        self._SetPose(self.mPath, x, y, scale, alpha)

    def _SetPose(self, path, x, y, scale, alpha):
        """x/y 是横幅视觉中心相对屏幕中心的偏移。

        NetEase 的 SetPosition 最终按父节点左上角定位（父节点 carnivalRoot
        是 0x0、中心锚定在屏幕正中），所以这里减去缩放后横幅的一半宽高，
        否则横幅会从屏幕中心向右下角展开。
        """
        control = self.GetBaseUIControl(path)
        if control is None:
            return
        s = float(scale)
        px = float(x) - BANNER_W * s * 0.5
        py = float(y) - BANNER_H * s * 0.5
        try:
            control.SetScale((s, s))
        except Exception:
            pass
        try:
            control.SetPosition((px, py))
        except Exception:
            pass
        try:
            control.SetAlpha(max(0.0, min(1.0, float(alpha))))
        except Exception:
            pass