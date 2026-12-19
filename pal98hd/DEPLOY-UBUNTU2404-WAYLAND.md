# Ubuntu 24.04 (Wayland) 编译部署完整记录

2026-12-19 实测通过：高清场景、高清开场视频、高清过场、现代界面、灯光、存档全部正常。
本文是本次部署的完整过程，**全新 Ubuntu 24.04 桌面照做可复现**。引擎源码零改动，新增的只有 `pal98hd/tools/linux/` 三个辅助脚本。

**验证基线**：引擎 commit `182224c`（本文档与脚本见 tag `ubuntu2404-wayland-v1`）；资源包 `pal98pak.json` 版本 `3f93bbd240f5`（1.8G，89709 文件）。

**前置条件**：
- Ubuntu 24.04 桌面（Wayland 或 X11 会话均可），`echo $XDG_SESSION_TYPE` 查看。
- 磁盘剩余 **≥ 12G**（资源包 1.8G + 解包 3.5G + 转换增量 ~2G + SDL 源码与构建 ~1.5G）。
- 显卡有 Vulkan 驱动（AMD/Intel 用 Mesa，NVIDIA 用专有驱动；见第 2 节验证）。
- 资源包 `仙剑98高清资源包.pal98pak` **单独分发，不在 git 里**（版权与体积原因，见 `pal98hd/README.md`）：从项目发布页/网盘获取（渠道见 HANDOFF.md「上站」节），本文假设已放在 `~/Downloads/`。
- 能访问 GitHub（直连或代理；中国大陆网络可能需要代理，本文用 `socks5h://127.0.0.1:1080`，**没有代理就去掉所有 `-c http.proxy=...`**）。
- 全程约 15–25 分钟（16 核机器；转换步骤占大头）。

## 0. 结论速览

| 项 | 结果 |
|---|---|
| 系统 | Ubuntu 24.04.2，Wayland 会话，内核 6.18（liquorix） |
| 硬件 | Lenovo Legion R7000P 2020H：Ryzen 7 4800H（RADV Renoir 核显）+ RTX 2060（NVIDIA 595.112.07），16 线程 |
| 编译器 | gcc 13.3.0，cmake 3.28.3（24.04 仓库默认版本） |
| SDL | 官方 3.4.22（子模块锁定 SHA `4efb4a0d`）+ 本仓库 `patches/sdl/` 补丁，静态编译 |
| 渲染 | SDL_GPU **Vulkan** 后端，Wayland 原生（`SDL_VIDEODRIVER=wayland`） |
| 高清 | 4×，6160 张高清图、2601 字形、UI 层就绪；地图整景块 + 灯光正常 |

关键适配（Linux 与 iOS/安卓的差异，**不做这三步画面就是原版像素**）：
1. 资源包精灵/法线块是 **WebP**、地图整景块是 **AVIF**——Linux 引擎没有平台解码器（`PAL_HAS_PLATFORM_IMAGE` 只在 iOS/安卓定义），需转成 PNG/JPG（第 5.2 节）。
2. 开场视频/过场的高清帧在包里是 **frames.mp4**——iOS/安卓装机时自动拆 jpg 帧，Linux 需手动用 ffmpeg 拆（第 5.3 节）。
3. `scripts` 子模块的相对 URL 在本 fork 下不存在，要重写到 sdlpal 官方（CI 里也是这么做的，第 1 节）。

## 0.1 快速复现命令清单（TL;DR）

全新机器从装依赖到启动的完整命令（细节与排错见后续各节）：

