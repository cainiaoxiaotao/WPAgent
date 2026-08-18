"""Generate Douyin carousel image cards for introducing WPAgent."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "outputs" / "douyin_cards"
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


F_TITLE = font(72, True)
F_H1 = font(56, True)
F_H2 = font(42, True)
F_BODY = font(34)
F_SMALL = font(26)
F_TINY = font(22)


def bg() -> Image.Image:
    """Create the base background."""

    top = (7, 18, 34)
    bottom = (16, 48, 60)
    img = Image.new("RGB", (W, H), top)
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        color = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(W):
            px[x, y] = color
    return img.convert("RGBA")


def flatten(img: Image.Image) -> Image.Image:
    """Return RGB image."""

    base = Image.new("RGBA", img.size, (7, 18, 34, 255))
    base.alpha_composite(img)
    return base.convert("RGB")


def draw_brand(draw: ImageDraw.ImageDraw, index: int) -> None:
    """Draw small brand header and page number."""

    draw.text((72, 62), "WPAgent", font=F_H2, fill=(244, 252, 255))
    draw.text((72, 113), "WRF / PALM / AI Agent", font=F_SMALL, fill=(157, 215, 226))
    draw.text((1008, 75), f"{index:02d}", font=F_H2, fill=(102, 225, 181), anchor="ra")


def logo(img: Image.Image, center: tuple[int, int], size: int) -> None:
    """Paste the project logo."""

    path = ROOT / "frontend" / "public" / "logo-square-1024.png"
    if not path.exists():
        return
    mark = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    shadow = Image.new("RGBA", (size + 60, size + 60), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((30, 30, size + 30, size + 30), radius=48, fill=(0, 0, 0, 100))
    shadow = shadow.filter(ImageFilter.GaussianBlur(20))
    img.alpha_composite(shadow, (center[0] - size // 2 - 30, center[1] - size // 2 - 30))
    img.alpha_composite(mark, (center[0] - size // 2, center[1] - size // 2))


def card_box(draw: ImageDraw.ImageDraw, box, fill=(255, 255, 255, 28)) -> None:
    """Draw a subtle content box."""

    draw.rounded_rectangle(box, radius=26, fill=fill, outline=(142, 224, 250, 82), width=2)


def wrap(text: str, width: int) -> list[str]:
    """Wrap mixed Chinese and English text."""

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


def text_block(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    fnt: ImageFont.FreeTypeFont,
    fill=(238, 249, 255),
    width=24,
    gap=12,
) -> int:
    """Draw wrapped text and return final y."""

    for line in wrap(text, width):
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + gap
    return y


def frame(index: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """Create a branded card frame."""

    img = bg()
    d = ImageDraw.Draw(img)
    d.ellipse((-280, -260, 500, 430), fill=(45, 132, 175, 70))
    d.ellipse((740, 930, 1340, 1570), fill=(78, 142, 96, 54))
    draw_brand(d, index)
    return img, d


def card_01() -> Image.Image:
    """Cover card."""

    img, d = frame(1)
    logo(img, (540, 280), 230)
    d.text((540, 520), "WPAgent", font=F_TITLE, fill=(248, 253, 255), anchor="mm")
    d.text((540, 608), "基于 WRF-PALM 耦合的", font=F_H2, fill=(202, 239, 246), anchor="mm")
    d.text((540, 665), "多尺度微气象仿真智能体", font=F_H2, fill=(202, 239, 246), anchor="mm")
    card_box(d, (105, 810, 975, 1065))
    text_block(d, 160, 865, "用自然语言描述模拟需求，自动推进规划、数据、配置、远程运行、验证、报告和优化。", F_BODY, width=26)
    d.text((540, 1260), "github.com/cainiaoxiaotao/WPAgent", font=F_SMALL, fill=(168, 233, 210), anchor="mm")
    return flatten(img)


def card_02() -> Image.Image:
    """What it does."""

    img, d = frame(2)
    d.text((72, 245), "它是干什么的？", font=F_H1, fill=(248, 253, 255))
    card_box(d, (90, 390, 990, 1000))
    y = text_block(d, 145, 455, "WPAgent 把用户的自然语言需求，转化为可追踪的 WRF/PALM 数值模拟工作流。", F_H2, width=24)
    text_block(d, 145, y + 55, "它不是替代气象知识，而是帮助完成复杂流程编排：少猜路径、少漏步骤、少丢日志，让模拟过程更容易复现。", F_BODY, fill=(204, 230, 238), width=27)
    return flatten(img)


def card_03() -> Image.Image:
    """Pain points."""

    img, d = frame(3)
    d.text((72, 245), "为什么需要它？", font=F_H1, fill=(248, 253, 255))
    items = [
        ("数据准备", "ERA5、雷达、GIS、建筑、地形文件分散。"),
        ("配置生成", "namelist 参数多，嵌套、FDDA、时间层数容易错。"),
        ("远程运行", "SSH、WPS、WRF、PALM、队列和日志链路很长。"),
        ("结果闭环", "下载、验证、画图、报告和优化常常断开。"),
    ]
    y = 390
    for title, body in items:
        card_box(d, (90, y, 990, y + 170))
        d.text((135, y + 36), title, font=F_H2, fill=(246, 253, 255))
        d.text((135, y + 98), body, font=F_SMALL, fill=(193, 224, 233))
        y += 205
    return flatten(img)


def card_04() -> Image.Image:
    """Architecture."""

    img, d = frame(4)
    d.text((72, 245), "总体架构：四层", font=F_H1, fill=(248, 253, 255))
    layers = [
        ("Runtime", "调度 LLM、上下文、循环流程和状态。", (58, 134, 184)),
        ("Skill", "保存不同阶段的提示词和领域知识。", (55, 150, 119)),
        ("Tool", "执行下载、文件、SSH、运行、验证和报告。", (156, 126, 70)),
        ("Lifecycle", "记录项目、对话、案例、步骤、配置和产物。", (111, 101, 177)),
    ]
    y = 385
    for title, body, color in layers:
        card_box(d, (90, y, 990, y + 180), fill=(*color, 95))
        d.text((140, y + 36), title, font=F_H2, fill=(255, 255, 255))
        d.text((140, y + 100), body, font=F_SMALL, fill=(224, 240, 245))
        y += 215
    return flatten(img)


def card_05() -> Image.Image:
    """Workflow."""

    img, d = frame(5)
    d.text((72, 245), "一次模拟怎么走？", font=F_H1, fill=(248, 253, 255))
    steps = ["任务规划", "数据准备", "配置生成", "远程运行", "结果收集", "结果验证", "可视化报告", "优化与经验沉淀"]
    y = 400
    for i, step in enumerate(steps, 1):
        x = 110 if i % 2 else 570
        if i % 2 == 1 and i > 1:
            y += 190
        card_box(d, (x, y, x + 400, y + 130))
        d.text((x + 30, y + 38), f"{i:02d}", font=F_H2, fill=(112, 234, 184))
        d.text((x + 115, y + 45), step, font=F_SMALL, fill=(242, 252, 255))
    return flatten(img)


def card_06() -> Image.Image:
    """Capabilities."""

    img, d = frame(6)
    d.text((72, 245), "现在能做什么？", font=F_H1, fill=(248, 253, 255))
    items = [
        "WRF 中尺度模拟",
        "CDWL 雷达 FDDA 同化流程",
        "WRF → PALM 动态耦合",
        "PALM smoke test 与输出收集",
        "L1/L2/L3/L4 结果验证",
        "图表、报告和优化建议",
    ]
    y = 410
    for item in items:
        d.ellipse((110, y + 14, 142, y + 46), outline=(112, 234, 184), width=4)
        d.text((175, y), item, font=F_BODY, fill=(240, 251, 255))
        y += 125
    card_box(d, (90, 1195, 990, 1300), fill=(255, 255, 255, 20))
    d.text((540, 1232), "研究原型：正式模拟前仍需人工审查结果", font=F_SMALL, fill=(196, 222, 230), anchor="mm")
    return flatten(img)


def card_07() -> Image.Image:
    """Where to get it."""

    img, d = frame(7)
    d.text((72, 245), "在哪里获取？", font=F_H1, fill=(248, 253, 255))
    cards = [
        ("代码与发布包", "github.com/cainiaoxiaotao/WPAgent"),
        ("项目说明", "README.md"),
        ("用户文档", "docs/user/README.md"),
        ("架构图与流程图", "docs/assets/images/"),
    ]
    y = 405
    for title, body in cards:
        card_box(d, (90, y, 990, y + 155))
        d.text((140, y + 34), title, font=F_H2, fill=(248, 253, 255))
        d.text((140, y + 95), body, font=F_SMALL, fill=(170, 229, 211))
        y += 195
    d.text((540, 1278), "第一条先介绍项目，后面继续演示真实 WRF/PALM 流程", font=F_TINY, fill=(189, 216, 225), anchor="mm")
    return flatten(img)


def contact_sheet(paths: list[Path]) -> None:
    """Create a preview contact sheet."""

    tw, th = 270, 360
    sheet = Image.new("RGB", (tw * 2, th * 4), (8, 12, 18))
    d = ImageDraw.Draw(sheet)
    for i, path in enumerate(paths):
        im = Image.open(path).resize((tw, th), Image.LANCZOS)
        x = (i % 2) * tw
        y = (i // 2) * th
        sheet.paste(im, (x, y))
        d.rectangle((x, y, x + 58, y + 30), fill=(0, 0, 0))
        d.text((x + 8, y + 6), f"{i + 1:02d}", fill=(255, 255, 255))
    sheet.save(OUT_DIR / "WPAgent_intro_cards_preview.jpg", quality=94)


def main() -> None:
    """Generate all cards."""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    makers = [card_01, card_02, card_03, card_04, card_05, card_06, card_07]
    paths: list[Path] = []
    for i, maker in enumerate(makers, 1):
        path = OUT_DIR / f"WPAgent_intro_card_{i:02d}.png"
        maker().save(path)
        paths.append(path)
    contact_sheet(paths)
    print(f"output={OUT_DIR}")
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
