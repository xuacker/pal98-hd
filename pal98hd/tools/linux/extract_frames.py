#!/usr/bin/env python3
# 把资源包里的 frames.mp4 拆成引擎要的 NNNN.jpg（从 0 起）。
#
# 背景：开场/片尾视频（avi/<段>/）和过场动画（rng/<段>/）的高清帧在发行包里
# 存成 frames.mp4。iOS/安卓装机时自动拆帧（PALInstaller.inc / InstallActivity），
# Linux 没有装机步骤，不拆则视频和过场回落原版 288x180 像素。
# 引擎读取路径：video_gpu.c VIDEO_HD_AVIFrame / VIDEO_HD_RNGFrame。
#
# 用法: python3 extract_frames.py <hd2d_pack目录>
# 依赖: ffmpeg
# 可续跑：目录里已有 NNNN.jpg 则跳过。
import os, sys, subprocess, glob
from concurrent.futures import ThreadPoolExecutor

def extract(mp4):
    d = os.path.dirname(mp4)
    if glob.glob(os.path.join(d, "[0-9][0-9][0-9][0-9].jpg")):
        return f"skip {d}"
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", mp4, "-start_number", "0",
                        "-q:v", "2", os.path.join(d, "%04d.jpg")],
                       capture_output=True, timeout=600)
    n = len(glob.glob(os.path.join(d, "[0-9][0-9][0-9][0-9].jpg")))
    if r.returncode != 0:
        return f"FAIL {d}: {r.stderr.decode()[:200]}"
    return f"ok {d}: {n} frames"

def main():
    if len(sys.argv) != 2:
        sys.exit(f"用法: {sys.argv[0]} <hd2d_pack目录>")
    root = os.path.abspath(sys.argv[1])
    mp4s = sorted(glob.glob(f"{root}/avi/*/frames.mp4") + glob.glob(f"{root}/rng/*/frames.mp4"))
    print(f"{len(mp4s)} videos", flush=True)
    fails = 0
    with ThreadPoolExecutor(4) as ex:
        for msg in ex.map(extract, mp4s):
            print(msg, flush=True)
            if msg.startswith("FAIL"):
                fails += 1
    print("ALL_DONE" if not fails else f"DONE_WITH_{fails}_FAILURES", flush=True)
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    main()