```bash
# 1) 依赖（第 2 节）
sudo apt-get update
sudo apt-get install -y build-essential cmake pkg-config git unzip \
  libx11-dev libxrandr-dev libxext-dev libxcursor-dev libxfixes-dev libxi-dev \
  libxss-dev libxtst-dev libxkbcommon-dev libwayland-dev wayland-protocols \
  libegl1-mesa-dev libgl1-mesa-dev libgles2-mesa-dev libdbus-1-dev libudev-dev \
  libdrm-dev libgbm-dev libpulse-dev libasound2-dev libdecor-0-dev libfltk1.3-dev \
  libvulkan1 mesa-vulkan-drivers vulkan-tools python3-pil imagemagick ffmpeg
vulkaninfo --summary | grep -A3 Devices:   # 必须能看到 GPU；NVIDIA 见第 2 节

# 2) 源码与子模块（第 1、3 节；有代理才加 -c http.proxy=...）
git clone https://github.com/jhaizhou-ops/pal98-hd && cd pal98-hd
git config submodule.scripts.url https://github.com/sdlpal/scripts.git
git submodule update --init --depth 1 3rd/SDL scripts
sh patches/sdl/apply.sh

# 3) 编译 SDL3 + sdlpal（第 3、4 节，约 3–5 分钟）
cd 3rd/SDL
cmake -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TEST_LIBRARY=OFF \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX=$HOME/.local/sdl3-pal98 \
      -S. -Bbuild_sdl3 -G "Unix Makefiles"
cmake --build build_sdl3 -j$(nproc) && cmake --install build_sdl3
cd ../../unix
PKG_CONFIG_PATH=$HOME/.local/sdl3-pal98/lib/pkgconfig make -j$(nproc)
cd ..

# 4) 资源包：解包 + 格式转换 + 视频拆帧（第 5 节，约 10–15 分钟）
mkdir -p ~/pal98-play/pak && (cd ~/pal98-play/pak && unzip -q ~/Downloads/仙剑98高清资源包.pal98pak)
python3 pal98hd/tools/linux/convert_pack.py ~/pal98-play/pak/hd2d_pack
python3 pal98hd/tools/linux/extract_frames.py ~/pal98-play/pak/hd2d_pack

# 5) 配置（第 6 节；$HOME 自动展开，无需手改路径）
cat > ~/pal98-play/sdlpal.cfg <<EOF
GamePath=$HOME/pal98-play/pak/game
SavePath=$HOME/pal98-play/save
MessageFileName=pal98_chs.msg
LogFileName=sdlpal.log
LogLevel=1
CD=NONE
Music=RIX
EnableGPU=1
KeepAspectRatio=1
FullScreen=0
LaunchSetting=0
WindowWidth=1280
WindowHeight=800
EOF

# 6) 启动（第 6 节）
pal98hd/tools/linux/run.sh ~/pal98-play
```

## 1. 拉取源码

```bash
# 直连：
git clone https://github.com/jhaizhou-ops/pal98-hd
# 或走 SOCKS 代理（本次部署用的方式）：
git -c http.proxy=socks5h://127.0.0.1:1080 clone https://github.com/jhaizhou-ops/pal98-hd
cd pal98-hd
```

子模块（`--depth 1` 浅 fetch，GitHub 支持按锁定 SHA 浅拉）：

```bash
# scripts 子模块 .gitmodules 里是相对路径 ../scripts.git（指向 fork 名下，不存在）。
# 重写到 sdlpal 官方（与 .github/workflows/linux.yml 的做法一致），只改本地 .git/config：
git config submodule.scripts.url https://github.com/sdlpal/scripts.git
git submodule update --init --depth 1 3rd/SDL scripts
# 走代理时：git -c http.proxy=socks5h://127.0.0.1:1080 submodule update --init --depth 1 3rd/SDL scripts
```

- `3rd/SDL`：锁定 SHA `4efb4a0d95e8187a77f2574d197e6843e483c5bf`（官方 release-3.4.22）。
- `scripts`：提供 `gengitrev`（Makefile 生成版本号用）。
- `3rd/googletest` 只有单元测试要、`3rd/mingw-std-threads` 只有 Windows 要，Linux 部署可不拉（已验证不影响 `make` 默认目标）。

## 2. 安装依赖

```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential cmake pkg-config git unzip \
  libx11-dev libxrandr-dev libxext-dev libxcursor-dev libxfixes-dev libxi-dev \
  libxss-dev libxtst-dev libxkbcommon-dev libwayland-dev wayland-protocols \
  libegl1-mesa-dev libgl1-mesa-dev libgles2-mesa-dev libdbus-1-dev libudev-dev \
  libdrm-dev libgbm-dev libpulse-dev libasound2-dev libdecor-0-dev libfltk1.3-dev \
  libvulkan1 mesa-vulkan-drivers vulkan-tools \
  python3-pil imagemagick ffmpeg
```

