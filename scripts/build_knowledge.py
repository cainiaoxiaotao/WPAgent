"""知识库构建脚本 — 将 WRF/PALM 官网 HTML 快照处理成结构化 markdown。

用法: python scripts/build_knowledge.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from html.parser import HTMLParser

# 路径配置 — 可通过环境变量覆盖
HTML_DIR = Path(os.environ.get("WRF_HTML_DIR", "E:/迅雷下载/knowledge/wrf_user_guide/html"))
PALM_HTML_DIR = Path(os.environ.get("PALM_HTML_DIR", "E:/迅雷下载/knowledge/palm_new_document/PALM_LES_Model/docs.palm-model.org/25.10"))
KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"


class HTMLTextExtractor(HTMLParser):
    """提取 HTML 中的纯文本内容。"""

    def __init__(self):
        super().__init__()
        self._text = []
        self._skip = False
        self._skip_tags = {"script", "style", "nav", "footer", "header"}

    def handle_starttag(self, tag, attrs):
        if tag in self._skip_tags:
            self._skip = True
        if tag in ("p", "br", "tr", "h1", "h2", "h3", "h4", "li"):
            self._text.append("\n")

    def handle_endtag(self, tag):
        if tag in self._skip_tags:
            self._skip = False
        if tag in ("p", "h1", "h2", "h3", "h4", "li"):
            self._text.append("\n")

    def handle_data(self, data):
        if not self._skip:
            text = data.strip()
            if text:
                self._text.append(text + " ")

    def get_text(self):
        result = "".join(self._text)
        # 清理多余空白
        result = re.sub(r'\n{3,}', '\n\n', result)
        result = re.sub(r' {2,}', ' ', result)
        return result.strip()


def extract_text(html_path: Path) -> str:
    """从 HTML 文件中提取纯文本。"""
    try:
        raw = html_path.read_bytes()
        # 尝试多种编码
        for enc in ["utf-8", "gbk", "latin-1", "iso-8859-1"]:
            try:
                content = raw.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        else:
            content = raw.decode("utf-8", errors="replace")

        parser = HTMLTextExtractor()
        parser.feed(content)
        return parser.get_text()
    except Exception as e:
        return f""

# 自动忽略的不重要文件
SKIP_PATTERNS = [
    "backblue.gif", "fade.gif", ".css", ".js", ".png", ".jpg", ".svg",
    ".eot", ".ttf", ".woff", "cookies.txt",
    "hts-cache", "hts-in_progress",
]


def _should_skip(path: Path) -> bool:
    for pat in SKIP_PATTERNS:
        if pat in path.name or pat in str(path):
            return True
    return False


def scan_html_files():
    """扫描所有 HTML 文件并提取内容，生成初步的知识库。"""
    html_files = []
    for f in sorted(HTML_DIR.rglob("*.tmp")):
        if not _should_skip(f):
            html_files.append(f)

    print(f"找到 {len(html_files)} 个 HTML 文件")

    # 按主题分组
    topics = {}
    for f in html_files:
        rel = str(f.relative_to(HTML_DIR))
        # 识别主题
        if "physics" in rel.lower():
            key = "physics"
        elif "namelist" in rel.lower():
            key = "namelist"
        elif "troubleshooting" in rel.lower() or "forum" in rel.lower() or "running-issues" in rel.lower():
            key = "troubleshooting"
        elif "tutorial" in rel.lower() or "Basics" in rel:
            key = "tutorial"
        else:
            key = "other"
        topics.setdefault(key, []).append(f)

    # 提取关键文档
    print("\n=== 关键文档统计 ===")
    for key, files in sorted(topics.items()):
        print(f"  {key}: {len(files)} 个文件")
        for f in files[:3]:
            text = extract_text(f)
            print(f"    {f.name}: {len(text)} 字符")


def build_knowledge_base():
    """构建知识库 — 提取关键文档并输出结构化 markdown。"""
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    (KNOWLEDGE_DIR / "physics").mkdir(exist_ok=True)
    (KNOWLEDGE_DIR / "namelist").mkdir(exist_ok=True)
    (KNOWLEDGE_DIR / "troubleshooting").mkdir(exist_ok=True)
    (KNOWLEDGE_DIR / "experience").mkdir(exist_ok=True)
    (KNOWLEDGE_DIR / "palm").mkdir(exist_ok=True)

    # 如果源目录不存在，只创建目录结构后退出
    if not HTML_DIR.exists():
        print(f"  源目录不存在: {HTML_DIR}")
        print(f"  设置 WRF_HTML_DIR 环境变量指定 WRF 文档路径")
        print(f"  或设置 PALM_HTML_DIR 环境变量指定 PALM 文档路径")
        return

    # 1. 处理 namelist 最佳实践文档
    _process_file(
        "namelist_best_prac_wrf.html.tmp",
        "namelist/wrf_params.md",
        "WRF namelist 参数最佳实践",
    )
    _process_file(
        "namelist_best_prac_wps.html.tmp",
        "namelist/wps_params.md",
        "WPS namelist 参数最佳实践",
    )
    _process_file(
        "namelist_variables.html.tmp",
        "namelist/variables_reference.md",
        "WRF namelist 变量参考",
    )

    # 2. 处理物理方案文档
    physics_dir = HTML_DIR / "www2.mmm.ucar.edu" / "wrf" / "users" / "physics"
    if physics_dir.exists():
        for f in sorted(physics_dir.glob("*.tmp")):
            target = f"physics/{f.stem.replace('.html', '')}.md"
            _process_file_from_path(f, target)

    # 3. 处理教程
    _process_file(
        "wrf.php.tmp",
        "tutorial/wrf_basics.md",
        "WRF 基础教程",
    )

    # 4. 处理 PALM 文档
    _process_palm_docs()

    print("\n知识库构建完成!")


def _process_palm_docs():
    """处理 PALM 文档。"""
    if not PALM_HTML_DIR.exists():
        print(f"  PALM 源目录不存在: {PALM_HTML_DIR}")
        return

    palm_targets = [
        ("Guide/LES_Model/index.html", "palm/les_model_guide.md", "PALM LES 模型指南"),
        ("app/land_surface_parameters", "palm/land_surface_parameters.md", "PALM 陆面参数"),
        ("app/urban_surface_parameters", "palm/urban_surface_parameters.md", "PALM 城市表面参数"),
        ("app/radiation_parameters", "palm/radiation_parameters.md", "PALM 辐射参数"),
        ("tec/microphysics", "palm/microphysics.md", "PALM 微物理"),
    ]

    for html_path, md_path, title in palm_targets:
        full_path = PALM_HTML_DIR / html_path
        if full_path.exists():
            _process_file_from_path(full_path, md_path)
        else:
            # 尝试加 .html 后缀
            full_path_html = PALM_HTML_DIR / f"{html_path}.html"
            if full_path_html.exists():
                _process_file_from_path(full_path_html, md_path)
            else:
                print(f"  未找到: {html_path}")


def _process_file(html_name: str, md_path: str, title: str):
    """处理已知路径下的 HTML 文件。"""
    # 搜索所有子目录
    for f in sorted(HTML_DIR.rglob(html_name)):
        _process_file_from_path(f, md_path)
        return
    print(f"  未找到: {html_name}")


def _process_file_from_path(html_path: Path, md_path: str):
    """处理单个 HTML 文件并输出 markdown。"""
    text = extract_text(html_path)
    if len(text) < 50:
        return

    output = KNOWLEDGE_DIR / md_path
    output.parent.mkdir(parents=True, exist_ok=True)

    # 简单清理
    lines = text.split("\n")
    cleaned = []
    for line in lines:
        line = line.strip()
        if line and len(line) > 2:
            cleaned.append(line)

    content = "\n\n".join(cleaned[:200])  # 最多 200 段
    output.write_text(content, encoding="utf-8")
    print(f"  → {md_path} ({len(content)} 字符)")


if __name__ == "__main__":
    print("=" * 60)
    print("  知识库构建工具")
    print("=" * 60)
    build_knowledge_base()
