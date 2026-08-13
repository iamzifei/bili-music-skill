---
name: bili-music
description: "把 B 站（哔哩哔哩）收藏夹、合集或单个视频批量下载成音频，自动解析歌手与歌名、写入标签和封面，再交付给 Apple Music、网易云音乐或 QQ 音乐做成歌单，适合开车时听。当用户提到「B站收藏夹做成歌单」「同步我收藏的音乐」「下载B站的AI音乐」「车里听B站的歌」「bilibili 转 mp3/音频」「导入 Apple Music」，或给出 space.bilibili.com/favlist、collectiondetail、BV 号链接并说要听时使用。支持增量同步：只下新收藏的，重复运行不会产生重复曲目。"
metadata:
  version: 1.0.0
---

# /bili-music — B 站收藏夹 → 车载音乐歌单

把 B 站的收藏夹 / 合集 / 单个视频，增量下载成音频，解析出歌手和歌名、打好标签、
配好封面，再交付给 Apple Music、网易云音乐或 QQ 音乐。

专门针对 AI 翻唱这类内容设计：B 站标题是宣传语不是元数据
（`【SUNO V5】跳楼机-黑人福音跳楼版`），不解析的话一堆歌会在车机里散成十几个单曲专辑。

## When to Use

- 用户运行 `/bili-music`
- 用户说「把 B 站收藏夹做成歌单」「同步我收藏的音乐」「下载这个 B 站歌单」
- 用户给了 B 站收藏夹 / 合集链接，说要在车里听 / 导进音乐 App

## 需要问用户的两件事

**1. 歌单来源** —— 接受下面任意一种，不要求用户找特定格式：

| 形式 | 例子 |
|---|---|
| 收藏夹链接 | `https://space.bilibili.com/<mid>/favlist?fid=<fid>` |
| 收藏夹 ID | `987654321` |
| 收藏夹**名称** | `AI 音乐`（⚠️ 需要 cookie，见下方限制） |
| 合集 / 系列 | `.../collectiondetail?sid=` / `.../seriesdetail?sid=` |
| 单个视频 | `BV1dcui6DEDb` |

**2. 交付目标** —— 用 AskUserQuestion 问，除非用户已经说了。**必须如实说明三者能力不同**：

| 目标 | `--target` | 能做到什么 |
|---|---|---|
| Apple Music | `apple-music` | **全自动建歌单**（官方 AppleScript 接口） |
| 网易云音乐 | `netease` | 备好文件夹 + 指路，客户端「本地音乐」扫描；歌单要手动建一次 |
| QQ 音乐 | `qq-music` | 同上，走「本地曲库目录」 |
| 纯文件夹 | `folder` | 只出文件 + m3u8，给 Doppler / VLC / U 盘 |

可以逗号分隔同时交付多个：`--target apple-music,qq-music`

## 执行

```bash
# 主命令（增量：已下载的跳过、已交付的跳过）
"${SKILL_DIR}/refresh.sh" --target apple-music "<来源>"

# 或者跑 sources.txt 里配置的全部长期来源
"${SKILL_DIR}/refresh.sh" --target apple-music

# 底层 CLI
bilimusic sync "<来源>" --target apple-music
bilimusic sync "AI 音乐" --mid <用户数字ID> --target qq-music
bilimusic retag --out "<目录>" --target apple-music
bilimusic folders <mid>          # 列出某人的收藏夹（需 cookie）
bilimusic info                   # 看当前是不是登录态
```

首次使用需要安装（见仓库 README 的「安装」一节）。

## 跑完必须做的三件事

1. **报实际码率，不要只说「下好了」。** 每首会打印服务器给的全部档位和实际选中的那档。
2. **检查复核队列。** 结尾会列出解析器拿不准的标题。有的话读输出目录的 `tracks.tsv`，
   改 `artist` / `title` 两列，跑 `bilimusic retag --out "<目录>" --target <目标>`。
3. **核验交付结果**，不要只信返回值。Apple Music：
   ```bash
   osascript -e 'tell application "Music" to return (count of tracks of user playlist "<歌单名>")'
   ```

## 已知限制（都是实测结论，不要当成待修的 bug）

- **按名称找歌单必须登录。** B 站的收藏夹列举接口对匿名调用返回 `code 0` + `data: null`，
  哪怕那些收藏夹本身是公开的、按 id 能正常读。用链接或 id 则完全不需要登录。
- **网易云 / QQ 音乐没有任何自动化接口。** 实测 QQMusic.app 的 Info.plist 里既没有
  `OSAScriptingDefinition` 也没声明 `NSAppleScriptEnabled`。
  **不要**改用 System Events 点界面（要辅助功能权限、依赖中文控件名、客户端一改版就碎），
  也**不要**接逆向的云盘上传 API（要用户登录 cookie、随时会挂）。
  分享给别人的技能里，这两条都是错的选择。
- **匿名下载最高约 170–195 kbps AAC**（档位 30280）。B 站的 Hi-Res / 杜比是大会员专属。
  标题里写「Hi-Res 音质」通常是 UP 主的宣传词，不是真无损音轨。
- **杜比 EC-3 默认跳过**，因为 Apple Music 的资料库上传不收这个编码。

## 排错

- **AppleEvent 全部超时（-1712）= 自动化权限没给。**
  ⚠️ 权限**缺失**表现为超时，**不是** -1743「不被允许」。别因为没看到 -1743
  就排除权限问题——这一条实际误导过一次，白绕了一大圈。
  修复：系统设置 → 隐私与安全性 → 自动化 → 勾上跑终端那个 app 下面的 Music。
  工具会先发 10 秒健康探针，不应答就立刻回退，不会干等。
- **B 站返回 HTTP 412** = 风控。先试 `--delay 2`。仍旧不行就查 `bilimusic/bili.py`
  里的 WBI 签名是否还有效。**不要改用 yt-dlp 取流**——2026-08-12 实测它请求
  B 站 playurl 就是 412，加 cookie 和 `--impersonate` 都无效。
- **资料库出现重复条目** = 有人用了 `--force`，或改坏了 `imported_at` 记账。
  清理：Music → 文件 → 资料库 → 显示重复项目（按 Option 变「完全重复」）。
  ⚠️ **绝对不要用「文件还在不在自动添加文件夹」判断是否已导入**——Music 消费完会删文件，
  这么判会让每次刷新都重复导入。以 `state.json` 的 `imported_at` 为准。

## 输出目录

```
<BILIMUSIC_HOME 或 ~/Music/BiliMusic>/<歌单名>/
├── 01 - 周杰伦 - 一路向北.m4a     # 标签 + 封面齐全
├── playlist.m3u8                  # 相对路径，整个目录可搬走
├── tracks.tsv                     # 人工复核表，改完跑 retag
├── state.json                     # 增量下载 + 已交付记录，删了会重来
└── .covers/
```

`album` 和 `albumArtist` 统一设成歌单名是**故意的**：车机按 albumArtist 分组，
不统一的话十几首歌会散成十几个单曲专辑。
