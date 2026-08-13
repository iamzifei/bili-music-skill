# bili-music

把 B 站收藏夹 / 合集变成一个带完整元数据的音频歌单，导进 Apple Music，开车能听。

针对「AI 音乐」这类翻唱收藏夹设计：标题是宣传语不是元数据，需要解析出歌手和歌名，
否则 16 首歌在 CarPlay 里会散成 12 个「单曲专辑」。

> **使用范围**：这是给自己收藏的内容做**个人离线收听**用的。
> 请只用它处理你有权访问的内容，不要用于再分发或商业用途，
> 并遵守哔哩哔哩的服务条款和当地版权法。

---

## 效果长这样

在 Apple Music 里跑完之后：

![Apple Music 里的 AI 音乐歌单](docs/apple-music-playlist.png)

注意 Artist 那一列——`周杰伦`、`Agroce` 是从 B 站标题里解析出来的，
原标题是 `周杰伦《一路向北》CITYPOP蒸汽波COVER迷幻波` 和 `【摇滚现场】你那么爱她-Suno Hi-Res音质`。
Album 一列全部统一成歌单名，这样在车机里是**一张专辑**而不是十几个单曲专辑。
（截图里打码的是设备名和账号名。）

---

## 先试一下（不用注册、不用登录）

拿一个公开视频跑一次，确认整条链路是通的。不用登录、不用改任何配置：

```bash
bilimusic sync BV1dcui6DEDb --target folder
```

真实输出（复制自实际运行，不是示意）：

```
anonymous session — public folders only, max audio quality 30280 (~170kbps)
source : BV1dcui6DEDb
album  : 周杰伦《一路向北》CITYPOP蒸汽波COVER迷幻波
1 video(s) to process

  + [01] 周杰伦 - 一路向北
       streams: 66k, 100k, 185k -> taking 185k (mp4a.40.2)

tracks   : 1
playlist : ~/Music/BiliMusic/一路向北/playlist.m3u8
review   : ~/Music/BiliMusic/一路向北/tracks.tsv
```

这一条输出里能看到三件事：

1. **`周杰伦 - 一路向北`** —— 从标题 `周杰伦《一路向北》CITYPOP蒸汽波COVER迷幻波`
   里解析出来的歌手和歌名，后面那串曲风描述被正确丢掉了。
2. **`streams: 66k, 100k, 185k -> taking 185k`** —— 服务器给了三档，
   工具永远取最高的那档，而且 AAC 直接转封装、不重新编码。
3. 输出目录里已经有打好标签、带封面的 `.m4a` 和一个 m3u8。

换成自己的收藏夹（在 B 站网页版打开收藏夹，直接复制地址栏的链接）：

```bash
bilimusic sync "https://space.bilibili.com/<你的mid>/favlist?fid=<收藏夹id>" \
  --target apple-music
```

---

## 安装（分享给别人时看这里）

这个仓库同时是一个 Claude Code skill。装好之后可以直接 `/bili-music`。

```bash
git clone <repo> ~/Dev/bili-music
cd ~/Dev/bili-music

brew install ffmpeg                 # 必需：下载与转封装
python3 -m pip install -e .         # 装 bilimusic 命令

ln -s "$PWD" ~/.claude/skills/bili-music    # 可选：注册成 /bili-music

cp sources.txt.example sources.txt   # 填上自己的收藏夹链接
```

只有 macOS 的 Apple Music 交付需要 macOS；下载与打标签在任何平台都能跑。

输出目录默认 `~/Music/BiliMusic/`，用环境变量 `BILIMUSIC_HOME` 可以改。

---

## 在腾讯 WorkBuddy 上安装（面向不会写代码的用户）

WorkBuddy 是腾讯的桌面版 AI Agent，技能格式与 Claude Code / OpenClaw 通用，
所以这个仓库可以直接当技能包装进去。

### 先说清楚：三步里最难的是第二步

| 步骤 | 难度 | 说明 |
|---|---|---|
| ① 装 WorkBuddy | 很简单 | 官网下载，微信/QQ 扫码登录 |
| ② **装底层工具**（Python + ffmpeg） | **这步是门槛** | 技能只是"说明书"，真正干活的是这个命令行工具 |
| ③ 放入技能包 | 很简单 | 拖一个文件夹进去 |

