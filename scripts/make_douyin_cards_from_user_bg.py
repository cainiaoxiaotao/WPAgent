"""Generate WPAgent Douyin cards from the user's supplied background image."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
BG_PATH = Path(r"C:\WINDOWS\TEMP\codex-clipboard-aef74ccb-a8c9-46ec-9f50-b72b82e6f29a.png")
OUT_DIR = ROOT / "outputs" / "douyin_user_bg_cards"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Load a Chinese-capable Windows font."""

    candidates = [
        Path(r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"),
    ]
    for path in candidates:
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


F_TITLE = font(66, True)
F_SUBTITLE = font(45, True)
F_CARD_TITLE = font(38, True)
F_BODY = font(34)
F_BODY_BOLD = font(35, True)
F_SMALL = font(27)
F_TINY = font(22)

INK = (15, 86, 90, 255)
WHITE = (255, 255, 255, 255)
CARD = (7, 89, 86, 238)
BORDER = (16, 38, 70, 255)


def load_bg() -> Image.Image:
    """Load the user's background image."""

    return Image.open(BG_PATH).convert("RGBA")


def text_size(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont) -> tuple[int, int]:
    """Return text width and height."""

    box = draw.textbbox((0, 0), text, font=fnt)
    return box[2] - box[0], box[3] - box[1]


def wrap_by_px(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Wrap text by pixel width."""

    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            candidate = cur + ch
            if text_size(draw, candidate, fnt)[0] <= max_width or not cur:
                cur = candidate
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def draw_center_lines(
    draw: ImageDraw.ImageDraw,
    y: int,
    lines: list[str],
    fnt: ImageFont.FreeTypeFont,
    fill=INK,
    gap: int = 10,
) -> int:
    """Draw centered lines."""

    w, _ = draw.im.size
    for line in lines:
        draw.text((w // 2, y), line, font=fnt, fill=fill, anchor="ma")
        y += fnt.size + gap
    return y


def rounded_card(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    """Draw the dark rounded card matching page 1."""

    draw.rounded_rectangle(box, radius=42, fill=CARD, outline=BORDER, width=3)


def page_title(draw: ImageDraw.ImageDraw, title: str, subtitle: str | None = None) -> None:
    """Draw a large title area."""

    if subtitle:
        draw_center_lines(draw, 155, [title], F_TITLE, INK, gap=4)
        draw_center_lines(draw, 235, subtitle.split("\n"), F_SUBTITLE, INK, gap=8)
    else:
        draw_center_lines(draw, 190, wrap_by_px(draw, title, F_TITLE, 700), F_TITLE, INK, gap=8)


def card_text(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    lines: list[tuple[str, ImageFont.FreeTypeFont]],
    y: int,
) -> None:
    """Draw centered mixed-weight text inside a card."""

    cx = (box[0] + box[2]) // 2
    for text, fnt in lines:
        for line in wrap_by_px(draw, text, fnt, box[2] - box[0] - 88):
            draw.text((cx, y), line, font=fnt, fill=WHITE, anchor="ma")
            y += fnt.size + 8
        y += 8


def page_02() -> Image.Image:
    """Function page."""

    img = load_bg()
    draw = ImageDraw.Draw(img)
    page_title(draw, "WPAgent 能做什么？")
    box = (58, 382, 786, 866)
    rounded_card(draw, box)
    card_text(
        draw,
        box,
        [
            ("把自然语言需求，转化为", F_BODY),
            ("可追踪的数值模拟工作流", F_BODY_BOLD),
            ("", F_BODY),
            ("覆盖规划、数据、配置、远程运行、结果验证、可视化报告和优化。", F_BODY),
        ],
        455,
    )
    draw_center_lines(draw, 985, ["适用于 WRF、PALM", "以及 WRF→PALM 耦合流程"], F_SMALL, WHITE, gap=8)
    return img


def page_03() -> Image.Image:
    """Architecture page."""

    img = load_bg()
    draw = ImageDraw.Draw(img)
    page_title(draw, "WPAgent 架构", "Runtime · Skill · Tool · Lifecycle")
    box = (58, 360, 786, 912)
    rounded_card(draw, box)

    items = [
        ("Runtime", "调度 LLM、上下文和运行循环"),
        ("Skill", "保存阶段提示词和领域知识"),
        ("Tool", "执行下载、SSH、配置、运行和验证"),
        ("Lifecycle", "记录项目、对话、案例、步骤和产物"),
    ]
    y = 425
    for name, desc in items:
        draw.text((118, y), name, font=F_CARD_TITLE, fill=WHITE)
        draw.text((118, y + 48), desc, font=F_SMALL, fill=WHITE)
        y += 120

    draw_center_lines(draw, 1000, ["让 AI 负责规划推理，", "让工具负责确定性执行。"], F_SMALL, WHITE, gap=8)
    return img


def page_04() -> Image.Image:
    """Access page."""

    img = load_bg()
    draw = ImageDraw.Draw(img)
    page_title(draw, "在哪里获取？")
    box = (58, 380, 786, 848)
    rounded_card(draw, box)

    y = 455
    rows = [
        ("代码与发布包", "github.com/cainiaoxiaotao/WPAgent"),
        ("项目说明", "README.md"),
        ("用户文档", "docs/user/README.md"),
    ]
    for title, value in rows:
        draw.text((118, y), title, font=F_CARD_TITLE, fill=WHITE)
        draw.text((118, y + 52), value, font=F_SMALL, fill=WHITE)
        y += 130

    draw_center_lines(draw, 965, ["研究原型", "正式模拟前请人工审查配置和结果"], F_SMALL, WHITE, gap=8)
    return img


def make_preview(paths: list[Path]) -> None:
    """Create preview sheet."""

    thumbs = [Image.open(path).convert("RGB").resize((253, 338)) for path in paths]
    sheet = Image.new("RGB", (253 * len(thumbs), 338), (8, 18, 20))
    draw = ImageDraw.Draw(sheet)
    for i, thumb in enumerate(thumbs):
        x = i * 253
        sheet.paste(thumb, (x, 0))
        draw.rectangle((x, 0, x + 48, 28), fill=(0, 0, 0))
        draw.text((x + 8, 6), f"{i + 2}", fill=(255, 255, 255))
    sheet.save(OUT_DIR / "WPAgent_cards_02_04_preview.jpg", quality=94)


def main() -> None:
    """Generate pages 2-4."""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    makers = [(2, page_02), (3, page_03), (4, page_04)]
    paths: list[Path] = []
    for num, maker in makers:
        path = OUT_DIR / f"WPAgent_card_{num:02d}.png"
        maker().save(path)
        paths.append(path)
        print(path)
    make_preview(paths)
    print(OUT_DIR / "WPAgent_cards_02_04_preview.jpg")


if __name__ == "__main__":
    main()
