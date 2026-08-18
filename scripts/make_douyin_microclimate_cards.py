"""Generate a 5-page urban microclimate Douyin carousel for WPAgent."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "outputs" / "douyin_microclimate_cards"
W, H = 1080, 1440


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Load a Chinese-capable font."""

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
F_H1 = font(56, True)
F_H2 = font(40, True)
F_BODY = font(33)
F_SMALL = font(25)
F_TINY = font(21)


def wrap(text: str, width: int) -> list[str]:
    """Wrap mixed Chinese and English text by approximate visual width."""

    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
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


def text_block(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, fnt, fill, width=26, gap=10) -> int:
    """Draw wrapped text and return final y."""

    for line in wrap(text, width):
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + gap
    return y


def center_block(draw: ImageDraw.ImageDraw, y: int, text: str, fnt, fill, width=28, gap=12) -> int:
    """Draw centered wrapped text and return final y."""

    for line in wrap(text, width):
        draw.text((W // 2, y), line, font=fnt, fill=fill, anchor="ma")
        y += fnt.size + gap
    return y


def centered_title(draw: ImageDraw.ImageDraw, title: str, y: int = 215) -> None:
    """Draw the page title centered for better mobile reading."""

    draw.text((W // 2, y), title, font=F_H1, fill=(255, 255, 255), anchor="mm")


def gradient() -> Image.Image:
    """Create sky-to-city microclimate background."""

    top = (129, 184, 202)
    bottom = (30, 69, 82)
    img = Image.new("RGB", (W, H), top)
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(W):
            px[x, y] = c
    return img.convert("RGBA")


def draw_city(draw: ImageDraw.ImageDraw) -> None:
    """Draw a stylized city skyline and wind streamlines."""

    draw.rectangle((0, 930, W, H), fill=(30, 54, 60, 255))
    buildings = [
        (45, 720, 150, 930), (175, 805, 285, 930), (315, 680, 455, 930),
        (485, 750, 595, 930), (625, 610, 780, 930), (810, 735, 925, 930),
        (950, 660, 1055, 930),
    ]
    for box in buildings:
        draw.rectangle(box, fill=(45, 78, 86), outline=(102, 145, 148), width=2)
        for wx in range(box[0] + 18, box[2] - 18, 34):
            for wy in range(box[1] + 24, box[3] - 18, 42):
                draw.rectangle((wx, wy, wx + 12, wy + 17), fill=(170, 221, 216))
    for y in [675, 755, 835]:
        points = []
        for x in range(-40, W + 80, 36):
            points.append((x, y + int(math.sin(x / 78) * 15)))
        draw.line(points, fill=(236, 252, 246, 120), width=4)


def background_only() -> Image.Image:
    """Create a clean background page with no logo or text."""

    img = gradient()
    draw = ImageDraw.Draw(img)
    draw_city(draw)
    return img.convert("RGB")


def paste_square_logo(img: Image.Image, center: tuple[int, int], size: int) -> None:
    """Paste the square logo directly, without shadow."""

    path = ROOT / "frontend" / "public" / "logo.png"
    if not path.exists():
        return
    logo = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    img.alpha_composite(logo, (center[0] - size // 2, center[1] - size // 2))


def base(page: int, title: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """Create a card base."""

    img = gradient()
    draw = ImageDraw.Draw(img)
    draw_city(draw)
    draw.text((70, 58), "WPAgent", font=F_SMALL, fill=(250, 255, 255))
    draw.text((70, 96), "WRF / PALM / AI Agent", font=F_TINY, fill=(226, 252, 246))
    draw.text((1010, 70), f"{page:02d}", font=F_H2, fill=(238, 255, 249), anchor="ra")
    if title:
        centered_title(draw, title)
    return img, draw


def card(draw: ImageDraw.ImageDraw, box, fill=(13, 40, 48, 220)) -> None:
    """Draw a content card."""

    draw.rounded_rectangle(box, radius=24, fill=fill, outline=(185, 245, 234, 130), width=2)


def page_01() -> Image.Image:
    img, draw = base(1, "")
    paste_square_logo(img, (540, 245), 245)
    draw.text((540, 455), "WPAgent", font=F_TITLE, fill=(255, 255, 255), anchor="mm")
    center_block(draw, 535, "基于 WRF-PALM 耦合的\n多尺度微气象仿真智能体", F_H2, (230, 255, 250), width=24)
    card(draw, (135, 760, 945, 975))
    center_block(draw, 810, "用自然语言描述模拟需求，自动推进规划、数据、配置、远程运行、验证、报告和优化。", F_BODY, (239, 255, 252), width=28)
    draw.text((540, 1345), "github.com/cainiaoxiaotao/WPAgent", font=F_SMALL, fill=(205, 252, 240), anchor="mm")
    return img.convert("RGB")


def page_02() -> Image.Image:
    img, draw = base(2, "WPAgent 是干什么的？")
    card(draw, (110, 350, 970, 665))
    center_block(draw, 420, "把自然语言需求，转化为可追踪的 WRF/PALM 数值模拟工作流。", F_H2, (248, 255, 253), width=25)
    card(draw, (110, 720, 970, 1075), fill=(12, 36, 43, 225))
    center_block(draw, 790, "它不是替代气象知识，而是帮助完成复杂流程编排：少猜路径、少漏步骤、少丢日志，让模拟过程更容易复现。", F_BODY, (219, 245, 240), width=28)
    return img.convert("RGB")


def page_03() -> Image.Image:
    img, draw = base(3, "为什么需要 WPAgent？")
    items = [
        ("数据准备", "ERA5、雷达、GIS、建筑、地形文件分散。"),
        ("配置生成", "namelist 参数多，嵌套、FDDA、时间层数容易错。"),
        ("远程运行", "SSH、WPS、WRF、PALM、队列和日志链路很长。"),
        ("结果闭环", "下载、验证、画图、报告和优化常常断开。"),
    ]
    y = 345
    for title, body in items:
        card(draw, (110, y, 970, y + 155))
        draw.text((160, y + 34), title, font=F_H2, fill=(255, 255, 255))
        draw.text((160, y + 98), body, font=F_SMALL, fill=(215, 242, 236))
        y += 185
    return img.convert("RGB")


def page_04() -> Image.Image:
    img, draw = base(4, "总体架构与运行流程")
    draw.rounded_rectangle((70, 300, 1010, 1210), radius=28, fill=(10, 35, 43, 155), outline=(185, 245, 234, 45), width=1)
    layers = [
        ("Runtime", "调度 LLM、上下文和状态"),
        ("Skill", "保存阶段提示词和领域知识"),
        ("Tool", "执行下载、SSH、运行和验证"),
        ("Lifecycle", "记录案例、步骤、配置和产物"),
    ]
    draw.text((140, 315), "四层架构", font=F_H2, fill=(255, 255, 255))
    y = 370
    for title, body in layers:
        card(draw, (110, y, 970, y + 96))
        draw.text((155, y + 25), title, font=F_SMALL, fill=(255, 255, 255))
        draw.text((405, y + 25), body, font=F_SMALL, fill=(218, 246, 240))
        y += 112
    draw.text((140, 835), "运行流程", font=F_H2, fill=(255, 255, 255))
    steps = ["任务规划", "数据准备", "配置生成", "远程运行", "结果收集", "结果验证", "报告", "优化沉淀"]
    y = 900
    for i, step in enumerate(steps, 1):
        x = 110 if i % 2 else 560
        if i % 2 == 1 and i > 1:
            y += 88
        draw.rounded_rectangle((x, y, x + 410, y + 64), radius=15, fill=(22, 58, 66, 220), outline=(185, 245, 234, 90), width=2)
        draw.text((x + 24, y + 20), f"{i:02d}", font=F_SMALL, fill=(170, 255, 231))
        draw.text((x + 95, y + 20), step, font=F_SMALL, fill=(245, 255, 252))
    return img.convert("RGB")


def page_05() -> Image.Image:
    img, draw = base(5, "能力与获取方式")
    card(draw, (80, 300, 1000, 795), fill=(10, 35, 43, 175))
    items = [
        "WRF 中尺度模拟",
        "CDWL 雷达 FDDA 同化流程",
        "WRF → PALM 动态耦合",
        "PALM smoke test 与输出收集",
        "L1/L2/L3/L4 结果验证",
        "图表、报告和优化建议",
    ]
    y = 350
    for item in items:
        draw.ellipse((130, y + 13, 158, y + 41), outline=(220, 255, 247), width=4)
        draw.text((190, y), item, font=F_BODY, fill=(250, 255, 253))
        y += 68
    card(draw, (110, 875, 970, 1145))
    draw.text((160, 905), "代码与发布包", font=F_H2, fill=(255, 255, 255))
    draw.text((160, 970), "github.com/cainiaoxiaotao/WPAgent", font=F_SMALL, fill=(207, 255, 241))
    draw.text((160, 1040), "用户文档：docs/user/README.md", font=F_SMALL, fill=(207, 255, 241))
    draw.text((540, 1298), "研究原型：正式模拟前仍需人工审查配置和结果", font=F_TINY, fill=(220, 246, 240), anchor="mm")
    return img.convert("RGB")


def make_preview(paths: list[Path]) -> None:
    """Create a preview sheet."""

    tw, th = 270, 360
    sheet = Image.new("RGB", (tw * 2, th * 3), (8, 14, 18))
    draw = ImageDraw.Draw(sheet)
    for i, path in enumerate(paths):
        im = Image.open(path).resize((tw, th), Image.LANCZOS)
        x = (i % 2) * tw
        y = (i // 2) * th
        sheet.paste(im, (x, y))
        draw.rectangle((x, y, x + 55, y + 28), fill=(0, 0, 0))
        draw.text((x + 9, y + 6), f"{i + 1:02d}", fill=(255, 255, 255))
    sheet.save(OUT_DIR / "WPAgent_microclimate_cards_preview.jpg", quality=94)


def main() -> None:
    """Generate all card images and a preview."""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    background_only().save(OUT_DIR / "WPAgent_microclimate_background.png")
    makers = [page_01, page_02, page_03, page_04, page_05]
    paths: list[Path] = []
    for i, maker in enumerate(makers, 1):
        path = OUT_DIR / f"WPAgent_microclimate_card_{i:02d}.png"
        maker().save(path)
        paths.append(path)
        print(path)
    make_preview(paths)
    print(OUT_DIR / "WPAgent_microclimate_cards_preview.jpg")


if __name__ == "__main__":
    main()