**只做 ① 和 ③ 是不够的**——AI 会读懂该做什么，但机器上没有 `bilimusic` 命令，
它会报 `command not found`。这一点很多技能包的说明里不写，特意在这里说明白。

### 第一步：装 WorkBuddy

1. 打开 <https://workbuddy.tencent.com>
2. 下载对应系统的安装包（Windows / macOS），双击安装
3. 用微信、企业微信或 QQ 扫码登录
4. 首次启动会让你授权一个「工作目录」，选一个你放文件的文件夹即可

### 第二步：装底层工具（复制粘贴就行）

打开「终端」（macOS 里按 `⌘ + 空格`，输入 `终端` 回车），把下面整段粘进去按回车：

```bash
# 装 Homebrew（如果已经装过会自动跳过）
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# 装 ffmpeg（音频处理，必需）
brew install ffmpeg git

# 下载本工具并安装
git clone <这个仓库地址> ~/Dev/bili-music
cd ~/Dev/bili-music
python3 -m pip install -e .
```

**装完怎么确认成功了？** 在终端里输入 `bilimusic info` 回车。
看到一段 JSON（里面有 `is_login` 字样）就是成功了。
如果显示 `command not found: bilimusic`，说明最后一步没成功，把报错整段发给 AI 让它帮你看。

> 💡 其实不用自己敲：把上面这段直接发给 WorkBuddy，让它「帮我执行这些命令」，
> 它有 Bash 沙箱，可以代劳，出错了也会自己排查。这是比自己敲更省事的做法。

### 第三步：放入技能包

**方法 A —— 拖进去（推荐）**

WorkBuddy 界面里找到「技能 / Skills」→「上传技能」→
把 `~/Dev/bili-music` 整个文件夹拖进去。

**方法 B —— 直接复制到技能目录**

```bash
mkdir -p ~/.workbuddy/skills
ln -s ~/Dev/bili-music ~/.workbuddy/skills/bili-music
```

（用 `ln -s` 做软链接的好处：以后 `git pull` 更新仓库，技能自动跟着更新。
不想用软链接就把 `ln -s` 换成 `cp -r`。）

### 装好之后怎么用

直接跟 WorkBuddy 说人话就行，不用记命令：

> 把我 B 站「AI 音乐」收藏夹里的歌下下来，导进 Apple Music

或者直接甩个链接给它：

> https://space.bilibili.com/xxx/favlist?fid=xxx 这个收藏夹做成歌单

它会读 `SKILL.md`，问你要交付到哪个音乐 App，然后自己把命令跑完。

### ⚠️ 未经我验证的部分

**我没有在 WorkBuddy 里实际安装并运行过这个技能。** 上面的步骤依据是：

