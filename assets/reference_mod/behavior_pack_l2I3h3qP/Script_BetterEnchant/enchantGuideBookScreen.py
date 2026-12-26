# -*- coding: utf-8 -*-
"""《更多的附魔》图鉴主界面。

左页 4 个章节，右页使用原生 scrolling_panel 展示：
- 附魔图鉴：29 张双列附魔卡
- 武器图鉴：9 把自定义弓弩
- 道具图鉴：高台 / 附魔书 / 经验书 / 人偶 / 模型 / 图鉴书
- 玩法指南：核心机制文本
点击条目会压入详情界面。
"""
import mod.client.extraClientApi as clientApi
from mod.client.ui.screenNode import ScreenNode

try:
    from Script_BetterEnchant import guideCommon as guide
except Exception:
    try:
        import guideCommon as guide
    except Exception:
        guide = None

SCROLL_SPECS = {
    "enchant": ("/book/enchScroll", "/enchContent", [264.0, 1906.0]),
    "weapon": ("/book/weaponScroll", "/weaponContent", [264.0, 454.0]),
    "item": ("/book/itemScroll", "/itemContent", [264.0, 256.0]),
    "guide": ("/book/guideScroll", "/guideContent", [264.0, 712.0]),
}

SCROLL_CONTROL = {
    "enchant": "/book/enchScroll",
    "weapon": "/book/weaponScroll",
    "item": "/book/itemScroll",
    "guide": "/book/guideScroll",
}


