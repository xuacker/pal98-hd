#!/usr/bin/env python3
# 把移动端高清资源包转成 Linux 引擎可读格式（引擎源码不用改）：
#   *.webp -> *.png  (Pillow, 无损保 alpha; 精灵/法线深度块/界面图)
#   *.avif -> *.jpg  (ImageMagick, q88, -alpha off 保留 RGB; 透明度由引擎读同名 .a.png)
#
# 背景：Linux 版没有 PAL_HAS_PLATFORM_IMAGE（只有 iOS/安卓有系统解码器），
# 引擎只认 stb_image 支持的 PNG/JPG。发行包 hd2d_pack 里精灵是 WebP、
# 地图整景块是 AVIF（YUV444），不转换则全部回落原版像素。
#
# 用法: python3 convert_pack.py <hd2d_pack目录>
# 依赖: python3-pil (WebP), imagemagick (AVIF, 经 libheif/dav1d)
# 可续跑：目标已存在则跳过。失败清单写到 <hd2d_pack目录>/../convert_errors.txt。
import os, sys, subprocess
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from PIL import Image

def webp_to_png(src):
    dst = src[:-5] + ".png"
    if os.path.exists(dst):
        return None
    try:
        im = Image.open(src)
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
        im.save(dst, "PNG")
        return None
    except Exception as e:
        return f"{src}: {e}"

def avif_to_jpg(src):
    dst = src[:-5] + ".jpg"
    if os.path.exists(dst):
        return None
    try:
        r = subprocess.run(["convert", src, "-alpha", "off", "-quality", "88", dst],
                           capture_output=True, timeout=120)
        if r.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) == 0:
            return f"{src}: {r.stderr.decode()[:200]}"
        return None
    except Exception as e:
        return f"{src}: {e}"

def main():
    if len(sys.argv) != 2:
        sys.exit(f"用法: {sys.argv[0]} <hd2d_pack目录>")
    root = os.path.abspath(sys.argv[1])
    jobs = max(1, (os.cpu_count() or 4) - 2)
    webps, avifs = [], []
    for dirpath, _, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            if f.endswith(".webp"):
                webps.append(p)
            elif f.endswith(".avif"):
                avifs.append(p)
    print(f"webp={len(webps)} avif={len(avifs)} jobs={jobs}", flush=True)
    errors = []
    done = 0
    with ProcessPoolExecutor(jobs) as ex:
        for err in ex.map(webp_to_png, webps, chunksize=64):
            done += 1
            if err:
                errors.append(err)
            if done % 5000 == 0:
                print(f"webp {done}/{len(webps)}", flush=True)
    print(f"webp done, errors={len(errors)}", flush=True)
    done = 0
    with ThreadPoolExecutor(jobs) as ex:
        for err in ex.map(avif_to_jpg, avifs):
            done += 1
            if err:
                errors.append(err)
            if done % 5000 == 0:
                print(f"avif {done}/{len(avifs)}", flush=True)
    print(f"avif done, errors={len(errors)}", flush=True)
    errfile = os.path.join(os.path.dirname(root), "convert_errors.txt")
    with open(errfile, "w") as f:
        f.write("\n".join(errors))
    print("ALL_DONE" if not errors else f"DONE_WITH_{len(errors)}_ERRORS (见 {errfile})", flush=True)
    sys.exit(1 if errors else 0)

if __name__ == "__main__":
    main()