- 技能目录 `~/.workbuddy/skills/`、`SKILL.md` + YAML frontmatter 的格式要求、
  「上传技能」的导入方式、以及与 OpenClaw 技能格式兼容 —— 来自
  [WorkBuddy 官方文档与社区指南](https://segmentfault.com/a/1190000048124226)
- 本技能在 **Claude Code 上是实测跑通的**（macOS，Apple Music 全流程）

两个**可能不成立**的点，装的时候留意：

1. WorkBuddy 的 Bash 沙箱是否允许调用系统里装的 `bilimusic` 和 `ffmpeg`。
   如果沙箱是隔离的，第二步装的东西技能可能够不着。
2. Windows 上**没有 Apple Music 的 AppleScript 接口**，`--target apple-music` 不可用，
   只能用 `netease` / `qq-music` / `folder`。

装的过程中卡住了，把报错整段发给 AI —— 排错所需的全部信息都写在 `SKILL.md` 里了。

---

## 交付目标：三者能力**不一样**，别混为一谈

| 目标 | `--target` | 能做到什么 | 为什么 |
|---|---|---|---|
| Apple Music | `apple-music` | **全自动建歌单** | Music.app 有官方 AppleScript 词典 |
| 网易云音乐 | `netease` | 备好文件夹 + 指路，歌单手动建一次 | 客户端不提供任何脚本接口 |
| QQ 音乐 | `qq-music` | 同上 | 实测 Info.plist 里既无 `OSAScriptingDefinition` 也无 `NSAppleScriptEnabled` |
| 纯文件夹 | `folder` | 只出文件 + m3u8 | 给 Doppler / VLC / U 盘 |

逗号分隔可同时交付：`--target apple-music,qq-music`

**两条路故意没做**，别提 PR：

1. **System Events 点界面**——要辅助功能权限、依赖中文控件名、客户端一改版就碎。
   分享给别人的技能不该这样。
2. **逆向云盘上传 API**——要用户的登录 cookie、未公开、随时变。
   别人装这个技能时不该被要求交出账号。

想为自己一个人接受这份脆弱性，那属于本地 fork，不属于这个仓库。

---

## 快速开始

```bash
cd ~/Dev/bili-music

# 1. 下载 + 打标签 + 生成歌单（默认输出到 ~/Music/BiliMusic/<收藏夹名>）
python3 -m bilimusic sync "https://space.bilibili.com/<mid>/favlist?fid=<fid>"

# 2. 检查 tracks.tsv，改掉解析错的歌手/歌名，然后重新打标签
python3 -m bilimusic retag --out "$HOME/Music/BiliMusic/<收藏夹名>"

# 3. 导入 Apple Music，建同名歌单
python3 -m bilimusic import --out "$HOME/Music/BiliMusic/<收藏夹名>"
```

`sync` 可以反复跑：已下载的会跳过，只补新收藏的。

---

## 支持的来源

| 形式 | 例子 |
|---|---|
| 收藏夹 URL | `https://space.bilibili.com/<mid>/favlist?fid=<fid>` |
| 收藏夹 ID | `987654321` |
| 收藏夹短链 | `https://www.bilibili.com/medialist/detail/ml987654321` |
| 合集 | `.../channel/collectiondetail?sid=12345` |
| 系列 | `.../channel/seriesdetail?sid=999` |
| 单个视频 | `BV1dcui6DEDb` |

---

## 音质

工具**永远取服务器给的最高档**，并且**不转码 AAC**——B 站的 DASH 音频本来就是
MP4 容器里的 AAC，直接 stream copy 成 `.m4a`，与源比特完全一致。

每首歌下载时会打印实际拿到的档位：

```
+ [01] 周杰伦 - 一路向北
     streams: 66k, 100k, 185k -> taking 185k (mp4a.40.2)
```

优先级：**FLAC 无损 > 最高码率 AAC**。

- FLAC（Hi-Res，档位 30251）会转成 **ALAC** 而不是 AAC —— Apple Music 根本不认 FLAC，
  ALAC 是无损且原生支持，这样 Hi-Res 源全程无损。
- Dolby EC-3（档位 30250）**默认跳过**：B 站上能放，但 Apple Music 的资料库上传不收这个编码，
  拿了等于白拿。确实想要就加 `--allow-dolby`。

### 匿名 vs 登录

**实测（2026-08-12，匿名）**：该收藏夹的视频最高只给到档位 30280，约 170–185 kbps AAC，
`dash.flac` 字段不存在、`dolby.type=0`。

标题里写「Suno Hi-Res 音质」的那几条，是 UP 主的宣传词，**不是** B 站的 Hi-Res 音轨。

⚠️ **未验证的部分**：B 站的 Hi-Res / 杜比音轨是大会员专属。匿名请求究竟是
「这些视频本来就没有无损音轨」还是「有但不返回给匿名用户」，只用匿名数据分不出来。
要确认就带大会员 cookie 再跑一次，对比打印出来的档位列表：

```bash
python3 -m bilimusic --browser chrome sync <URL> --limit 1
```

---

## Cookie（多数情况用不上）

公开收藏夹**完全不需要登录**。cookie 只在两种情况有用：

1. 私密收藏夹
2. 想拿大会员专属的 Hi-Res / 杜比音轨

```bash
# 从浏览器直接读（需要该 profile 登录过 B 站）
python3 -m bilimusic --browser chrome sync <URL>

# 或者用导出的 cookies.txt（Netscape 格式）
python3 -m bilimusic --cookies ~/bili-cookies.txt sync <URL>

# 确认当前是不是登录态
python3 -m bilimusic --browser chrome info
```

---

## 元数据解析

B 站标题是装饰性的，不是结构化的。解析规则全部来自真实标题，不是拍脑袋想的
（见 `tests/test_titles.py`，16 条真实数据当回归测试用）：

| 原标题 | → 歌手 | → 歌名 |
|---|---|---|
| `周杰伦《一路向北》CITYPOP蒸汽波COVER迷幻波` | 周杰伦 | 一路向北 |
| `【摇滚现场】下雨天-Suno Hi-Res音质` | *(UP 主)* | 下雨天 |
| `[SUNO V5] 我落泪情绪零碎 Neo soul Cover (原唱: 周杰伦)` | 周杰伦 | 我落泪情绪零碎 |
| `【Suno ai】温岚-夏天的风（但是citypop&funk风味版）` | 温岚 | 夏天的风 |
| `【SUNO V5】跳楼机-黑人福音跳楼版` | *(UP 主)* | 跳楼机 |

最后两条是同一个陷阱的两面：`-` 前面既可能是歌手（温岚）也可能是歌名（跳楼机）。
判据是**右半边是不是曲风描述**——「黑人福音跳楼版」含曲风词 → 是噪声；
「夏天的风」不含 → 那左边就是歌手。

### 解析不出来的怎么办

解析器拿不准时会把那条标成 `review=yes` 并在结尾列出来。改 `tracks.tsv` 的
`artist` / `title` / `album` 三列，然后：

```bash
python3 -m bilimusic retag --out "$HOME/Music/BiliMusic/<收藏夹名>"
```

会重写标签、按新名字重命名文件、重新生成 m3u8。

该收藏夹 16 条里有 2 条注定要人工改：

- `Playlist ｜旧碟慢放・经典R&B` —— 这是个合辑视频，不是单曲
- `我可以申请参加歌手踢馆赛吗？ #我是歌手 #你要的全拿走 #胡彦斌` —— 歌名只出现在 hashtag 里

---

## 一键刷新（日常就用这个）

```bash
~/Dev/bili-music/refresh.sh
```

同步 `sources.txt` 里的全部来源 → 只下新收藏的 → 打标签 → 导入 Apple Music。
反复跑是安全的：已下载的跳过，已导入的也跳过。

```bash
./refresh.sh --dry-run        # 只看会下什么
./refresh.sh --no-music       # 不碰 Apple Music
./refresh.sh "<B站链接>"       # 一次性来源，不改 sources.txt
```

要长期跟踪一个新收藏夹，把链接加进 `~/Dev/bili-music/sources.txt`。
Claude Code 里也可以直接 `/bili-music`。

---

## 两条导入通道

| 方式 | 建歌单 | 需要自动化权限 |
|---|---|---|
| `--method applescript`（默认） | ✅ 自动建 | ✅ 需要 |
| `--method auto-add` | ❌ 手动导一次 m3u8 | ❌ 不需要 |

默认走 AppleScript；失败会**自动回退**到 auto-add，这样无人值守跑也能把歌进库，
只剩建歌单一步要手动。

### ⚠️ AppleEvent 超时 = 权限没给，不是 Music 坏了

2026-08-13 踩过：授权前，**所有** AppleEvent 都 -1712 超时（连 `player state` 都是），
重启 Music 无效，但它能自己消费「自动添加」文件夹。授权后同一个查询 0.11 秒返回。

**缺少自动化授权的表现是超时，不是 -1743「不被允许」。** 别因为没看到 -1743
就排除权限问题——当时就是这么误判的，白绕了一大圈。

修复：系统设置 → 隐私与安全性 → 自动化 → 勾上跑终端那个 app 下面的 Music。

工具现在会先发一个 10 秒健康探针（`playlist.music_responds`），不应答就立刻回退，
不会像早期版本那样干等一小时。

### ⚠️ 重复导入的坑（已修，别改回去）

auto-add 是把文件拷进 Music 的「自动添加」文件夹，**Music 消费完就把文件删了**。
所以「文件还在不在那个文件夹」**不能**用来判断「是不是已经导过」——
第一版就是这么判的，重复跑一次就在资料库里生成了 16 个重复条目。

现在以 `state.json` 里的 `imported_at` 为准。要强制重导用 `--force`（会产生重复，慎用）。

清理已经产生的重复：Music → 文件 → 资料库 → **显示重复项目**
（按住 Option 变成「显示完全重复的项目」，更准）。

---

## Apple Music：能不能在车里听

⚠️ **这一步有前提，工具管不了：**

导入只是把文件加进 Mac 上的 Music.app 资料库。要让它出现在**车里的 iPhone** 上，
需要 **Apple Music 订阅** + 两端都打开**「同步资料库」**
（Mac：Music → 设置 → 通用 → 同步资料库；iPhone：设置 → 音乐 → 同步资料库）。
打开后本地文件会上传到 iCloud 音乐库，iPhone 才能看到。

没有订阅的话，可选：用数据线同步到 iPhone，或者换个支持本地文件的播放器
（Doppler、VLC 都行），把 `~/Music/BiliMusic/AI 音乐/` 整个拷进去。

首次导入 macOS 会弹自动化权限。拒绝了的话去
系统设置 → 隐私与安全性 → 自动化，把终端对 Music 的开关打开。

---

## 输出目录长什么样

```
~/Music/BiliMusic/AI 音乐/
├── 01 - 周杰伦 - 一路向北.m4a
├── 02 - Agroce - 你那么爱她.m4a
├── ...
├── playlist.m3u8          # 相对路径，整个目录可以直接搬走
├── tracks.tsv             # 人工复核用，改完跑 retag
├── state.json             # 增量下载的记录，删了会重下
└── .covers/               # 裁成正方形的封面
```

写入的标签：`title` / `artist` / `album` / `albumArtist` / `genre=AI Cover` /
`track number` / `year` / `comment=源视频链接` / 封面。

**albumArtist 统一设成收藏夹名**是故意的：Apple Music 按 albumArtist 分组，
不统一的话 16 首歌会在 CarPlay 里散成十几个单曲专辑。

---

## 常用参数

```
--limit N          只处理前 N 个
--dry-run          只看解析结果，不下载
--force            重下已有的
--album NAME       自定义专辑名（默认用收藏夹标题）
--out DIR          自定义输出目录
--allow-dolby      接受杜比音轨（Apple Music 传不上去）
--add-to-music     下完直接导入 Apple Music
--delay SECONDS    API 间隔，默认 0.8（调低容易触发风控）
```

---

## 实现说明

**为什么不用 yt-dlp 取流。** 2026-08-12 实测，yt-dlp 2026.06.09 在这台机器上请求
B 站 `playurl` 会吃 **HTTP 412（风控）**，加 `--cookies-from-browser` 和
`--impersonate chrome` 都没用。而自己预热 session 拿 buvid3 + 手写 WBI 签名的请求
200 通过。所以工具直接调 B 站 API，只在 `--browser` 读 cookie 时用到 yt-dlp。

直接调 API 还有个好处：能看到服务器给出的**全部**音频档位，才能确定真的取到了最高的那档。

**代价**：B 站改 API 就得自己修，没有社区帮忙。改动集中在 `bilimusic/bili.py`。
如果哪天全线 412，先试 `--delay 2`，再检查 WBI 签名是否还有效。

**ffmpeg 输出必须校验。** ffmpeg 可能退出码 0 但写出一个空文件。
`audio.py` 每次下完都用 ffprobe 验时长，短于源时长一半就判定失败、换备用 CDN 重试。

### 模块

| 文件 | 职责 |
|---|---|
| `bilimusic/bili.py` | B 站 API：预热、WBI 签名、收藏夹/合集枚举、playurl |
| `bilimusic/titles.py` | 标题 → (歌手, 歌名) |
| `bilimusic/audio.py` | 选流 + ffmpeg 下载 + 完整性校验 |
| `bilimusic/tagging.py` | MP4 标签、封面裁方 |
| `bilimusic/playlist.py` | m3u8 + Music.app AppleScript |
| `bilimusic/cli.py` | 命令编排、状态、tracks.tsv |

### 测试

```bash
python3 -m pytest tests -q
```

依赖：`requests`、`mutagen`、`ffmpeg`/`ffprobe`（`brew install ffmpeg`），
`yt-dlp` 可选（只用于 `--browser` 读 cookie）。
