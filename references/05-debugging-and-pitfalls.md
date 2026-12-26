# 05 排错方法与踩坑总表

## 1. 排查顺序（按这个来，效率最高）

1. **先复现**：让用户说清楚“做了什么、期待什么、实际看到什么”，最好给截图/录屏/日志。不要凭一句“还是不对”盲改。
2. **先看证据**：读当前工程文件，确认改动是否真的落盘、系统是否被注册、事件名/系统名是否一致。
3. **再缩小范围**：按“注册 → 事件触发 → 数据读取 → 业务逻辑 → UI 表现”逐层确认；必要时加一次性屏幕提示（`SetTipMessage`/`NotifyOneMessage`），不要每帧 `print` 刷日志。
4. **再改一处**：一次只改一个变量；改完做语法/JSON 检查，再让用户实机验证。
5. **最后记录**：把结论写进经验文档，避免下次再踩。

## 2. 网易 ModSDK 实踩坑

### 2.1 Python 2 与平台静态检查

- 文件头必须有 `# -*- coding: utf-8 -*-`；中文字符串用 `u"..."`。
- `print("中文 %s" % u"中文")` 在 Python 2 会 `UnicodeDecodeError`：先拼成 unicode，再 `.encode("utf-8")` 输出。
- 不要用 f-string、类型注解、`pathlib` 等 Python 3 专属语法；脚本按 Python 2.7 检查。
- 机审 E0602 `Undefined variable 'i'`：常见于 `(lambda i: (lambda args=None: self.OnXxx(i)))(index)`；用 `lambda args=None, i=index: self.OnXxx(i)` 或具名方法。
- 报错 `use some disabled module function: ['os']`：平台禁止 `import os` 及本地文件写入。调试输出改成 `print` / 屏幕提示；不要写临时文件。
- 变量名/函数名/文件名连续重复同字符超过 5 个也可能被错误码 35 拦（如 `aaaaaa`），命名保持正常即可。
- 静态检查还会抓未定义别名：例如文件导入的是 `common`，别处却写 `questCommon.SOUND_EVENT`。全局 `Grep` 一次再交付。

### 2.2 事件与生命周期

- `Update`/`OnScriptTick()` 在部分客户端系统不会稳定持续触发；需要周期逻辑时用 `CreateGame(levelId).AddRepeatedTimer(0.05, callback)` 并保留标志位防重复注册。
- 进入世界初始化时 `GetLocalPlayerId()` 可能是占位 `-4294967295`，此时玩家实体还没创建；注入玩家动画/挂接数据要延迟重试，等真正加载完成（监听 `UiInitFinished`/`OnLocalPlayerStopLoadingClientEvent` + 定时重试）。
- 多个服务端系统监听同一伤害/死亡事件时，**注册顺序就是执行顺序**：先减伤/加伤，再锁血/无敌，最后伤害数字；排序写在 `modMain.py` 注释里。
- `NotifyToClient` 发给指定玩家，`NotifyToServer` 发给服务端；跨系统 `serverApi.GetSystem(MOD_NAME, systemName)` 前确认系统已注册。
- 物品变化事件给的槽位可能为 -1 或索引不稳定：兜底扫全背包（36 格）；延迟 0.05~0.35s 再扫描，避免槽位尚未落稳。
- `InventoryItemChangedServerEvent` 会频繁触发，用 `mDirty` set 聚合并用 0.08s 定时器批处理，别每次事件都全背包写 tips。

### 2.3 物品数据与 Tooltip

- 物品名可能在 `newItemName` 或 `itemName`，统一写 `item.get("newItemName") or item.get("itemName")`。
- 服务端读装备：`GetEntityItem(ItemPosType.ARMOR, ArmorSlotType.FOOT, True)`；读背包：`GetPlayerItem(ItemPosType.INVENTORY, slot, True)`。客户端通常没有 `GetEntityItem`，不要放客户端判装备。
- 装备/武器 Tooltip 的自定义附魔名颜色来自 `zh_CN.lang`，附魔书 `customTips` 来自 `enchantCommon.build_book_tips()` 的 `ENCHANT_RANK_HEX`；只改一处会出现“书白、装备蓝”。图鉴 UI 又读 `guideCommon.RANK_COLOR`，三处颜色一起改。
- 附魔书被洗掉附魔后要清空 `customTips`（`ChangePlayerItemTipsAndExtraId(..., u"", extraId)`），否则残留在物品上。
- 写 `customTips` 用 `ChangePlayerItemTipsAndExtraId`，不要重建整个物品字典覆盖耐久/附魔数据。
- 自定义武器 `%enchanting%` 只接引擎附魔名；不要把整段介绍塞进武器 tips，否则太长。

### 2.4 动作/模型/UI

