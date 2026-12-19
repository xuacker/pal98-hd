#!/bin/bash
# 仙剑98高清重制 · Linux/Wayland 启动脚本
# 用法: run.sh <游玩目录>
# 游玩目录里应有 sdlpal.cfg 和 pak/（解包后的资源包：game/ + hd2d_pack/）。
# 二进制用本仓库 unix/sdlpal（先按 DEPLOY-UBUNTU2404-WAYLAND.md 编译）。
set -e
PLAY_DIR="${1:?用法: run.sh <游玩目录>}"
shift
PLAY_DIR="$(cd "$PLAY_DIR" && pwd)"
REPO_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
BIN="$REPO_ROOT/unix/sdlpal"
[ -x "$BIN" ] || { echo "未找到 $BIN，先编译（见 pal98hd/DEPLOY-UBUNTU2404-WAYLAND.md）"; exit 1; }
cd "$PLAY_DIR"
mkdir -p save
export SDLPAL_HD_SCALE=4
export SDLPAL_HD_ART="$PLAY_DIR/pak/hd2d_pack"
export SDLPAL_MODERN_UI=1
export SDL_VIDEODRIVER=wayland
exec "$BIN" "$@"