（以上包名均在 24.04 仓库验证存在。本次机器大部分已装，实际补装的是 `libxss-dev libdecor-0-dev libfltk1.3-dev`。）

各项用途：
- `build-essential cmake pkg-config git`：编译工具链（**全新系统必装**）。
- X11/Wayland/EGL/GL/GLES/dbus/udev/drm/gbm/pulse/alsa 开发包：SDL3 编译依赖（与 CI `linux.yml` 一致）。
- `libdecor-0-dev`：Wayland 客户端装饰（窗口边框）。
- `libfltk1.3-dev`：可选，启动设置页；没有也能编（本次部署用 cfg + 环境变量，不依赖它）。
- `libvulkan1 mesa-vulkan-drivers vulkan-tools`：Vulkan 运行时（AMD/Intel）。**NVIDIA 显卡装专有驱动**（`ubuntu-drivers devices` 查看推荐，`sudo ubuntu-drivers install` 或「附加驱动」里装；本次为 595.112.07），驱动自带 Vulkan ICD。
- `python3-pil`（WebP 解码）、`imagemagick`（AVIF 解码，经 libheif/dav1d）、`ffmpeg`（mp4 拆帧）：资源包转换用。

**装完必须验证 Vulkan**（高清层的硬前提）：

```bash
vulkaninfo --summary | sed -n '/Devices:/,+8p'
```

能看到 `deviceName`（如 AMD Radeon Graphics / NVIDIA GeForce RTX 2060）才行。
看不到设备 → 驱动没装好，先解决驱动；没有 Vulkan 的机器只能玩原版画面（引擎会弹窗提示）。

## 3. SDL 补丁 + 编译 SDL3（静态）

```bash
sh patches/sdl/apply.sh        # 0000 macOS GL FBO + 0001 iOS 模拟器 Metal，Linux 无副作用，可重复跑
cd 3rd/SDL
cmake -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TEST_LIBRARY=OFF \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DCMAKE_INSTALL_PREFIX=$HOME/.local/sdl3-pal98 \
      -S. -Bbuild_sdl3 -G "Unix Makefiles"
cmake --build build_sdl3 -j$(nproc)     # 16 核约 2–3 分钟
cmake --install build_sdl3
cd ../..
```

SDL_GPU 的 Vulkan 头文件 SDL 自带，编译不需要额外 Vulkan 开发包。

## 4. 编译 sdlpal

```bash
cd unix
PKG_CONFIG_PATH=$HOME/.local/sdl3-pal98/lib/pkgconfig make -j$(nproc)   # 约 1 分钟
```

产物 `unix/sdlpal`（约 27M，静态链 SDL3）。注意：
- Makefile 走 `pkg-config sdl3`，**`PKG_CONFIG_PATH` 必须指向第 3 节的安装前缀**（报 `SDL3/SDL.h: No such file` 就是没设）。
- `../scripts/gengitrev` 生成版本号（所以 scripts 子模块必须在）。
- 报 `far` 撞 Windows 宏之类错误只出现在 MinGW，Linux 无此问题。

## 5. 资源包处理（关键步骤）

资源包 `仙剑98高清资源包.pal98pak`（1.8G，**store 方式 zip**，89709 个文件；`pal98pak.json` 版本 `3f93bbd240f5`）：
- `game/`：PAL98 原始数据（*.mkf、1–6.AVI、pal98_chs.msg、MSG_chs.txt 等，585 文件）
- `hd2d_pack/`：高清美术（指纹 WebP 精灵 6232、AVIF 地图块 37290、.a.png 透明度、ui/、fx/、glyphs.png/.tsv、avi/ 与 rng/ 的 frames.mp4）

### 5.1 解包

```bash
mkdir -p ~/pal98-play/pak && cd ~/pal98-play/pak
unzip -q ~/Downloads/仙剑98高清资源包.pal98pak
cd -
```

### 5.2 图像格式转换（WebP→PNG，AVIF→JPG）