- 玩家动作注入：必须先 `AddPlayerAnimation` 登记，再 `AddPlayerAnimationIntoState("root", "third_person", key, cond)`；失败尝试 `"controller.animation.player.root"`；只注入 root 状态，不要重复挂 `AddPlayerScriptAnimate`，否则手臂动画叠加扭曲。
- `query.mod.*` 变量先 `Register(name, 0.0)` 再 `Set`；`CreateQueryVariable(playerId)` 的 playerId 必须真实。
- attachable 的 `scripts.animate` 条件引用 `query.mod.be_bow_using`，脚本变量没写进去就会永远待机姿态。
- UI 按钮绑定失败先看 `GetBaseUIControl(path)` 是否为空：检查 `_ui_defs.json` 是否注册 UI 文件、screenDef 路径、父子控件命名是否拼对。
- `scrolling_panel` 内容路径不是固定的：用 `asScrollView().GetScrollViewContentPath()` 拿并容错，不要自己想当然写死。
- 滚动列表点击热区只包物品图标方块，名字和空隙不要做进按钮；否则滑动手势会被误判为点击。
- 调整图鉴/界面布局前先出预览图确认，再改 UI JSON（用户明确偏好）。
- 游戏内提示必须真的发到屏幕/聊天（`SetOneTipMessage`/`NotifyOneMessage`），只写 `print` 玩家看不到；提示要写清当前等级/所需经验/差多少。
- 输入/右键事件调试日志不要每次点击都打印；只保留异常日志或一次性标记，否则刷屏掩盖问题。

### 2.5 二段跳（重点踩坑记录）

- 用户反馈“第二下顶头/跳太快”：根因是竖直速度数值/写入方式与“更多饰品”不一致；最终照抄腾云之靴：服务端 `GetMotion()` 保留水平速度，再 `SetPlayerMotion((vx, 0.48, vz))`。
- 客户端只判定并上报，服务端校验靴子、0.2s 冷却后施加；不要放客户端 `SetMotion`。
- 调过 0.42/0.32、做过客户端同步状态、限制过跳起时间，都被用户否决；**不要再自行调参**。
- 出现“完全跳不了”时排查：客户端 `mJumpUsed` 是否被重置、是否在跳跃前就把标记设掉、服务端事件注册名是否一致、靴子 `modEnchantData` 读取是否失败。

### 2.6 音效与粒子

- 弓射击音效用原版 `random.bow`；附魔台完成用 `block.enchanting_table.use`；客户端通过 `PlayCustomMusic(sound, (0,0,0), 1.0, 1.0, False, entityId)` 播放。
- 三发弓和普通弓应走同一发射分支，不要只在单发分支加音效。
- 自己提供 `.ogg` 音频时码率需 ≤128kbps，否则审核可能报错误码 33。
- 闪电/落雷生成附魔书掉落物时要延迟到雷击结束再生成/回收，并设无敌，避免被炸没/提前捡起。

### 2.7 自定义方块与实体

- `netease:block_geometry` 坐标按 0~16；偏移用半格=8 单位平移；先给预览图再写入工程。
- `netease:block_entity` 时静态方块模型与实体模型同时渲染；静态只放台座，实体只放悬浮书/动画，否则模型重叠。
- 方块实体/悬浮物状态在破坏方块时要清理，否则残留不可见实体或无法再次使用。

## 3. 录屏/截图排错法

当用户发来录屏说“改成人家要求的”：

1. 先用 `ffprobe` 查看编码/分辨率/时长/大小（如 1382×854、73.94s）。
2. 用 `ffmpeg -vf fps=...` 抽帧（每 3 秒一张 + contact sheet）并逐帧查看，确认画面里到底有什么问题（UI 文案、颜色、提示文本、比例）。
3. 如果是格式要求，只改格式与导出，不要顺手改游戏代码/文案（曾因把“改成要求”误当成改代码被用户批评）。
4. 拿不准时直接把观察到的 2~3 个现象列出来问用户确认，再动手。

## 4. 交付前自检清单

- [ ] Python 2.7 编译通过（或等价静态检查无语法错误）。
- [ ] 所有 JSON（manifest、附魔、物品、UI、粒子）能被 UTF-8 `json.load`。
- [ ] 全局 `Grep`：没有 `import os`、没有旧别名（如只剩旧 `questCommon` 的地方确认已导入）、没有未定义变量。
- [ ] 所有脚本/资源路径在 zip 中只用 `a-zA-Z0-9._-/`。
- [ ] 行为包有 `entities/` 目录条目；资源包有 `textures/` 或 `shader/`。
- [ ] 两个 `manifest.json` 存在、`min_engine_version >= [1,18,0]`；更新版本时两个 version 同步 +1。
- [ ] zip 顶层只有行为包和资源包两个文件夹，无 `__pycache__`、`.pyc`、系统杂物。
- [ ] 实机验证用户要求的具体行为，而不是只看代码“应该没问题”。