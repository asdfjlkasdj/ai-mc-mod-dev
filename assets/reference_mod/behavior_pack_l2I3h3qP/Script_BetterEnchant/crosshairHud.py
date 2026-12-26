# -*- coding: utf-8 -*-
"""三发弓的瞄准准星：只在拉弓蓄力期间显示。"""

from mod.client.ui.screenNode import ScreenNode

ROOT_PATH = "/crosshairRoot"


class CrosshairHudScreen(ScreenNode):
    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.mOn = False

    def Create(self):
        self._Apply()

    def SetOn(self, on):
        on = bool(on)
        if on == self.mOn:
            return
        self.mOn = on
        self._Apply()

    def _Apply(self):
        control = self.GetBaseUIControl(ROOT_PATH)
        if control is not None:
            control.SetVisible(self.mOn)