引擎读取规则（`video_gpu_hd.inc`）：
- 精灵/头像/整幅画：`HD_ImageLoad` 先找 `<指纹>.png`，非平台解码器 builds 不会再找 `.webp`。
- 地图整景块：非平台 builds 只扫 `*.png` / `*.jpg`；`.jpg` 配同名 `.a.png` 灰度透明度（与 iOS 装机转换同逻辑）。
- 法线深度块（`map/<图>/g/`）：认 `*.png`。

```bash
python3 pal98hd/tools/linux/convert_pack.py ~/pal98-play/pak/hd2d_pack
```

脚本内部：WebP→PNG 用 Pillow（进程池，无损保 alpha）；AVIF→JPG 用 ImageMagick
`convert x.avif -alpha off -quality 88 x.jpg`（`-alpha off` 保留 RGB，透明度交给引擎读 `.a.png`）。
可续跑（目标存在即跳过），失败写 `~/pal98-play/convert_errors.txt`。
本次 43265 WebP + 37290 AVIF 全部成功，0 错误，约 6–10 分钟；转换后 hd2d_pack 约 4.8G。
**结束时必须看到 `ALL_DONE`**；有错误先看 convert_errors.txt（常见原因：Pillow 缺 WebP、ImageMagick 缺 HEIC/AVIF 委托库）。

### 5.3 视频/过场拆帧（frames.mp4 → NNNN.jpg）

引擎读 `avi/<段>/NNNN.jpg`（`VIDEO_HD_AVIFrame`）和 `rng/<段>/NNNN.jpg`（`VIDEO_HD_RNGFrame`），从 0 起。
包里只有 mp4（iOS/安卓装机时拆帧，Linux 没有这一步）：

```bash
python3 pal98hd/tools/linux/extract_frames.py ~/pal98-play/pak/hd2d_pack
```

内部 `ffmpeg -i frames.mp4 -start_number 0 -q:v 2 %04d.jpg`，约 2–3 分钟。本次拆出：
- avi/2（开场，920 帧）、avi/3（517）、avi/4（200）、avi/5（2294），1280×720 高清重制
- rng/0000–0011 共 1476 帧（超分高清过场；0006/0010 另带 plate.jpg 宽底板，包里已有）

**不做这一步的症状：开场视频、过场动画是原版 288×180 像素，而游戏场景是高清**——本次部署最初遇到的「还是原版画面」就是这个原因（启动后先播 61 秒开场视频）。

预期内的例外：包里只有 avi/2–5 的高清帧，**片尾 6.avi 没有高清版，播放时是原版像素属正常**；软星商标片头（1.avi）本 fork 已跳过不播。

## 6. 配置与启动

生成 `~/pal98-play/sdlpal.cfg`（引擎从**当前目录**读 cfg，`PAL_PREFIX="./"`；`$HOME` 自动展开，**其他机器无需手改路径**）：

```bash
cat > ~/pal98-play/sdlpal.cfg <<EOF
GamePath=$HOME/pal98-play/pak/game
SavePath=$HOME/pal98-play/save
MessageFileName=pal98_chs.msg
LogFileName=sdlpal.log
LogLevel=1
CD=NONE
Music=RIX
EnableGPU=1
KeepAspectRatio=1
FullScreen=0
LaunchSetting=0
WindowWidth=1280
WindowHeight=800
EOF
```

要点：
- `EnableGPU=1` 必须：高清层只在 GPU 路径上（`video.c`：`gfUseGPU = fEnableGPU && !fEnableGLSL && bScaleScreen && VIDEO_GPU_Init()`）。
- `MessageFileName=pal98_chs.msg`：98 柔情版对话文件（包里 game/ 已带，steam2msg.py 产物）。
- `Music=RIX`：原版 RIX 音乐（MIDI 在部分平台退出时有坑，见 HANDOFF）。音频走 PipeWire/PulseAudio，桌面默认即可。
- 存档、画面设置（hd_settings.txt）、金手指（cheats.txt）都落在 SavePath（启动脚本自动建目录）。

启动（仓库内脚本，自动设环境变量并 cd 到游玩目录）：

```bash
pal98hd/tools/linux/run.sh ~/pal98-play
```

等价的手工命令：

