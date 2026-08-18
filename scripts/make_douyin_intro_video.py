"""Create a vertical WPAgent intro video for Douyin.

This script generates a first-pass MP4 without voice-over. It uses project
assets and text cards so the result can be previewed directly or imported into
CapCut/Jianying for voice, music, and timing refinement.
"""

from __future__ import annotations

import math
import textwrap
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "outputs" / "douyin"
VIDEO_PATH = OUT_DIR / "WPAgent_intro_v1.mp4"
COVER_PATH = OUT_DIR / "WPAgent_intro_cover.png"
SCRIPT_PATH = OUT_DIR / "WPAgent_intro_script.md"

W, H = 1080, 1920
FPS = 24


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


FONT_TITLE = font(82, True)
FONT_H1 = font(58, True)
FONT_H2 = font(44, True)
FONT_BODY = font(36)
FONT_SMALL = font(28)
FONT_TINY = font(23)


def gradient_bg(top=(9, 20, 37), bottom=(18, 46, 64)) -> Image.Image:
    """Create a calm vertical gradient background."""

    img = Image.new("RGB", (W, H), top)
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        color = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(W):
            px[x, y] = color
    return img


def flatten(img: Image.Image, bg=(9, 20, 37)) -> Image.Image:
    """Composite an RGBA frame onto an opaque background before video export."""

    if img.mode != "RGBA":
        return img.convert("RGB")
    base = Image.new("RGBA", img.size, (*bg, 255))
    base.alpha_composite(img)
    return base.convert("RGB")


def rounded_rect(draw: ImageDraw.ImageDraw, box, radius, fill, outline=None, width=1):
    """Draw a rounded rectangle."""

    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def wrap_text(text: str, width: int) -> list[str]:
    """Wrap mixed Chinese and English text with a simple width heuristic."""

    lines: list[str] = []
    for para in text.split("\n"):
        if not para:
            lines.append("")
            continue
        current = ""
        for ch in para:
            test = current + ch
            visual_len = sum(2 if ord(c) > 127 else 1 for c in test)
            if visual_len > width and current:
                lines.append(current)
                current = ch
            else:
                current = test
        if current:
            lines.append(current)
    return lines


def draw_multiline(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    fnt: ImageFont.FreeTypeFont,
    fill=(235, 246, 255),
    width_chars=24,
    line_gap=12,
    anchor=None,
) -> int:
    """Draw wrapped text and return the final y position."""

    x, y = xy
    lines = wrap_text(text, width_chars)
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=fill, anchor=anchor)
        y += fnt.size + line_gap
    return y


