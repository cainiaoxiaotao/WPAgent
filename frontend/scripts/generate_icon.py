"""WPAgent 图标生成脚本

用法: python frontend/scripts/generate_icon.py

从 frontend/public/logo-circle.png 生成:
  - frontend/src-tauri/icons/icon.ico  — Windows 多尺寸图标 (10 sizes)
  - frontend/public/logo-avatar.png    — 聊天头像 (28x28)

策略:
  - 16-48px: BMP/DIB 格式（兼容性最佳）
  - 64-256px: PNG 格式（支持大尺寸 alpha）
  - 128/256px: alpha 阈值化（消除羽化）
  - 16-96px: 保留 LANCZOS 抗锯齿
"""

from __future__ import annotations

import struct
import io
from pathlib import Path

from PIL import Image


# ── 配置 ──────────────────────────────────────────────────────────────────────

SOURCE = Path(__file__).resolve().parent.parent / "public" / "logo-circle.png"
OUTPUT_ICO = (
    Path(__file__).resolve().parent.parent / "src-tauri" / "icons" / "icon.ico"
)
OUTPUT_AVATAR = Path(__file__).resolve().parent.parent / "public" / "logo-avatar.png"

# 目标尺寸（覆盖 100%/125%/150%/200% DPI 的标题栏、任务栏、开始菜单）
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]

# 各尺寸的 alpha 阈值（<= 此值变为透明，> 此值变为不透明）
# 设为 0 表示不阈值化（保留抗锯齿）
ALPHA_THRESHOLD = {
    16: 0,    # 保留抗锯齿
    20: 0,
    24: 0,
    32: 0,
    40: 0,
    48: 0,
    64: 0,
    96: 200,  # 轻微阈值
    128: 128,  # 消除羽化
    256: 128,  # 消除羽化
}

# ≤ BMP_MAX_SIZE 的条目使用 BMP/DIB 格式
BMP_MAX_SIZE = 48


# ── ICO 写入 ──────────────────────────────────────────────────────────────────