```bash
cd ~/pal98-play
SDLPAL_HD_SCALE=4 SDLPAL_HD_ART=$PWD/pak/hd2d_pack SDLPAL_MODERN_UI=1 \
SDL_VIDEODRIVER=wayland /path/to/pal98-hd/unix/sdlpal
```

- `SDLPAL_MODERN_UI=1`：现代界面（战斗面板、国风对话框、网格菜单）。不设就是原版界面。
- 1280×800 窗口 = 16:10 → 画布 320×200，与原版布局逐像素一致；全屏改 `FullScreen=1`，宽屏会自适应扩画布（见 HANDOFF「自适应满屏」）。

**首次启动预期**：直接进高清开场视频（2.AVI 重制版，61 秒，1280×720）→ 主菜单（高清底图）→「新的游戏」→ 梦境/卧室场景（高清地图 + Q 版人物 + 现代对话框）。**空格/回车会跳过视频**（原版功能）；想确认高清开着，进场景后按 Tab 切换对比。

## 7. 验证

启动日志（`~/pal98-play/save/sdlpal.log`）应出现：

```
[WS] canvas 320x200, safe area at 0,0 (screen 1280x800)
SDL_GPU backend:vulkan
[HD] scale 4, 6160 pictures in .../hd2d_pack
[HD] 2601 glyphs
[HD] UI layer ready
```

进场景后：`[HD] map 12: 105 painted chunks, lighting on, lights day 2 / night 4`。
若出现 `[HD] art pack installed but HD layer is off` 或弹窗「不支持高清」，说明 GPU 没起来（回第 2 节查 Vulkan）。
若 pictures 数量明显少于 6160 或进场景没有 `painted chunks`，说明第 5.2/5.3 节转换没做或没做完。

无人值守截图（项目自带 autoplay，本次排查用的就是它；在仓库根目录执行）：

```bash
SDLPAL_AUTO_SLOT=0 SDLPAL_AUTO_SHOTS="9000:$HOME/pal98-play/diag/b.bmp" \
SDLPAL_AUTO_KEYS='search@500,0,10000' SDLPAL_AUTO_QUIT=11000 \
pal98hd/tools/linux/run.sh ~/pal98-play
```

（先 `mkdir -p ~/pal98-play/diag`。）`b.bmp` 是高清帧、`b.bmp.orig.bmp` 是同帧原版层。日志带命中统计
（如 `sprite hits 38, map tile hits 5290`）。数值判据（HANDOFF 同款）：
无高清时高清帧每个 4×4 块单色；本次实测单色块占比 12.3%（纯色区域）、
与原版 4× 放大平均像素差 24–45，确认是真高清。

## 8. 本次排查记录（坑）

1. **「还是原版画面」**：场景高清其实正常，用户看到的是开场 AVI——高清视频帧（jpg）没拆出来。
   拆帧后解决。判断方法：看日志有没有 `[HD] map N: X painted chunks`，有就说明场景高清正常。
2. **空格/回车会跳过 AVI**（原版功能，`aviplay.c` 里 `kKeyMenu|kKeySearch` 即终止播放）。
   调试时自动播放的 AVI 总「2 秒播完」，加事件日志发现是测试者按空格跳过（`type=768 key=32`），不是 bug。
3. **`SDLPAL_AUTO_AVI` 别和开场同时用**：不设 `SDLPAL_AUTO_SLOT` 时开机本来就在播 2.avi，
   AutoTick 再触发一次 `PAL_PlayAVI` 会嵌套共享 `gAVIPlayState`，播放状态互相踩。测试时先 `AUTO_SLOT=0` 跳过开场。
4. **文件名大小写**：引擎按小写找 `2.avi`/`abc.mkf`，包里是大写。Linux 大小写敏感，
   但 `util.c` 有 scandir + `SDL_strcasecmp` 回落查找，实测正常（上游 PR #5 修的是安卓另一处）。
5. **unix 的日志是追加的**（安卓每次启动清空），排查时注意区分多次运行的时间戳。
6. 调试用的临时日志（aviplay.c / input.c）已还原，**引擎源码与上游 fork 完全一致**。

## 9. 故障排查（其他机器可能遇到）

