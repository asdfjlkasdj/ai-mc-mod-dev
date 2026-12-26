# 07 打包上传与发布素材规则

官方参考：
- 资源上传规则：`https://mc.163.com/dev/mcmanual/mc-dev/mcguide/35-上架与入驻/课程11-我的世界中国版资源上传规则.html`
- 打包错误信息汇整：`https://mc.163.com/dev/mcmanual/mc-dev/mcguide/50-常见问题答疑/60-我的世界中国版打包错误信息汇整.html`

## 1. PE Add-on 的正确 zip 结构

直接把**行为包文件夹 + 资源包文件夹**作为 zip 顶层两个文件夹，不要再多套一层中文文件夹：

```text
BetterEnchant_Addon.zip
├── behavior_pack_l2I3h3qP/
│   ├── manifest.json
│   ├── entities/          （即使为空也必须出现在 zip 条目里）
│   ├── netease_enchants/
│   ├── netease_items_beh/
│   ├── Script_xxx/
│   └── ...
└── resource_pack_7UflXWBp/
    ├── manifest.json
    ├── textures/          （或 shader/，必须有）
    ├── ui/_ui_defs.json
    ├── texts/zh_CN.lang
    └── ...
```

硬性要求：

- zip 内所有文件名和路径只用 `a-zA-Z0-9._-/`，不能有中文、空格、括号、中文标点等。
- zip 顶层只有行为包、资源包两个文件夹，没有无关文件/缓存。
- 行为包必须有 `entities/` 目录；资源包必须有 `textures/` 或 `shader/` 目录。
- 空目录不能省略：Python `zipfile` 只 `write` 文件不会生成空目录，必须显式写 `ZipInfo("behavior_pack_xxx/entities/")` 目录条目。曾因空 `entities` 缺失报错误码 24。
- 排除 `__pycache__`、`.pyc`、`.DS_Store`、`Thumbs.db`、`desktop.ini`。
- 两个 `manifest.json` 都需 `min_engine_version >= [1,18,0]`（错误码 37）。
- 更新已发布作品时两个 manifest 的 `version` 都要 +1，例如 `[0,0,1] -> [0,0,2]`（错误码 42）。
- UUID 与平台已有作品冲突时重新生成 UUID；优先用 MC Studio【导出】而不是【导出（含编辑信息）】。

## 2. 用附带脚本打包

```bash
# 打包前体检：manifest、版本、空 entities、禁用 os、路径 ASCII、JSON、pyc
python scripts/preflight_check.py <project_root>

# 生成 BetterEnchant_Addon.zip 风格的包（默认写到 project_root/release_mod.zip）
python scripts/package_addon.py <project_root> [输出.zip]
```

脚本会自动识别含 `manifest.json` 的行为包/资源包，写入所有目录条目（含空 `entities/`），过滤缓存文件，并用 `zipfile.testzip()` 校验。打包完成后仍要人工 `unzip -l` 或 Python 打印条目确认顶层仅两个文件夹。

## 3. 审核打包错误码速查

| 错误码 | 常见原因 | 处理 |
| --- | --- | --- |
| 16 FileOrPathNameError | zip 内路径有中文/无法解析字符 | 全部改 ASCII 安全字符后重打 |
| 18 CodeReviewError | 脚本未定义变量、语法错、使用禁用 API/模块 | 修 E0602；删 `os` 及本地文件写入；按 Python 2.7 检查 |
| 20 FindBehaviorAndResourceError | 找不到行为包，或 manifest 同级有名为 `resource_pack` 的文件夹 | 确认行为包/资源包分开、名字不冲突 |
| 24 ResourcePackUnvalid | 结构不完整：缺 `entities/`、缺 `textures/`、根目录有无关文件 | 补空实体目录、确认资源包 textures、清理无关文件 |
| 33 AudioReviewError | 自带音频非 `.ogg` 或码率 >128 | 转 `.ogg` ≤128kbps |
| 35 CodeExceptionError | 变量/函数/文件名连续 5+ 个相同字符 | 改名 |
| 37 ManifestJsonError | manifest 缺 `min_engine_version` 或低于 1.18.0 | 补 `[1,18,0]` |
| 42 版本未提升 | 二次投稿版本号没加 | 两个 manifest 的 `version` 一起 +1 |
| 43 SAPI 未授权 | 包内出现 SAPI 内容 | 移除，不使用 SAPI |

> 平台说明：上传的 PE 资源会被官方加密，注意保留源工程；不要把已加密的组件包二次投稿。

## 4. 发布图片规格（本项目实际用到的槽位）

| 用途 | 尺寸 | 格式/大小 |
| --- | --- | --- |
| 组件 ICON | 1000×1000 | PNG/JPG/JPEG |
| pos 机/推广位 | 900×580 | PNG/JPG/JPEG |
| 轮播图 1~3 / 迭代 ICON | 992×558 | PNG/JPG/JPEG |
| 首页轮播推广图 | 940×450 | PNG/JPG/JPEG |
| 视频封面图 | 992×558 | PNG/JPG/JPEG，≤10 MB |

图片批量上传 zip 若平台提示“包含中文或特殊符号”，把 zip 内目录和文件全部改英文下划线命名（如 `01_icon_1000x1000.png`）再压；不要只改外层 zip 名。

## 5. 发布视频规格

平台要求（用户提供）：

- 视频编码：H.264 的 MP4
- 音频编码：AAC
- 画面比例：16:9
- 大小 ≤50 MB
- 时长 ≤1 分 30 秒

转码命令示例（源录屏 1382×854 略宽于 16:9，用上下补黑边保内容）：

```bash
ffmpeg -y -i input.mp4 \
  -vf "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1" \
  -c:v libx264 -preset medium -crf 22 -maxrate 5000k -bufsize 10000k \
  -pix_fmt yuv420p -profile:v high -level 4.0 -r 30 \
  -c:a aac -b:a 192k -ar 48000 -ac 2 \
  -movflags +faststart output_16x9.mp4
```

转完用 `ffprobe` 核对 `codec_name=h264`、`codec_name=aac`、`display_aspect_ratio=16:9`、`duration<=90`、文件大小 `<50MB`。若源时长超过 90 秒，先和用户确认裁剪片段，不要擅自截断。

封面图从视频/主题图生成时保持 992×558 精确像素，交付前用 PIL 检查 `(width, height)` 与文件字节数。

## 6. 发布详情文本

- 平台粘贴详情用**纯文本**最稳，直接把 `.txt` 内容全选复制；不要复制带 HTML 标签的富文本/代码块渲染结果（曾出现 `bad tag: pre`）。
- 详情文案必须与当前版本号/功能一致：附魔数量、武器数量、经验消耗、概率等核对后再发。
- 中文标点正常使用中文逗号/顿号/句号；避免 emoji 和无法解析特殊符号（平台可能报上架接口失败）。

## 7. 推荐打包前后顺序

1. `preflight_check.py` 通过。
2. `package_addon.py` 生成 zip。
3. 检查 zip：顶层两个文件夹、`entities/` 目录条目存在、`textures/` 存在、无缓存、ASCII 全通过、`testzip()` 为 None。
4. 把 zip 名称改成英文（如 `BetterEnchant_Addon.zip`），上传。
5. 若审核返回错误码，按上表修完重新跑 1~3 步，不要只改 zip 内容不更新工程源目录。