def _make_bmp_entry(img: Image.Image) -> bytes:
    """构建 BMP/DIB 格式的 ICO 条目数据（32bpp BGRA + AND mask）。"""
    w, h = img.size
    pixels = list(img.getdata())

    # --- XOR mask (BGRA, bottom-up) ---
    xor = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            r, g, b, a = pixels[y * w + x]
            xor += bytes([b, g, r, a])

    # --- AND mask (1-bit, bottom-up, 0=opaque, 1=transparent) ---
    and_row_size = (w + 31) // 32 * 4  # 每行 4 字节对齐
    and_mask = bytearray()
    for y in range(h - 1, -1, -1):
        row = bytearray(and_row_size)
        for x in range(w):
            _, _, _, a = pixels[y * w + x]
            if a < 128:
                row[x // 8] |= 1 << (7 - (x % 8))
        and_mask += row

    # --- BITMAPINFOHEADER ---
    bih = struct.pack(
        "<IiiHHIIiiII",
        40,          # biSize
        w,           # biWidth
        h * 2,       # biHeight (×2 for AND mask in ICO)
        1,           # biPlanes
        32,          # biBitCount
        0,           # biCompression (BI_RGB)
        len(xor) + len(and_mask),  # biSizeImage
        0, 0,        # biXPelsPerMeter, biYPelsPerMeter
        0,           # biClrUsed
        0,           # biClrImportant
    )

    return bih + bytes(xor) + bytes(and_mask)


def _make_png_entry(img: Image.Image) -> bytes:
    """构建 PNG 格式的 ICO 条目数据。"""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _apply_threshold(img: Image.Image, threshold: int) -> Image.Image:
    """对图像的 alpha 通道做阈值化。"""
    if threshold <= 0:
        return img
    r, g, b, a = img.split()
    a = a.point(lambda x: 255 if x > threshold else 0)
    return Image.merge("RGBA", (r, g, b, a))


def generate_ico(source: Path, output: Path):
    """从源 PNG 生成多尺寸 ICO 文件。"""
    src = Image.open(source).convert("RGBA")

    # 补成正方形
    size = max(src.size)
    square = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset = ((size - src.width) // 2, (size - src.height) // 2)
    square.paste(src, offset)

    # 收集所有条目的数据
    entries: list[dict] = []
    for w in SIZES:
        # 缩放
        resized = square.resize((w, w), Image.LANCZOS)

        # 阈值化
        threshold = ALPHA_THRESHOLD.get(w, 0)
        resized = _apply_threshold(resized, threshold)

        # 编码
        if w <= BMP_MAX_SIZE:
            data = _make_bmp_entry(resized)
            fmt = "BMP"
        else:
            data = _make_png_entry(resized)
            fmt = "PNG"

        entries.append({"width": w, "data": data, "format": fmt})

    # --- 写入 ICO ---
    header_size = 6 + len(entries) * 16
    offset = header_size

    with open(output, "wb") as f:
        # ICO 头部
        f.write(struct.pack("<HHH", 0, 1, len(entries)))

        # 目录条目 + 收集数据块
        data_blocks: list[bytes] = []
        for entry in entries:
            w = entry["width"]
            data = entry["data"]
            f.write(
                struct.pack(
                    "<BBBBHHII",
                    w if w < 256 else 0,  # width
                    w if w < 256 else 0,  # height
                    0,   # colors
                    0,   # reserved
                    1,   # planes
                    32,  # bpp
                    len(data),
                    offset,
                )
            )
            data_blocks.append(data)
            offset += len(data)

        # 写入所有数据块
        for data in data_blocks:
            f.write(data)

    print(f"[OK] 已生成 {output}")
    print(f"  条目数: {len(entries)}")
    for e in entries:
        print(f"    {e['width']:3}×{e['width']:<3}  {e['format']}  {len(e['data']):>6}B")
    print()


def generate_avatar(source: Path, output: Path, avatar_size: int = 28):
    """生成聊天头像。"""
    src = Image.open(source).convert("RGBA")
    size = max(src.size)
    square = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset = ((size - src.width) // 2, (size - src.height) // 2)
    square.paste(src, offset)

    avatar = square.resize((avatar_size, avatar_size), Image.LANCZOS)
    avatar.save(output, format="PNG")
    print(f"[OK] 已生成 {output} ({avatar_size}×{avatar_size})")


# ── 验证 ──────────────────────────────────────────────────────────────────────


def verify_ico(path: Path):
    """验证 ICO 文件结构。"""
    with open(path, "rb") as f:
        data = f.read()

    header = struct.unpack_from("<HHH", data, 0)
    assert header[0] == 0, "保留位应为 0"
    assert header[1] == 1, "类型应为 1 (ICO)"
    count = header[2]
    print(f"验证: {count} 个 ICO 条目")

    for i in range(count):
        w, h, colors, reserved, planes, bpp, size, off = struct.unpack_from(
            "<BBBBHHII", data, 6 + i * 16
        )
        aw = w if w != 0 else 256
        entry_data = data[off : off + size]
        fmt = "PNG" if entry_data[:4] == b"\x89PNG" else "BMP"
        actual_size = len(entry_data)
        assert actual_size == size, f"条目 {i} 大小不匹配: 声明={size}, 实际={actual_size}"
        print(f"  [{i}] {aw:3}×{aw:<3}  {fmt}  {actual_size}B  OK")

    print("[OK] 验证通过\n")


# ── 主入口 ─────────────────────────────────────────────────────────────────────


def main():
    print("=" * 50)
    print("WPAgent 图标生成器")
    print("=" * 50)
    print()

    generate_ico(SOURCE, OUTPUT_ICO)
    verify_ico(OUTPUT_ICO)

    generate_avatar(SOURCE, OUTPUT_AVATAR)

    print("全部完成。")


if __name__ == "__main__":
    main()
