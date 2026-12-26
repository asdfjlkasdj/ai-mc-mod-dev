# -*- coding: utf-8 -*-
"""《更多的附魔》图鉴详情弹窗：附魔 / 武器 / 道具。"""
import mod.client.extraClientApi as clientApi
from mod.client.ui.screenNode import ScreenNode

try:
    from Script_BetterEnchant import guideCommon as guide
except Exception:
    try:
        import guideCommon as guide
    except Exception:
        guide = None


class EnchantGuideDetailScreen(ScreenNode):
    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.mode = "enchant"
        self.data = {}
        self.pendingFrames = 0
        self.warned = {}

    def Create(self):
        self._BindControls()
        self._RefreshUI()

    def Update(self):
        if self.pendingFrames > 0:
            self.pendingFrames -= 1
            self._ApplyIcons()

    def SetContent(self, payload):
        if not isinstance(payload, dict):
            return
        self.mode = payload.get("mode", "enchant")
        data = payload.get("data")
        self.data = data if isinstance(data, dict) else {}
        self._RefreshUI()

    # ------------------------------------------------------------------ 刷新
    def _RefreshUI(self):
        self.pendingFrames = 14
        data = self.data or {}
        self._SetLabelText("/detail/titleLabel", data.get("name", u""))
        self._SetLabelColor("/detail/titleLabel",
                            guide.RANK_COLOR.get(data.get("rank"), (1.0, 0.86, 0.46, 1.0)))
        self._SetLabelText("/detail/descLabel", data.get("desc", u""))
        self._SetLabelText("/detail/statusLabel", self._StatusText())
        self._SetVisible("/detail/craftPanel", False)

        if self.mode == "enchant":
            rankName = guide.RANK_NAME.get(data.get("rank"), u"普通")
            self._SetLabelText("/detail/slotLabel",
                               u"%s附魔 · %s" % (rankName, data.get("levels", u"")))
            self._SetLabelText("/detail/reqLabel",
                               u"可附魔位置：%s" % data.get("where", u""))
            self._SetLabelText("/detail/rewardLabel", u"")
        elif self.mode == "weapon":
            rankName = guide.RANK_NAME.get(data.get("rank"), u"普通")
            self._SetLabelText("/detail/slotLabel", u"武器 · %s" % rankName)
            self._SetLabelText("/detail/reqLabel", data.get("summary", u""))
            self._SetLabelText("/detail/rewardLabel",
                               u"合成：%s" % data.get("recipeText") if data.get("recipeText") else u"")
        else:
            rankName = guide.RANK_NAME.get(data.get("rank"), u"普通")
            self._SetLabelText("/detail/slotLabel", u"道具 · %s" % rankName)
            self._SetLabelText("/detail/reqLabel", data.get("summary", u""))
            self._SetLabelText("/detail/rewardLabel",
                               data.get("recipeText", u""))

        self._RefreshRecipeGrid(data)
        self._ApplyIcons()

    def _StatusText(self):
        if self.mode == "enchant":
            return u"更多附魔 · 附魔图鉴"
        if self.mode == "weapon":
            return u"更多附魔 · 武器图鉴"
        return u"更多附魔 · 道具图鉴"

    def _ApplyIcons(self):
        # 详情页左上角显示对应物品的真实图标：附魔 → 附魔书，武器/道具 → 对应物品
        data = self.data or {}
        itemId = data.get("id")
        if self.mode == "enchant":
            itemId = "minecraft:enchanted_book"
        if itemId:
            self._SetUiItem("/detail/icon", itemId, 0)
        self._ApplyRecipeIcons(data)

    def _RefreshRecipeGrid(self, data):
        grid = data.get("recipeGrid")
        if not grid:
            self._SetVisible("/detail/craftPanel", False)
            return
        self._SetVisible("/detail/craftPanel", True)
        for index in range(9):
            entry = grid[index] if index < len(grid) else None
            if not entry:
                self._SetVisible("/detail/craftPanel/ci_%d" % index, False)
                continue
            self._SetVisible("/detail/craftPanel/ci_%d" % index, True)
            self._SetUiItem("/detail/craftPanel/ci_%d" % index, entry, 0)
        self._SetUiItem("/detail/craftPanel/cresi", data.get("id"), 0)

    def _ApplyRecipeIcons(self, data):
        grid = data.get("recipeGrid")
        if not grid:
            return
        for index in range(9):
            entry = grid[index] if index < len(grid) else None
            if entry:
                self._SetUiItem("/detail/craftPanel/ci_%d" % index, entry, 0)
        if data.get("id"):
            self._SetUiItem("/detail/craftPanel/cresi", data.get("id"), 0)

    # ------------------------------------------------------------------ 交互
    def OnClose(self, args=None):
        try:
            clientApi.PopScreen()
        except Exception as e:
            print("===Guide=== 关闭详情失败: %s" % (e,))
            return
        try:
            book = clientApi.GetUI(guide.MOD_NAME, guide.BOOK_UI_KEY)
            if book is not None and hasattr(book, "Refresh"):
                book.Refresh()
        except Exception:
            pass

    def _BindControls(self):
        self._BindButton("/detail/closeBtn", self.OnClose)

    def _BindButton(self, path, callback):
        control = self.GetBaseUIControl(path)
        if control is None:
            self._Warn("btn-missing", path)
            return
        button = control.asButton()
        if button is None:
            self._Warn("not-button", path)
            return
        try:
            button.AddTouchEventParams({"isSwallow": True})
            button.SetButtonTouchUpCallback(callback)
        except Exception as e:
            self._Warn("bind-error", "%s %s" % (path, e))

    # ------------------------------------------------------------------ 工具
    def _Warn(self, kind, path):
        key = kind + path
        if key in self.warned:
            return
        self.warned[key] = True
        print("===Guide=== [%s] %s" % (kind, path))

    def _SetLabelText(self, path, text):
        control = self.GetBaseUIControl(path)
        if control is None:
            self._Warn("label-missing", path)
            return
        label = control.asLabel()
        if label is None:
            self._Warn("not-label", path)
            return
        try:
            if not isinstance(text, unicode):
                text = unicode(text)
            label.SetText(text)
        except Exception as e:
            self._Warn("label-text", "%s %s" % (path, e))

    def _SetLabelColor(self, path, color):
        control = self.GetBaseUIControl(path)
        if control is None:
            return
        label = control.asLabel()
        if label is None:
            return
        try:
            if hasattr(label, "SetColor"):
                label.SetColor(tuple(color))
            elif hasattr(label, "SetTextColor"):
                label.SetTextColor(tuple(color))
        except Exception as e:
            self._Warn("label-color", "%s %s" % (path, e))

    def _SetUiItem(self, path, itemName, aux=0):
        control = self.GetBaseUIControl(path)
        if control is None:
            self._Warn("icon-missing", path)
            return
        renderer = control.asItemRenderer()
        if renderer is None:
            self._Warn("not-renderer", path)
            return
        if not itemName:
            try:
                renderer.SetVisible(False)
            except Exception:
                pass
            return
        try:
            renderer.SetVisible(True)
            renderer.SetUiItem(itemName, int(aux or 0), False, None)
        except Exception as e:
            self._Warn("icon-error", "%s %s" % (path, e))

    def _SetVisible(self, path, visible):
        control = self.GetBaseUIControl(path)
        if control is not None:
            try:
                control.SetVisible(bool(visible))
            except Exception as e:
                self._Warn("visible-error", "%s %s" % (path, e))