class EnchantGuideBookScreen(ScreenNode):
    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.chapter = 0
        self.pendingFrames = 0
        self.iconTick = 0
        self.warned = {}
        self.mBases = {}
        self.mChapterBase = "/book"

    def Create(self):
        print("===Guide=== 图鉴主界面 Create")
        if not guide:
            return
        self._ResolveBases()
        self._BindControls()
        self._RefreshAll()

    def OnActive(self):
        self._RefreshAll()

    def Refresh(self):
        self._RefreshAll()

    def Update(self):
        if self.pendingFrames > 0:
            self.pendingFrames -= 1
            if self.pendingFrames == 0:
                self._ApplyIcons()
        self.iconTick += 1
        if self.iconTick >= 30:
            self.iconTick = 0
            if self.pendingFrames <= 0:
                self._ApplyIcons()

    # ------------------------------------------------------------------ 滚动内容路径
    def _ResolveBases(self):
        for kind, (controlPath, fallback, size) in SCROLL_SPECS.items():
            self.mBases[kind] = self._ResolveScrollPath(controlPath, fallback, size)

    def _ResolveScrollPath(self, controlPath, fallback, contentSize):
        raw = ""
        try:
            control = self.GetBaseUIControl(controlPath)
            if control is not None:
                view = control.asScrollView()
                if view is not None:
                    raw = view.GetScrollViewContentPath() or ""
        except Exception as e:
            print("===Guide=== 取滚动内容路径失败 %s: %s" % (controlPath, e))
        raw = (raw or "").rstrip("/")

        candidates = []
        if raw:
            candidates.append(raw)
            if not raw.startswith("/"):
                candidates.append("/" + raw)
            short = raw.split(".", 1)[-1]
            if short and short != raw:
                candidates.append("/" + short)
        candidates.append(fallback)

        path = fallback
        content = None
        for cand in candidates:
            try:
                content = self.GetBaseUIControl(cand)
            except Exception:
                content = None
            if content is not None:
                path = cand
                break
        try:
            if content is not None:
                content.SetSize(contentSize)
        except Exception as e:
            print("===Guide=== 设置滚动内容尺寸失败: %s" % (e,))
        print("===Guide=== 滚动内容 %s -> %s (raw=%s)" % (controlPath, path, raw))
        return path

    # ------------------------------------------------------------------ 刷新
    def _RefreshAll(self):
        try:
            self._RefreshAllInner()
        except Exception:
            import traceback
            print("===Guide=== 刷新图鉴异常:\n%s" % traceback.format_exc())

    def _RefreshAllInner(self):
        if not guide:
            return
        self.pendingFrames = 14
        chapter = guide.CHAPTERS[self.chapter] if 0 <= self.chapter < len(guide.CHAPTERS) else guide.CHAPTERS[0]
        kind = chapter.get("kind", "enchant")

        self._SetLabelText("/book/headerTitle", chapter.get("name", u""))
        self._SetLabelText("/book/headerSub", self._HeaderSub(kind))
        self._SetLabelText("/book/msgLabel",
                           u"滑动右侧列表查看全部内容" if kind == "guide" else u"点击条目查看详细介绍")

        for k in ("enchant", "weapon", "item", "guide"):
            self._SetVisible(SCROLL_CONTROL[k], k == kind)

        self._RefreshChapterButtons()

        if kind == "enchant":
            self._RefreshEnchants()
        elif kind == "weapon":
            self._RefreshWeapons()
        elif kind == "item":
            self._RefreshItems()
        elif kind == "guide":
            self._RefreshGuide()
        self._ApplyIcons()

    def _HeaderSub(self, kind):
        if kind == "enchant":
            return u"按部位分类 · %d 个部位 · 共 %d 条可附魔" % (
                len(guide.ENCHANT_CATEGORIES), guide.ENCHANT_CARD_COUNT)
        if kind == "weapon":
            return u"弓与弩 · 五阶进阶 · 共 %d 件" % len(guide.WEAPONS)
        if kind == "item":
            return u"祭坛 / 附魔书 / 特殊物品 · 共 %d 件" % len(guide.ITEMS)
        return u"经验获取 · 附魔书来源 · 附魔联动"

    def _RefreshChapterButtons(self):
        for index in range(guide.CHAPTER_COUNT):
            chapter = guide.CHAPTERS[index]
            base = "%s/chapter%d" % (self.mChapterBase, index)
            self._SetLabelText(base + "/chTitle", chapter.get("name", u""))
            self._SetLabelText(base + "/chSub", chapter.get("sub", u""))
            selected = (self.chapter == index)
            self._SetVisible(base + "/selBg", selected)
            self._SetLabelColor(base + "/chTitle",
                                (1.0, 0.97, 0.82, 1.0) if selected else (0.86, 0.86, 0.94, 1.0))
            self._SetLabelColor(base + "/chSub",
                                (1.0, 0.88, 0.62, 1.0) if selected else (0.66, 0.66, 0.80, 1.0))

    def _RefreshEnchants(self):
        base = self.mBases.get("enchant", "/enchContent")
        enchants = guide.ENCHANT_CARDS
        for index in range(guide.ENCHANT_CARD_COUNT):
            card = "%s/e%d" % (base, index)
            namePath = "%s/e%d_name" % (base, index)
            if index >= len(enchants):
                self._SetVisible(card, False)
                self._SetVisible(namePath, False)
                continue
            ench = enchants[index]
            color = guide.RANK_COLOR.get(ench.get("rank"), (1, 1, 1, 1))
            self._SetVisible(card, True)
            self._SetVisible(namePath, True)
            name = ench.get("name", u"")
            levels = ench.get("levels", u"")
            text = u"%s\n%s" % (name, levels) if levels else name
            self._SetLabelText(namePath, text)
            self._SetLabelColor(namePath, color)
            self._SetUiItem(card + "/icon", "minecraft:enchanted_book", 0)

    def _RefreshWeapons(self):
        base = self.mBases.get("weapon", "/weaponContent")
        weapons = guide.WEAPONS
        for index in range(guide.WEAPON_SLOT_COUNT):
            card = "%s/w%d" % (base, index)
            if index >= len(weapons):
                self._SetVisible(card, False)
                continue
            weapon = weapons[index]
            color = guide.RANK_COLOR.get(weapon.get("rank"), (1.0, 0.86, 0.46, 1.0))
            self._SetVisible(card, True)
            self._SetLabelText(card + "/wName", u"◆ %s" % weapon.get("name", u""))
            self._SetLabelColor(card + "/wName", color)
            self._SetLabelText(card + "/wSum", weapon.get("summary", u""))

    def _RefreshItems(self):
        base = self.mBases.get("item", "/itemContent")
        items = guide.ITEMS
        for index in range(guide.ITEM_SLOT_COUNT):
            card = "%s/i%d" % (base, index)
            if index >= len(items):
                self._SetVisible(card, False)
                continue
            item = items[index]
            color = guide.RANK_COLOR.get(item.get("rank"), (1.0, 0.86, 0.46, 1.0))
            self._SetVisible(card, True)
            self._SetLabelText(card + "/iName", u"◆ %s" % item.get("name", u""))
            self._SetLabelColor(card + "/iName", color)
            self._SetLabelText(card + "/iSum", item.get("summary", u""))

    def _RefreshGuide(self):
        base = self.mBases.get("guide", "/guideContent")
        sections = guide.GUIDE_SECTIONS
        for index in range(guide.GUIDE_SLOT_COUNT):
            sec = "%s/s%d" % (base, index)
            if index >= len(sections):
                self._SetVisible(sec, False)
                continue
            self._SetVisible(sec, True)
            self._SetLabelText(sec + "/title", sections[index].get("title", u""))
            color = sections[index].get("color")
            if color:
                self._SetLabelColor(sec + "/title", color)
            self._SetLabelText(sec + "/body", sections[index].get("body", u""))

    def _ApplyIcons(self):
        # 附魔图鉴：每个方块渲染真实附魔书物品图标
        if not guide or self.chapter != 0:
            return
        base = self.mBases.get("enchant", "/enchContent")
        for index in range(guide.ENCHANT_CARD_COUNT):
            self._SetUiItem("%s/e%d/icon" % (base, index), "minecraft:enchanted_book", 0)

    # ------------------------------------------------------------------ 交互
    def OnSelectChapter(self, index):
        if index < 0 or index >= guide.CHAPTER_COUNT:
            return
        self.chapter = index
        self._RefreshAll()

    def OnEnchantSlot(self, index):
        ench = guide.get_enchant_card(index)
        if ench:
            self._OpenDetail({"mode": "enchant", "data": ench})

    def OnWeaponSlot(self, index):
        weapon = guide.get_weapon(index)
        if weapon:
            self._OpenDetail({"mode": "weapon", "data": weapon})

    def OnItemSlot(self, index):
        item = guide.get_item(index)
        if item:
            self._OpenDetail({"mode": "item", "data": item})

    def _OpenDetail(self, payload):
        try:
            clientApi.PushScreen(guide.MOD_NAME, guide.DETAIL_UI_KEY)
            node = clientApi.GetUI(guide.MOD_NAME, guide.DETAIL_UI_KEY)
            if node is not None and hasattr(node, "SetContent"):
                node.SetContent(payload)
        except Exception as e:
            print("===Guide=== 打开详情失败: %s" % (e,))

    def OnClose(self, args=None):
        try:
            clientApi.PopScreen()
        except Exception as e:
            print("===Guide=== 关闭图鉴失败: %s" % (e,))

    # ------------------------------------------------------------------ 绑定
    def _BindControls(self):
        self._BindButton("/book/closeBtn", self.OnClose)
        for index in range(guide.CHAPTER_COUNT):
            self._BindButton(
                "%s/chapter%d" % (self.mChapterBase, index),
                lambda args=None, i=index: self.OnSelectChapter(i))
        enchBase = self.mBases.get("enchant", "/enchContent")
        for index in range(guide.ENCHANT_CARD_COUNT):
            self._BindButton(
                "%s/e%d" % (enchBase, index),
                lambda args=None, i=index: self.OnEnchantSlot(i))
        weaponBase = self.mBases.get("weapon", "/weaponContent")
        for index in range(guide.WEAPON_SLOT_COUNT):
            self._BindButton(
                "%s/w%d" % (weaponBase, index),
                lambda args=None, i=index: self.OnWeaponSlot(i))
        itemBase = self.mBases.get("item", "/itemContent")
        for index in range(guide.ITEM_SLOT_COUNT):
            self._BindButton(
                "%s/i%d" % (itemBase, index),
                lambda args=None, i=index: self.OnItemSlot(i))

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

    def _SetImageColor(self, path, color):
        control = self.GetBaseUIControl(path)
        if control is None:
            return
        image = control.asImage()
        if image is None:
            return
        try:
            image.SetSpriteColor(tuple(color))
        except Exception as e:
            self._Warn("image-color", "%s %s" % (path, e))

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