def paste_logo(img: Image.Image, center=(540, 350), size=260):
    """Paste the WPAgent logo with a soft shadow."""

    logo_path = ROOT / "frontend" / "public" / "logo-square-1024.png"
    if not logo_path.exists():
        return
    logo = Image.open(logo_path).convert("RGBA").resize((size, size), Image.LANCZOS)
    shadow = Image.new("RGBA", (size + 54, size + 54), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.rounded_rectangle((27, 27, size + 27, size + 27), radius=60, fill=(0, 0, 0, 100))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    img.alpha_composite(shadow, (center[0] - size // 2 - 27, center[1] - size // 2 - 27))
    img.alpha_composite(logo, (center[0] - size // 2, center[1] - size // 2))


def base_card(title: str, kicker: str = "") -> Image.Image:
    """Create a base frame with project branding."""

    img = gradient_bg().convert("RGBA")
    draw = ImageDraw.Draw(img)
    draw.ellipse((-220, -260, 440, 400), fill=(34, 118, 166, 70))
    draw.ellipse((740, 1260, 1320, 1980), fill=(73, 135, 96, 55))
    draw.text((70, 86), "WPAgent", font=FONT_H2, fill=(244, 252, 255))
    draw.text((70, 142), "WRF / PALM / AI Agent", font=FONT_SMALL, fill=(156, 209, 226))
    if kicker:
        draw.text((70, 245), kicker, font=FONT_SMALL, fill=(126, 225, 181))
    draw_multiline(draw, (70, 300), title, FONT_H1, width_chars=25)
    return img


def scene_cover() -> Image.Image:
    """Cover scene."""

    img = gradient_bg((7, 18, 34), (18, 55, 68)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    draw.ellipse((-260, -250, 560, 520), fill=(46, 139, 183, 80))
    draw.ellipse((620, 1160, 1360, 2040), fill=(90, 160, 112, 70))
    paste_logo(img, center=(540, 390), size=300)
    draw.text((540, 705), "WPAgent", font=FONT_TITLE, fill=(248, 253, 255), anchor="mm")
    draw.text((540, 805), "WRF-PALM 多尺度微气象仿真智能体", font=FONT_H2, fill=(198, 236, 245), anchor="mm")
    rounded_rect(draw, (120, 980, 960, 1250), 34, fill=(255, 255, 255, 28), outline=(150, 230, 255, 80), width=2)
    draw_multiline(draw, (170, 1032), "用自然语言描述模拟需求，自动推进规划、数据、配置、远程运行、验证和报告。", FONT_BODY, width_chars=25)
    draw.text((540, 1690), "github.com/cainiaoxiaotao/WPAgent", font=FONT_SMALL, fill=(170, 231, 211), anchor="mm")
    return img


def scene_pain_points() -> Image.Image:
    """Traditional workflow pain points."""

    img = base_card("为什么需要 WPAgent？", "痛点")
    draw = ImageDraw.Draw(img)
    items = [
        ("ERA5 / 雷达 / GIS", "数据准备分散"),
        ("namelist", "参数容易写错"),
        ("SSH / WPS / WRF / PALM", "远程运行链路长"),
        ("logs / wrfout / reports", "排错与复现成本高"),
    ]
    y = 560
    for label, desc in items:
        rounded_rect(draw, (85, y, 995, y + 185), 26, fill=(255, 255, 255, 24), outline=(255, 255, 255, 60), width=2)
        draw.text((130, y + 42), label, font=FONT_H2, fill=(244, 252, 255))
        draw.text((130, y + 108), desc, font=FONT_BODY, fill=(188, 221, 230))
        y += 220
    return img


def scene_what() -> Image.Image:
    """What WPAgent does."""

    img = base_card("WPAgent 是干什么的？", "一句话")
    draw = ImageDraw.Draw(img)
    rounded_rect(draw, (90, 560, 990, 1050), 34, fill=(255, 255, 255, 28), outline=(150, 230, 255, 80), width=2)
    draw_multiline(draw, (145, 620), "它把自然语言需求，转化为 WRF/PALM 的可追踪模拟工作流。", FONT_H2, width_chars=24)
    draw_multiline(draw, (145, 860), "重点不是替代气象知识，而是自动编排复杂流程，并把每一步保存下来，方便审查和复现。", FONT_BODY, fill=(201, 230, 238), width_chars=26)
    return img


def scene_workflow() -> Image.Image:
    """Workflow scene."""

    img = base_card("一次模拟会经过哪些阶段？", "流程")
    draw = ImageDraw.Draw(img)
    steps = ["任务规划", "数据准备", "配置生成", "远程运行", "结果验证", "可视化报告", "优化迭代", "经验沉淀"]
    y = 520
    for i, step in enumerate(steps, start=1):
        x = 115 if i % 2 else 585
        if i % 2 == 1 and i > 1:
            y += 230
        rounded_rect(draw, (x, y, x + 380, y + 145), 24, fill=(255, 255, 255, 28), outline=(124, 211, 240, 85), width=2)
        draw.text((x + 34, y + 34), f"{i:02d}", font=FONT_H2, fill=(120, 229, 185))
        draw.text((x + 118, y + 50), step, font=FONT_BODY, fill=(245, 252, 255))
    return img


def scene_architecture() -> Image.Image:
    """Architecture scene."""

    img = base_card("总体架构可以看成四层", "架构")
    draw = ImageDraw.Draw(img)
    layers = [
        ("Runtime", "调度 LLM、上下文和循环流程"),
        ("Skill", "保存阶段提示词和领域知识"),
        ("Tool", "执行文件、下载、SSH、运行和验证"),
        ("Lifecycle", "记录项目、对话、案例、步骤和产物"),
    ]
    y = 535
    colors = [(74, 148, 189), (75, 160, 128), (171, 137, 73), (126, 111, 190)]
    for (name, desc), color in zip(layers, colors):
        rounded_rect(draw, (105, y, 975, y + 185), 30, fill=(*color, 90), outline=(255, 255, 255, 75), width=2)
        draw.text((155, y + 38), name, font=FONT_H2, fill=(255, 255, 255))
        draw.text((155, y + 105), desc, font=FONT_BODY, fill=(224, 240, 245))
        y += 225
    return img


def scene_capabilities() -> Image.Image:
    """Capability scene."""

    img = base_card("它目前能覆盖哪些任务？", "能力")
    draw = ImageDraw.Draw(img)
    items = [
        "WRF 中尺度模拟",
        "CDWL 雷达 FDDA",
        "WRF → PALM 动态耦合",
        "PALM smoke test 与输出收集",
        "L1/L2/L3/L4 验证",
        "结果可视化与优化建议",
    ]
    y = 565
    for item in items:
        draw.ellipse((125, y + 24, 157, y + 56), outline=(111, 235, 182), width=4)
        draw.text((190, y + 12), item, font=FONT_BODY, fill=(240, 250, 255))
        y += 145
    return img


def scene_sources() -> Image.Image:
    """Where to get information."""

    img = base_card("到哪里获取信息？", "获取")
    draw = ImageDraw.Draw(img)
    cards = [
        ("代码与发布包", "github.com/cainiaoxiaotao/WPAgent"),
        ("项目介绍", "README.md"),
        ("用户文档", "docs/user/README.md"),
        ("架构图与流程图", "docs/assets/images/"),
    ]
    y = 565
    for title, body in cards:
        rounded_rect(draw, (90, y, 990, y + 170), 26, fill=(255, 255, 255, 26), outline=(165, 229, 255, 80), width=2)
        draw.text((135, y + 36), title, font=FONT_H2, fill=(248, 253, 255))
        draw.text((135, y + 103), body, font=FONT_SMALL, fill=(177, 225, 233))
        y += 215
    return img


def scene_close() -> Image.Image:
    """Closing scene."""

    img = gradient_bg((7, 18, 34), (18, 55, 68)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    paste_logo(img, center=(540, 390), size=260)
    draw.text((540, 700), "WPAgent", font=FONT_TITLE, fill=(248, 253, 255), anchor="mm")
    draw_multiline(draw, (125, 830), "把 WRF、PALM 和 AI Agent 结合起来的科研仿真自动化系统。", FONT_H1, width_chars=21)
    rounded_rect(draw, (115, 1260, 965, 1455), 30, fill=(255, 255, 255, 28), outline=(150, 230, 255, 80), width=2)
    draw.text((540, 1325), "开源地址", font=FONT_H2, fill=(246, 253, 255), anchor="mm")
    draw.text((540, 1392), "github.com/cainiaoxiaotao/WPAgent", font=FONT_SMALL, fill=(156, 232, 201), anchor="mm")
    draw.text((540, 1690), "研究原型：正式模拟前请人工审查配置和结果", font=FONT_TINY, fill=(187, 211, 219), anchor="mm")
    return img


SCENES = [
    ("cover", 5.0, scene_cover),
    ("pain", 7.0, scene_pain_points),
    ("what", 7.0, scene_what),
    ("workflow", 8.0, scene_workflow),
    ("architecture", 8.0, scene_architecture),
    ("capabilities", 8.0, scene_capabilities),
    ("sources", 7.0, scene_sources),
    ("close", 5.0, scene_close),
]


def apply_motion(frame: Image.Image, t: float, duration: float) -> Image.Image:
    """Add subtle zoom-in motion so static cards feel less flat."""

    zoom = 1.0 + 0.018 * (t / max(duration, 0.01))
    nw, nh = int(W * zoom), int(H * zoom)
    resized = frame.resize((nw, nh), Image.LANCZOS)
    left = (nw - W) // 2
    top = (nh - H) // 2
    return resized.crop((left, top, left + W, top + H))


def write_script() -> None:
    """Write the voice-over draft used by the video."""

    text = """# WPAgent 抖音第一条视频口播稿

我最近做了一个项目，叫 WPAgent。

它是一个面向 WRF 和 PALM 多尺度微气象仿真的 AI 智能体。

简单说，用户不用一开始就手动写脚本、改 namelist、连服务器、查日志，而是用自然语言告诉它：我要模拟哪个区域、什么时间、什么分辨率、使用哪些数据。

WPAgent 会把这个需求拆成多个阶段，包括任务规划、数据准备、配置生成、远程运行、结果验证、可视化分析、优化迭代和经验沉淀。

它的架构可以简单理解为四层：Runtime 负责调度整个智能体运行；Skill 保存不同阶段的专业提示词和知识；Tool 真正执行文件操作、SSH、下载数据、运行 WRF/PALM；Lifecycle 记录项目、对话、模拟案例、运行步骤、配置版本和输出产物。

所以 WPAgent 不是一个单独脚本，而是一个把 WRF、PALM 和 AI Agent 结合起来的自动化仿真系统。

代码、文档和发布包已经放到 GitHub：github.com/cainiaoxiaotao/WPAgent。
"""
    SCRIPT_PATH.write_text(text, encoding="utf-8")


def main() -> None:
    """Generate video, cover, and script artifacts."""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cover = flatten(scene_cover())
    cover.save(COVER_PATH)
    write_script()

    scene_images = [(name, duration, flatten(maker())) for name, duration, maker in SCENES]
    writer = imageio.get_writer(
        VIDEO_PATH,
        fps=FPS,
        codec="libx264",
        quality=8,
        pixelformat="yuv420p",
        macro_block_size=1,
    )
    try:
        for _, duration, img in scene_images:
            total = int(duration * FPS)
            for i in range(total):
                t = i / FPS
                frame = apply_motion(img, t, duration)
                if i < FPS // 2:
                    alpha = i / (FPS // 2)
                    black = Image.new("RGB", (W, H), (0, 0, 0))
                    frame = Image.blend(black, frame, alpha)
                elif i > total - FPS // 2:
                    alpha = (total - i) / (FPS // 2)
                    black = Image.new("RGB", (W, H), (0, 0, 0))
                    frame = Image.blend(black, frame, max(0, alpha))
                writer.append_data(np.asarray(frame))
    finally:
        writer.close()

    print(f"video={VIDEO_PATH}")
    print(f"cover={COVER_PATH}")
    print(f"script={SCRIPT_PATH}")


if __name__ == "__main__":
    main()
