"""从 WARC 格式的 HTML 快照中提取纯文本内容。"""

import re, sys
from pathlib import Path
from html.parser import HTMLParser


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._text = []
        self._skip = False
        self._skip_tags = {"script", "style", "nav", "footer"}

    def handle_starttag(self, tag, attrs):
        if tag in self._skip_tags:
            self._skip = True
        if tag in ("p", "br", "tr", "h1", "h2", "h3", "h4", "li", "div"):
            self._text.append("\n")

    def handle_endtag(self, tag):
        if tag in self._skip_tags:
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            t = data.strip()
            if t:
                self._text.append(t + " ")

    def get_text(self):
        result = "".join(self._text)
        result = re.sub(r'\n{3,}', '\n\n', result)
        result = re.sub(r' {2,}', ' ', result)
        # 去掉过长的空白行
        lines = [l.strip() for l in result.split('\n') if l.strip()]
        return '\n'.join(lines[:500])  # 最多500行


def strip_warc_header(raw: bytes) -> bytes:
    """去掉 WARC 二进制头部，找到 HTML 内容。"""
    # 查找 <html 或 <!DOCTYPE 标签
    for marker in [b'<html', b'<!DOCTYPE', b'<HTML']:
        idx = raw.find(marker)
        if idx > 0:
            return raw[idx:]
    return raw


def extract_from_file(path: Path) -> str:
    try:
        raw = path.read_bytes()
        # 去掉 WARC 头部
        html_raw = strip_warc_header(raw)
        # 尝试多种编码
        for enc in ["utf-8", "iso-8859-1", "gbk", "latin-1"]:
            try:
                content = html_raw.decode(enc)
                break
            except:
                continue
        else:
            content = html_raw.decode("utf-8", errors="replace")

        parser = TextExtractor()
        parser.feed(content)
        return parser.get_text()
    except Exception as e:
        return f""


if __name__ == "__main__":
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        if path.exists():
            print(extract_from_file(path))
        else:
            print(f"文件不存在: {path}")
    else:
        # 测试：提取 namelist 最佳实践
        base = Path("E:/迅雷下载/knowledge/wrf_user_guide/html")
        targets = [
            "www2.mmm.ucar.edu/wrf/users/namelist_best_prac_wrf.html.tmp",
            "www2.mmm.ucar.edu/wrf/users/namelist_best_prac_wps.html.tmp",
            "www2.mmm.ucar.edu/wrf/users/wrf_users_guide/build/html/namelist_variables-2.html.tmp",
        ]
        for t in targets:
            f = base / t
            if f.exists():
                text = extract_from_file(f)
                print(f"\n{'='*60}")
                print(f"  {f.name} ({len(text)} 字符)")
                print(f"{'='*60}")
                print(text[:2000])
                print("...")
