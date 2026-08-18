"""Generate first-page Douyin card style samples for WPAgent."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "outputs" / "douyin_style_samples"
W, H = 1080, 1440


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    paths = [
        Path(r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"),
    ]
    for path in paths:
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


F_TITLE = font(76, True)
F_SUB = font(45, True)
F_BODY = font(34)
F_SMALL = font(25)
F_TAG = font(28, True)


def gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (W, H), top)
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(W):
            px[x, y] = c
    return img.convert("RGBA")


def logo(img: Image.Image, center: tuple[int, int], size: int) -> None:
    path = ROOT / "frontend" / "public" / "logo-square-1024.png"
    if not path.exists():
        return
    mark = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    shadow = Image.new("RGBA", (size + 60, size + 60), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((30, 30, size + 30, size + 30), radius=50, fill=(0, 0, 0, 105))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    img.alpha_composite(shadow, (center[0] - size // 2 - 30, center[1] - size // 2 - 30))
    img.alpha_composite(mark, (center[0] - size // 2, center[1] - size // 2))


def wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        trial = cur + ch
        n = sum(2 if ord(c) > 127 else 1 for c in trial)
        if n > width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def draw_center_text(draw: ImageDraw.ImageDraw, y: int, lines: list[str], fill, fnt, gap=14) -> int:
    for line in lines:
        draw.text((W // 2, y), line, font=fnt, fill=fill, anchor="ma")
        y += fnt.size + gap
    return y


def footer(draw: ImageDraw.ImageDraw, fill) -> None:
    draw.text((W // 2, 1320), "github.com/cainiaoxiaotao/WPAgent", font=F_SMALL, fill=fill, anchor="mm")


def common_title(draw: ImageDraw.ImageDraw, title_fill, sub_fill) -> None:
    draw.text((W // 2, 505), "WPAgent", font=F_TITLE, fill=title_fill, anchor="mm")
    draw_center_text(
        draw,
        590,
        ["基于 WRF-PALM 耦合的", "多尺度微气象仿真智能体"],
        sub_fill,
        F_SUB,
        gap=12,
    )


def deep_ocean() -> Image.Image:
    img = gradient((4, 18, 35), (8, 61, 79))
    d = ImageDraw.Draw(img)
    for y in range(170, 1250, 90):
        points = []
        for x in range(-80, W + 100, 20):
            yy = y + int(math.sin(x / 90) * 18)
            points.append((x, yy))
        d.line(points, fill=(73, 172, 204, 45), width=2)
    for x in range(80, 1040, 120):
        d.line((x, 170, x + 120, 1220), fill=(92, 210, 224, 25), width=1)
    logo(img, (540, 265), 210)
    common_title(d, (245, 253, 255), (186, 237, 246))
    d.rounded_rectangle((120, 820, 960, 1050), radius=28, fill=(20, 39, 57, 220), outline=(104, 225, 238, 100), width=2)
    draw_center_text(d, 875, wrap("用自然语言描述模拟需求，自动推进规划、数据、配置、远程运行、验证、报告和优化。", 28), (235, 249, 255), F_BODY)
    d.text((72, 75), "DEEP OCEAN TECH", font=F_TAG, fill=(112, 238, 204))
    footer(d, (155, 232, 214))
    return img.convert("RGB")


def paper_style() -> Image.Image:
    img = Image.new("RGBA", (W, H), (247, 249, 250, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 130), fill=(29, 54, 87))
    d.text((72, 70), "WPAgent Research Prototype", font=F_TAG, fill=(255, 255, 255), anchor="lm")
    for y in range(190, 1260, 120):
        d.line((90, y, 990, y), fill=(214, 222, 229), width=1)
    d.rectangle((95, 225, 985, 1145), fill=(255, 255, 255), outline=(198, 207, 216), width=2)
    logo(img, (540, 350), 185)
    common_title(d, (19, 43, 69), (44, 86, 117))
    d.line((210, 735, 870, 735), fill=(192, 50, 43), width=5)
    d.text((170, 820), "Abstract", font=F_SUB, fill=(25, 48, 73))
    body = "用自然语言描述模拟需求，自动推进规划、数据、配置、远程运行、验证、报告和优化。"
    y = 900
    for line in wrap(body, 30):
        d.text((170, y), line, font=F_BODY, fill=(64, 76, 88))
        y += 54
    footer(d, (45, 91, 112))
    return img.convert("RGB")


def urban_microclimate() -> Image.Image:
    img = gradient((139, 184, 202), (32, 72, 86))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 960, W, H), fill=(31, 55, 61, 255))
    buildings = [(80, 785, 190, 960), (215, 690, 340, 960), (370, 760, 485, 960),
                 (520, 620, 670, 960), (700, 735, 820, 960), (850, 665, 1005, 960)]
    for box in buildings:
        d.rectangle(box, fill=(48, 79, 87), outline=(94, 130, 134), width=2)
        for wx in range(box[0] + 20, box[2] - 20, 35):
            for wy in range(box[1] + 25, box[3] - 25, 45):
                d.rectangle((wx, wy, wx + 12, wy + 18), fill=(162, 218, 214))
    for y in [720, 800, 880]:
        points = []
        for x in range(60, 1020, 40):
            points.append((x, y + int(math.sin(x / 75) * 16)))
        d.line(points, fill=(230, 249, 245, 110), width=4)
    logo(img, (540, 245), 200)
    common_title(d, (255, 255, 255), (224, 251, 244))
    d.rounded_rectangle((95, 1080, 985, 1248), radius=28, fill=(12, 34, 42, 210), outline=(153, 231, 218, 115), width=2)
    draw_center_text(d, 1122, wrap("面向城市气象、边界层过程和微尺度环境研究。", 30), (235, 252, 248), F_BODY)
    d.text((72, 75), "URBAN MICROCLIMATE", font=F_TAG, fill=(241, 255, 249))
    footer(d, (196, 245, 234))
    return img.convert("RGB")


def ai_style() -> Image.Image:
    img = gradient((10, 9, 34), (31, 20, 70))
    d = ImageDraw.Draw(img)
    nodes = [(170, 260), (330, 185), (520, 260), (760, 205), (890, 380),
             (210, 720), (420, 810), (685, 750), (875, 900)]
    for a in nodes:
        for b in nodes:
            dist = math.hypot(a[0] - b[0], a[1] - b[1])
            if 150 < dist < 320:
                d.line((a, b), fill=(116, 204, 255, 40), width=2)
    for x, y in nodes:
        d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(107, 247, 201))
    d.rounded_rectangle((105, 110, 975, 1230), radius=40, fill=(18, 22, 55, 235), outline=(157, 190, 255, 90), width=2)
    logo(img, (540, 270), 210)
    common_title(d, (252, 253, 255), (209, 221, 255))
    d.rounded_rectangle((150, 820, 930, 1062), radius=28, fill=(16, 20, 55, 230), outline=(130, 237, 213, 105), width=2)
    draw_center_text(d, 875, wrap("让 LLM 负责规划与推理，让工具负责确定性执行，让生命周期记录完整过程。", 28), (236, 246, 255), F_BODY)
    d.text((72, 75), "AI AGENT SYSTEM", font=F_TAG, fill=(122, 246, 213))
    footer(d, (178, 223, 255))
    return img.convert("RGB")


def make_preview(paths: list[Path]) -> None:
    tw, th = 270, 360
    sheet = Image.new("RGB", (tw * 2, th * 2), (10, 14, 20))
    d = ImageDraw.Draw(sheet)
    for i, p in enumerate(paths):
        im = Image.open(p).resize((tw, th), Image.LANCZOS)
        x = (i % 2) * tw
        y = (i // 2) * th
        sheet.paste(im, (x, y))
        d.rectangle((x, y, x + 92, y + 28), fill=(0, 0, 0))
        d.text((x + 8, y + 6), p.stem.replace("WPAgent_style_", ""), fill=(255, 255, 255))
    sheet.save(OUT_DIR / "WPAgent_style_samples_preview.jpg", quality=94)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    styles = [
        ("deep_ocean_tech", deep_ocean),
        ("research_paper", paper_style),
        ("urban_microclimate", urban_microclimate),
        ("ai_agent", ai_style),
    ]
    paths = []
    for name, maker in styles:
        path = OUT_DIR / f"WPAgent_style_{name}.png"
        maker().save(path)
        paths.append(path)
        print(path)
    make_preview(paths)
    print(OUT_DIR / "WPAgent_style_samples_preview.jpg")


if __name__ == "__main__":
    main()
