# -*- coding: utf-8 -*-
"""《更多的附魔》图鉴 —— 客户端系统
负责注册图鉴界面与详情界面，并在服务端通知时打开图鉴。
"""
import time

import mod.client.extraClientApi as clientApi

try:
    from Script_BetterEnchant import guideCommon as guide
except Exception:
    try:
        import guideCommon as guide
    except Exception:
        guide = None

ClientSystem = clientApi.GetClientSystemCls()

OPEN_GAP = 0.4


class EnchantGuideClientSystem(ClientSystem):
    def __init__(self, namespace, systemName):
        ClientSystem.__init__(self, namespace, systemName)
        print("===Guide=== 图鉴客户端系统加载成功")
        self.mReady = False
        self.mPendingOpen = False
        self.mLastOpen = 0.0
        self.ListenForEvent(clientApi.GetEngineNamespace(), clientApi.GetEngineSystemName(),
                            "UiInitFinished", self, self.OnUiInitFinished)
        if guide:
            self.ListenForEvent(guide.MOD_NAME, guide.SERVER_SYSTEM_NAME,
                                guide.OPEN_EVENT, self, self.OnOpenGuide)

    def OnUiInitFinished(self, args=None):
        if self.mReady:
            return
        try:
            clientApi.RegisterUI(guide.MOD_NAME, guide.BOOK_UI_KEY,
                                 guide.BOOK_UI_CLS, guide.BOOK_UI_DEF)
            clientApi.RegisterUI(guide.MOD_NAME, guide.DETAIL_UI_KEY,
                                 guide.DETAIL_UI_CLS, guide.DETAIL_UI_DEF)
            self.mReady = True
            print("===Guide=== 图鉴界面已注册")
        except Exception as e:
            print("===Guide=== 注册图鉴界面失败: %s" % (e,))
            return
        if self.mPendingOpen:
            self.mPendingOpen = False
            self._OpenBook()

    def OnOpenGuide(self, args=None):
        now = time.time()
        if now - self.mLastOpen < OPEN_GAP:
            return
        self.mLastOpen = now
        if not self.mReady:
            self.mPendingOpen = True
            return
        self._OpenBook()

    def _OpenBook(self):
        try:
            clientApi.PushScreen(guide.MOD_NAME, guide.BOOK_UI_KEY)
        except Exception as e:
            print("===Guide=== 打开图鉴失败: %s" % (e,))