| 症状 | 原因与处理 |
|---|---|
| `vulkaninfo` 看不到设备 | 驱动没装：AMD/Intel 装 `mesa-vulkan-drivers`；NVIDIA 装专有驱动（第 2 节） |
| 弹窗「不支持高清」/ 日志 `HD layer is off` | GPU 设备建不起来。查 `save/sdlpal.log`；确认 `EnableGPU=1`；更新显卡驱动 |
| Wayland 下窗口异常/黑屏 | 老 NVIDIA 驱动对 Wayland 支持不全：改用 X11 会话，或手工启动时设 `SDL_VIDEODRIVER=x11`（run.sh 里写死了 wayland，用第 6 节手工命令替换） |
| 场景高清但视频/过场是像素 | 第 5.3 节拆帧没做；片尾 6.avi 无高清帧属预期 |
| 地图/人物是像素但界面高清 | 第 5.2 节转换没做完；看 convert_errors.txt |
| `convert` 报 not authorized | ImageMagick policy.xml 限制（24.04 默认不限制 AVIF；若被改过，检查 `/etc/ImageMagick-6/policy.xml`） |
| `SDL3/SDL.h: No such file` | 编译 sdlpal 时没设 `PKG_CONFIG_PATH`（第 4 节） |
| 子模块拉取失败 | scripts 的 URL 没重写（第 1 节）；网络问题加代理 |
| 中文文件名乱码/解包失败 | 确认 UTF-8 locale（`locale` 输出含 UTF-8）；用 unzip 或 Python zipfile |
| 没有声音 | 桌面 PipeWire/PulseAudio 正常即可；查日志音频设备行；cfg 里 `Music=RIX` 不依赖 MIDI |

## 10. 日常使用

| 操作 | 按键 |
|---|---|
| 移动/菜单 | 方向键 |
| 确认/对话/跳过视频 | 空格 / 回车 |
| 菜单/取消 | Esc |
| 高清 ↔ 原版 | Tab |
| CRT 复古滤镜 | C |
| 画面设置 / 金手指 | 系统菜单底部 |

- 启动：`pal98hd/tools/linux/run.sh ~/pal98-play`
- 存档：`~/pal98-play/save/*.rpg`
- **更新资源包后**：重新解包，再跑一遍 `convert_pack.py` 和 `extract_frames.py`（都可续跑，只处理新增）。
- 游玩目录（本次为 `~/pal98-play/`）：`pak/`（解包+转换后的资源）、`sdlpal.cfg`、`save/`、`diag/`（排查截图）。

## 11. 本次新增文件

| 文件 | 说明 |
|---|---|
| `pal98hd/DEPLOY-UBUNTU2404-WAYLAND.md` | 本文档 |
| `pal98hd/tools/linux/convert_pack.py` | WebP/AVIF → PNG/JPG 转换（可续跑、并行、失败清单） |
| `pal98hd/tools/linux/extract_frames.py` | frames.mp4 → NNNN.jpg 拆帧（avi + rng） |
| `pal98hd/tools/linux/run.sh` | 启动脚本（设高清/现代界面/Wayland 环境变量） |

引擎源码无改动；`3rd/SDL` 子模块内的补丁由 `patches/sdl/apply.sh` 管理（仓库既有机制）。

## 12. 复现检查清单

- [ ] `vulkaninfo --summary` 能看到 GPU
- [ ] `unix/sdlpal` 编译产物存在
- [ ] `convert_pack.py` 输出 `ALL_DONE`（43265 webp + 37290 avif，0 错误）
- [ ] `extract_frames.py` 输出 `ALL_DONE`（16 个视频：avi 4 + rng 12）
- [ ] `~/pal98-play/sdlpal.cfg` 存在且路径指向本机
- [ ] 启动日志有 `SDL_GPU backend:vulkan`、`[HD] scale 4, 6160 pictures`、`[HD] UI layer ready`
- [ ] 开场视频是高清画面（不细看可空格跳过；进场景后 Tab 对比确认）
- [ ] 进卧室后日志有 `[HD] map 12: 105 painted chunks, lighting on`
- [ ] 存档后 `save/1.rpg` 存在，重启可读取