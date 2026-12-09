#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
钩玄 gouxuan — 任意文件 → 干净 Markdown（纯标准库单文件）

铭文：韩愈《进学解》「记事者必提其要，纂言者必钩其玄」。
纂言钩玄：从纷繁格式中提炼干净正文。

支持（纯标准库，零依赖）：
  文档    DOCX / ODT / EPUB / PDF(尽力) / RTF(尽力)
  表格    XLSX / ODS / CSV / TSV
  演示    PPTX / ODP(尽力)
  网页    HTML / HTM
  数据    JSON / XML(尽力)
  归档    ZIP（清单）
  图片    PNG / JPEG / GIF / BMP（元数据；不做 OCR）
  音视频  MP3 / WAV / MP4 / M4A（元数据；不做转写）
  文本    TXT / MD 及其他未知文本

安全边界（吸取上游 CVE 教训，面从设计上消除）：
  - 只接受本地文件路径与内存字节，绝无 URL 拉取（无 SSRF 面）；
  - 绝不落盘解包，ZIP 内条目仅内存读取（无路径穿越面）；
  - 文件大小上限 200MB，解包后总量上限 512MB，条目数上限 10000（防炸弹）；
  - XML 解析不处理外部实体；坏文件优雅降级为错误说明，不崩溃。

用法：
  python3 gouxuan.py 文件 [文件...]        # 转换为 Markdown 打到 stdout
  python3 gouxuan.py --mcp                 # MCP stdio 服务（JSON-RPC 2.0）
  python3 gouxuan.py --formats             # 列出支持格式
"""
import sys, os, re, io, json, csv, zlib, struct, zipfile, argparse
from xml.etree import ElementTree as ET
from html.parser import HTMLParser

MAX_FILE = 200 * 1024 * 1024
MAX_UNPACKED = 512 * 1024 * 1024
MAX_ENTRIES = 10000

# ============================================================
# HTML → Markdown
# ============================================================
_BLOCK = {"p","div","section","article","header","footer","main","figure",
          "h1","h2","h3","h4","h5","h6","ul","ol","li","table","tr","pre",
          "blockquote","hr","br","address"}
_SKIP = {"script","style","noscript","template","head"}

class _HTML2MD(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []          # (kind, text) kind: t=text, b=block-break
        self.stack = []        # list context counters
        self.list_stack = []   # ('ul'|'ol', counter)
        self.cell = None       # current table cell buffer
        self.row = None
        self.rows = []
        self.in_skip = 0
        self.href = None
        self.img_alt = None
        self.img_src = None
        self.code_block = False

    # -- helpers --
    def _emit(self, s): self.out.append(("t", s))
    def _brk(self):
        if self.out and self.out[-1] != ("b", ""):
            self.out.append(("b", ""))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in _SKIP:
            self.in_skip += 1; return
        if self.in_skip: return
        if tag in ("h1","h2","h3","h4","h5","h6"):
            self._brk(); self._emit("#" * int(tag[1]) + " ")
        elif tag == "p": self._brk()
        elif tag == "br": self._emit("\n")
        elif tag == "hr": self._brk(); self._emit("\n---\n"); self._brk()
        elif tag in ("ul","ol"):
            self._brk(); self.list_stack.append([tag, 0])
        elif tag == "li":
            if not self.list_stack: self.list_stack.append(["ul", 0])
            self._brk()
            kind = self.list_stack[-1][0]
            if kind == "ol":
                self.list_stack[-1][1] += 1
                self._emit("%d. " % self.list_stack[-1][1])
            else:
                self._emit("- ")
        elif tag == "blockquote": self._brk(); self._emit("> ")
        elif tag == "pre": self._brk(); self.code_block = True; self._emit("\n```\n")
        elif tag == "table": self._brk(); self.rows = []
        elif tag == "tr": self.row = []
        elif tag in ("td","th"): self.cell = []
        elif tag == "a": self.href = a.get("href", "")
        elif tag == "img":
            alt = (a.get("alt") or "").strip()
            src = (a.get("src") or "").strip()
            if alt or src: self._emit("![%s](%s)" % (alt, src))
        elif tag == "code": self._emit("`")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            if self.in_skip: self.in_skip -= 1
            return
        if self.in_skip: return
        if tag in ("h1","h2","h3","h4","h5","h6"): self._brk()
        elif tag == "p": self._brk()
        elif tag == "pre": self._emit("\n```\n"); self._brk(); self.code_block = False
        elif tag in ("ul","ol"):
            if self.list_stack: self.list_stack.pop()
            self._brk()
        elif tag == "li": self._brk()
        elif tag == "tr":
            if self.row is not None:
                self.rows.append(self.row); self.row = None
        elif tag in ("td","th"):
            if self.cell is not None and self.row is not None:
                self.row.append(" ".join("".join(self.cell).split()))
                self.cell = None
        elif tag == "table":
            self._flush_table()
        elif tag == "a":
            self.href = None
        elif tag == "code": self._emit("`")
        elif tag in _BLOCK: self._brk()

    def handle_data(self, data):
        if self.in_skip: return
        if self.cell is not None:
            self.cell.append(data); return
        txt = data
        if not self.code_block:
            txt = re.sub(r"\s+", " ", txt)
            if not txt.strip() and not self.out:
                return
        self._emit(txt)

    def _flush_table(self):
        if not self.rows: return
        rows = self.rows[:]
        self.rows = []
        width = max(len(r) for r in rows)
        for r in rows:
            r += [""] * (width - len(r))
        out = ["| " + " | ".join(rows[0]) + " |",
               "|" + "|".join([" --- "] * width) + "|"]
        for r in rows[1:]:
            out.append("| " + " | ".join(r) + " |")
        self._brk()
        self._emit("\n".join(out))
        self._brk()

    def close(self):
        super().close()
        if self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
        if self.row is not None:
            self.rows.append(self.row)
        self._flush_table()

    def result(self):
        buf, pieces = [], []
        for kind, text in self.out:
            if kind == "b":
                if pieces and pieces[-1].strip():
                    buf.append("".join(pieces).strip()); pieces = []
            else:
                pieces.append(text)
        if pieces:
            buf.append("".join(pieces).strip())
        lines, prev_blank = [], True
        for para in buf:
            para = para.strip()
            if not para: continue
            lines.append(para); lines.append("")
        return "\n".join(lines).strip() + "\n"

def html_to_md(data: bytes) -> str:
    for enc in ("utf-8", "gb18030", "latin-1"):
        try: text = data.decode(enc); break
        except (UnicodeDecodeError, LookupError): continue
    else:
        text = data.decode("utf-8", "replace")
    p = _HTML2MD()
    try:
        p.feed(text); p.close()
        return p.result()
    except Exception as e:
        return "> [钩玄] HTML 解析失败：%s" % e

# ============================================================
# OOXML: DOCX / XLSX / PPTX
# ============================================================
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

def _zip_guard(zf):
    if len(zf.namelist()) > MAX_ENTRIES:
        raise ValueError("条目数超限")
    total = sum(i.file_size for i in zf.infolist())
    if total > MAX_UNPACKED:
        raise ValueError("解包总量超限（疑似压缩炸弹）")

def _xml_root(zf, path):
    with zf.open(path) as f:
        return ET.parse(f).getroot()

def _runs_text(p):
    """提取一个 w:p / a:p 段落文本（含粗斜体标记）"""
    parts = []
    for r in p.iter():
        if r.tag == _W + "t":
            parts.append(r.text or "")
        elif r.tag == _W + "tab":
            parts.append("\t")
        elif r.tag in (_W + "br", _W + "cr"):
            parts.append("\n")
        elif r.tag == _A + "t":
            parts.append(r.text or "")
    return "".join(parts)

def _para_style(p):
    for st in p.iter(_W + "pStyle"):
        v = st.get(_W + "val", "")
        m = re.match(r"[Hh]eading(\d)", v)
        if m: return int(m.group(1))
        if v.lower() in ("title", "subtitle"): return 1
    return None

def _para_is_list(p):
    return any(True for _ in p.iter(_W + "numPr"))

def docx_to_md(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        root = _xml_root(zf, "word/document.xml")
    lines = []
    body = root.find(_W + "body")
    if body is None: body = root
    for child in body.iter():
        pass  # iter over everything would duplicate; walk top-level instead
    def walk(el):
        for child in el:
            if child.tag == _W + "p":
                text = _runs_text(child).strip()
                if not text: continue
                lvl = _para_style(child)
                if lvl: lines.append("#" * lvl + " " + text)
                elif _para_is_list(child): lines.append("- " + text)
                else: lines.append(text)
                lines.append("")
            elif child.tag == _W + "tbl":
                grid = []
                for tr in child.findall(_W + "tr"):
                    row = []
                    for tc in tr.findall(_W + "tc"):
                        cell = " ".join(
                            t.strip() for t in
                            (_runs_text(p) for p in tc.iter(_W + "p")) if t.strip())
                        row.append(cell.replace("|", "\\|") or " ")
                    grid.append(row)
                if grid:
                    w = max(len(r) for r in grid)
                    grid = [r + [" "] * (w - len(r)) for r in grid]
                    lines.append("| " + " | ".join(grid[0]) + " |")
                    lines.append("|" + "|".join([" --- "] * w) + "|")
                    for r in grid[1:]:
                        lines.append("| " + " | ".join(r) + " |")
                    lines.append("")
            else:
                walk(child)
    walk(body)
    return "\n".join(lines).strip() + "\n"

_XL_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

def _col_to_idx(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    n = 0
    if m:
        for ch in m.group(1): n = n * 26 + ord(ch) - 64
    return n - 1

def xlsx_to_md(data: bytes) -> str:
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        shared = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = _xml_root(zf, "xl/sharedStrings.xml")
            for si in root.findall(_XL_MAIN + "si"):
                shared.append("".join(t.text or "" for t in si.iter(_XL_MAIN + "t")))
        # 工作表名
        names = {}
        if "xl/workbook.xml" in zf.namelist():
            wb = _xml_root(zf, "xl/workbook.xml")
            for i, sh in enumerate(wb.iter(_XL_MAIN + "sheet")):
                names[i] = sh.get("name", "Sheet%d" % (i + 1))
        sheets = sorted(n for n in zf.namelist()
                        if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        for idx, sp in enumerate(sheets):
            root = _xml_root(zf, sp)
            rows_out = []
            for row in root.iter(_XL_MAIN + "row"):
                cells = {}
                for c in row.findall(_XL_MAIN + "c"):
                    ref = c.get("r", ""); t = c.get("t", "")
                    if t == "s":
                        v = c.find(_XL_MAIN + "v")
                        val = shared[int(v.text)] if v is not None and v.text and int(v.text) < len(shared) else ""
                    elif t == "inlineStr":
                        is_el = c.find(_XL_MAIN + "is")
                        val = "".join(x.text or "" for x in is_el.iter(_XL_MAIN + "t")) if is_el is not None else ""
                    else:
                        v = c.find(_XL_MAIN + "v")
                        val = v.text if v is not None and v.text else ""
                    ci = _col_to_idx(ref)
                    cells[ci] = (val or "").strip()
                if cells:
                    w = max(cells) + 1
                    rows_out.append([cells.get(i, "") for i in range(w)])
            if not rows_out: continue
            width = max(len(r) for r in rows_out)
            rows_out = [r + [""] * (width - len(r)) for r in rows_out]
            out.append("## " + names.get(idx, "Sheet%d" % (idx + 1)))
            out.append("")
            out.append("| " + " | ".join(rows_out[0]) + " |")
            out.append("|" + "|".join([" --- "] * width) + "|")
            for r in rows_out[1:2000]:
                out.append("| " + " | ".join(x.replace("|", "\\|") for x in r) + " |")
            out.append("")
    return "\n".join(out).strip() + "\n"

def pptx_to_md(data: bytes) -> str:
    slides_md = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        slides = sorted((n for n in zf.namelist()
                         if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                        key=lambda n: int(re.search(r"\d+", n).group()))
        for n in slides:
            root = _xml_root(zf, n)
            paras = []
            for p in root.iter(_A + "p"):
                t = "".join(x.text or "" for x in p.iter(_A + "t")).strip()
                if t: paras.append(t)
            if not paras: continue
            body = ["## " + paras[0]]
            body += [""] + ["- " + x for x in paras[1:]]
            slides_md.append("\n".join(body))
    if not slides_md: return ""
    return "\n\n---\n\n".join(slides_md) + "\n"

# ============================================================
# ODF: ODT / ODS / ODP
# ============================================================
_T = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
def odf_to_md(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        root = _xml_root(zf, "content.xml")
    lines = []
    for el in root.iter():
        if el.tag == _T + "h":
            lvl = min(int(el.get(_T + "outline-level", "1")), 6)
            txt = "".join(el.itertext()).strip()
            if txt: lines += ["#" * lvl + " " + txt, ""]
        elif el.tag == _T + "p":
            txt = "".join(el.itertext()).strip()
            if txt: lines += [txt, ""]
    return "\n".join(lines).strip() + "\n"

# ============================================================
# EPUB
# ============================================================
def epub_to_md(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        root = _xml_root(zf, "META-INF/container.xml")
        opf_path = None
        for rf in root.iter():
            if rf.tag.endswith("rootfile"):
                opf_path = rf.get("full-path"); break
        if not opf_path: raise ValueError("EPUB 缺 container 指引")
        opf = _xml_root(zf, opf_path)
        base = os.path.dirname(opf_path)
        items = {}
        for it in opf.iter():
            if it.tag.endswith("manifest") or True:
                if it.get and it.get("id") and it.get("href"):
                    items[it.get("id")] = it.get("href")
        order = []
        for sp in opf.iter():
            if sp.get and sp.get("idref") and sp.tag.endswith("itemref"):
                order.append(sp.get("idref"))
        if not order: order = list(items)
        parts = []
        for idref in order:
            href = items.get(idref)
            if not href: continue
            path = os.path.normpath(os.path.join(base, href)).replace("\\", "/")
            if path not in zf.namelist(): continue
            with zf.open(path) as f:
                md = html_to_md(f.read())
            if md.strip(): parts.append(md.strip())
    return ("\n\n---\n\n".join(parts) + "\n") if parts else ""

# ============================================================
# PDF（尽力文本提取；扫描件/CID 字体如实标注）
# ============================================================
def pdf_to_md(data: bytes) -> str:
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1)
        try: dec = zlib.decompress(raw)
        except Exception: continue
        if b"BT" not in dec: continue
        page = []
        for tm in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj|\[(?:[^\[\]\\]|\\.)*\]\s*TJ", dec, re.S):
            seg = tm.group(0)
            for sm in re.finditer(rb"\((?:\\.|[^\\()])*\)", seg, re.S):
                s = sm.group(0)[1:-1]
                s = s.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
                page.append(s.decode("latin-1"))
        if page:
            texts.append("".join(page))
    if not texts:
        return ("> [钩玄] 该 PDF 无可提取文本（可能为扫描件或使用 CID/嵌入字体编码），\n"
                "> 纯标准库实现不做 OCR，请知悉此边界。\n")
    body = "\n\n".join("Page %d\n\n%s" % (i + 1, t) for i, t in enumerate(texts))
    return body + "\n"

# ============================================================
# RTF（尽力）
# ============================================================
def rtf_to_md(data: bytes) -> str:
    try: text = data.decode("latin-1")
    except Exception: return ""
    out, i, n = [], 0, len(text)
    depth = 0
    while i < n:
        c = text[i]
        if c == "{": depth += 1; i += 1
        elif c == "}": depth = max(0, depth - 1); i += 1
        elif c == "\\":
            m = re.match(r"\\([a-z]+)(-?\d+)? ?", text[i:])
            if m:
                word = m.group(1)
                if word in ("par", "line"): out.append("\n")
                i += m.end()
            else:
                i += 2
        elif c in "\r\n":
            i += 1
        else:
            if depth <= 1: out.append(c)
            i += 1
    txt = "".join(out)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip() + "\n"

# ============================================================
# 媒体元数据
# ============================================================
def _img_meta(data: bytes, name: str) -> str:
    kind, dims, extra = "未知", "", []
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        kind = "PNG"
        w, h = struct.unpack(">II", data[16:24])
        dims = "%d×%d" % (w, h)
    elif data[:2] == b"\xff\xd8":
        kind = "JPEG"
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF: i += 1; continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                dims = "%d×%d" % (w, h); break
            elif marker == 0xD8: i += 2
            elif marker == 0xD9: break
            else:
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                if seg < 2: break
                i += 2 + seg
    elif data[:3] == b"GIF":
        kind = "GIF"
        w, h = struct.unpack("<HH", data[6:10])
        dims = "%d×%d" % (w, h)
    elif data[:2] == b"BM" and len(data) > 26:
        kind = "BMP"
        w, h = struct.unpack("<ii", data[18:26])
        dims = "%d×%d" % (abs(w), abs(h))
    lines = ["## %s" % name, "",
             "| 属性 | 值 |", "| --- | --- |",
             "| 格式 | %s |" % kind,
             "| 大小 | %s |" % _human(len(data))]
    if dims: lines.append("| 尺寸 | %s |" % dims)
    lines += ["", "> [钩玄] 图片仅提取元数据，不做 OCR；正文内容需外部 OCR 工具。", ""]
    return "\n".join(lines)

def _mp3_meta(data: bytes, name: str) -> str:
    info = {}
    if data[:3] == b"ID3":
        ver = data[3]
        size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
        pos = 10
        end = min(10 + size, len(data))
        while pos + 10 <= end:
            fid = data[pos:pos + 4]
            if fid == b"\x00\x00\x00\x00": break
            fsz = int.from_bytes(data[pos + 4:pos + 8], "big")
            if fsz <= 0 or pos + 10 + fsz > len(data): break
            body = data[pos + 10:pos + 10 + fsz]
            if body[:1] in (b"\x00", b"\x01", b"\x02", b"\x03"):
                enc = body[1:2]
                try:
                    if enc == b"\x01":
                        val = body[1:].decode("utf-16", "replace")
                    elif enc == b"\x02":
                        val = body[1:].decode("utf-16-be", "replace")
                    elif enc == b"\x03":
                        val = body[1:].decode("utf-8", "replace")
                    else:  # 0x00 声称 latin-1，但实际常被写成 UTF-8，先试 UTF-8
                        try:
                            val = body[1:].decode("utf-8")
                        except UnicodeDecodeError:
                            val = body[1:].decode("latin-1", "replace")
                    val = val.strip("\x00 ").strip()
                except Exception:
                    val = ""
                if val: info[fid.decode("latin-1", "replace")] = val
            pos += 10 + fsz
    names = {"TIT2": "标题", "TPE1": "艺术家", "TALB": "专辑", "TDRC": "年份", "TRCK": "音轨", "TCON": "流派"}
    lines = ["## %s" % name, "", "| 属性 | 值 |", "| --- | --- |", "| 格式 | MP3 |",
             "| 大小 | %s |" % _human(len(data))]
    for k, label in names.items():
        if k in info: lines.append("| %s | %s |" % (label, info[k].replace("|", "\\|")))
    lines += ["", "> [钩玄] 音频仅提取元数据，不做转写；逐字稿需外部语音识别。", ""]
    return "\n".join(lines)

def _mp4_meta(data: bytes, name: str) -> str:
    info = {}
    def walk(buf, base, depth=0):
        if depth > 6: return
        i = 0
        while i + 8 <= len(buf):
            sz = int.from_bytes(buf[i:i + 4], "big")
            typ = buf[i + 4:i + 8]
            if sz < 8: break
            body = buf[i + 8:i + sz]
            path = base + "." + typ.decode("latin-1", "replace")
            if typ in (b"moov", b"udta", b"meta", b"ilst", b"trak"):
                if typ == b"meta": body = body[4:]
                walk(body, path, depth + 1)
            elif typ == b"data" and base:
                key = base.split(".")[-1]
                val = body[8:].decode("utf-8", "replace").strip("\x00 ").strip()
                if val and key not in info: info[key] = val
            elif typ == b"tkhd" and "dims" not in info:
                if len(body) >= 84:
                    w = int.from_bytes(body[80:84], "big") >> 16
                    h = int.from_bytes(body[84:88], "big") >> 16 if len(body) >= 88 else 0
                    if w: info["dims"] = "%d×%d" % (w, h)
            i += sz
    walk(data, "")
    names = {"nam": "标题", "ART": "艺术家", "alb": "专辑", "day": "日期",
             "covr": "封面", "gnr": "流派", "too": "编码器"}
    lines = ["## %s" % name, "", "| 属性 | 值 |", "| --- | --- |",
             "| 格式 | MP4/M4A |", "| 大小 | %s |" % _human(len(data))]
    if "dims" in info: lines.append("| 尺寸 | %s |" % info.pop("dims"))
    for k, label in names.items():
        if k in info: lines.append("| %s | %s |" % (label, info[k].replace("|", "\\|")))
    lines += ["", "> [钩玄] 音视频仅提取元数据，不做转写；逐字稿需外部语音识别。", ""]
    return "\n".join(lines)

# ============================================================
# ZIP 清单 / CSV / JSON / 文本
# ============================================================
def zip_to_md(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        lines = ["## %s" % name, "", "| 条目 | 大小 | 压缩后 |", "| --- | --- | --- |"]
        for i in zf.infolist()[:2000]:
            lines.append("| %s | %s | %s |" % (i.filename.replace("|", "\\|"),
                                               _human(i.file_size), _human(i.compress_size)))
        lines.append("")
    return "\n".join(lines)

def csv_to_md(text: str) -> str:
    rows = list(csv.reader(io.StringIO(text)))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows: return ""
    w = max(len(r) for r in rows)
    rows = [r + [""] * (w - len(r)) for r in rows]
    out = ["| " + " | ".join(x.replace("|", "\\|") or " " for x in rows[0]) + " |",
           "|" + "|".join([" --- "] * w) + "|"]
    for r in rows[1:2000]:
        out.append("| " + " | ".join(x.replace("|", "\\|") for x in r) + " |")
    return "\n".join(out) + "\n"

def _human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024: return "%d %s" % (n, unit) if unit == "B" else "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f TB" % n

# ============================================================
# 分发
# ============================================================
EXT_MAP = {
    ".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx",
    ".odt": "odf", ".ods": "odf", ".odp": "odf",
    ".epub": "epub", ".pdf": "pdf", ".rtf": "rtf",
    ".html": "html", ".htm": "html",
    ".csv": "csv", ".tsv": "csv",
    ".png": "img", ".jpg": "img", ".jpeg": "img", ".gif": "img", ".bmp": "img",
    ".mp3": "mp3", ".wav": "mp3",
    ".mp4": "mp4", ".m4a": "mp4", ".mov": "mp4",
    ".zip": "zip",
    ".json": "json", ".xml": "xml",
    ".txt": "text", ".md": "text", ".text": "text", ".log": "text",
    ".py": "text", ".js": "text", ".ts": "text", ".java": "text", ".c": "text",
    ".cpp": "text", ".go": "text", ".rs": "text", ".sh": "text", ".yaml": "text",
    ".yml": "text", ".toml": "text", ".ini": "text", ".conf": "text",
}

def _detect_kind(data: bytes, name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    if ext in EXT_MAP: return EXT_MAP[ext]
    # 嗅探
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:2] == b"\xff\xd8" or data[:3] == b"GIF": return "img"
    if data[:4] == b"PK\x03\x04": return "zip"
    if data[:5] == b"%PDF-": return "pdf"
    if data[:3] == b"ID3": return "mp3"
    if data[:4] in (b"RIFF",): return "mp3"
    if data[:4] in (b"ftyp",): return "mp4"
    if data[:2] == b"BM": return "img"
    if b"\x00" not in data[:4096]: return "text"
    return "binary"

def convert_bytes(data: bytes, name: str = "input") -> str:
    if len(data) > MAX_FILE:
        return "> [钩玄] 文件超过 %dMB 上限，拒绝处理。\n" % (MAX_FILE // 1024 // 1024)
    kind = _detect_kind(data, name)
    ext = os.path.splitext(name)[1].lower()
    try:
        if kind == "docx": return docx_to_md(data)
        if kind == "xlsx": return xlsx_to_md(data)
        if kind == "pptx": return pptx_to_md(data)
        if kind == "odf": return odf_to_md(data)
        if kind == "epub": return epub_to_md(data)
        if kind == "pdf": return pdf_to_md(data)
        if kind == "rtf": return rtf_to_md(data)
        if kind == "html": return html_to_md(data)
        if kind == "zip": return zip_to_md(data, name)
        if kind == "img": return _img_meta(data, name)
        if kind == "mp3":
            return _mp3_meta(data, name) if data[:3] == b"ID3" else _txt_or_meta(data, name)
        if kind == "mp4": return _mp4_meta(data, name)
        if kind == "csv":
            text = data.decode("utf-8", "replace")
            if ext == ".tsv": text = text  # csv reader with delimiter
            return csv_to_md(text.replace("\t", ",") if ext == ".tsv" else text)
        if kind == "json":
            obj = json.loads(data.decode("utf-8", "replace"))
            return "```json\n%s\n```\n" % json.dumps(obj, ensure_ascii=False, indent=2)[:200000]
        if kind == "xml":
            md = html_to_md(data)
            return md if md.strip() else "```xml\n%s\n```\n" % data.decode("utf-8", "replace")[:100000]
        if kind == "text": return _text_to_md(data, name)
        return "> [钩玄] 无法识别的二进制格式（%s）。" % name
    except zipfile.BadZipFile:
        return "> [钩玄] 文件损坏或非有效容器格式（%s）。" % name
    except (ET.ParseError, ValueError, KeyError, struct.error) as e:
        return "> [钩玄] 解析失败（%s）：%s" % (name, e)

def _txt_or_meta(data, name):
    return _text_to_md(data, name)

def _text_to_md(data: bytes, name: str) -> str:
    for enc in ("utf-8", "gb18030"):
        try: text = data.decode(enc); break
        except UnicodeDecodeError: continue
    else:
        return "> [钩玄] 无法按常见文本编码解码（%s）。" % name
    if not text.strip(): return ""
    if "\x00" in text[:1024]: return "> [钩玄] 疑似二进制文件（%s）。" % name
    ext = os.path.splitext(name)[1].lower()
    code_ext = {".py",".js",".ts",".java",".c",".cpp",".go",".rs",".sh",".yaml",".yml",".toml",".ini",".conf",".json"}
    if ext in code_ext:
        lang = ext[1:]
        return "```%s\n%s\n```\n" % (lang, text[:200000])
    return text.strip() + "\n"

def convert_file(path: str) -> str:
    # 安全：拒绝 URL、只读本地路径
    if "://" in path or path.startswith(("http://", "https://", "ftp://", "file:")):
        return "> [钩玄] 拒绝 URL 输入，仅接受本地文件路径（无网络面是设计边界）。"
    if not os.path.isfile(path):
        return "> [钩玄] 文件不存在：%s" % path
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_FILE + 1)
    except OSError as e:
        return "> [钩玄] 读取失败：%s" % e
    return convert_bytes(data, os.path.basename(path))

def supported_formats() -> str:
    return ("钩玄 gouxuan 支持格式（纯标准库）：\n"
            "  文档: docx odt epub pdf(尽力) rtf(尽力)\n"
            "  表格: xlsx ods csv tsv\n"
            "  演示: pptx\n"
            "  网页: html htm\n"
            "  数据: json xml\n"
            "  归档: zip(清单)\n"
            "  图片: png jpg gif bmp（仅元数据，无 OCR）\n"
            "  音视频: mp3 wav mp4 m4a（仅元数据，无转写）\n"
            "  文本: txt md 及常见代码文件\n"
            "边界：无 URL 拉取、无 OCR、无语音转写、PDF 复杂编码尽力而为。\n")

# ============================================================
# MCP stdio（JSON-RPC 2.0，换行分帧）
# ============================================================
TOOLS = [
    {"name": "convert_file",
     "description": "将本地文件转换为干净的 Markdown。仅接受本地路径，拒绝 URL（无网络面）。",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string", "description": "本地文件路径"}},
         "required": ["path"]}},
    {"name": "convert_bytes",
     "description": "将 base64 编码的文件内容转换为 Markdown。",
     "inputSchema": {"type": "object", "properties": {
         "data_b64": {"type": "string", "description": "文件内容的 base64 编码"},
         "name": {"type": "string", "description": "文件名（用于格式识别）"}},
         "required": ["data_b64"]}},
    {"name": "supported_formats",
     "description": "列出钩玄支持的格式与能力边界。",
     "inputSchema": {"type": "object", "properties": {}}},
]

def _rpc_ok(req_id, result):
    return json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result}, ensure_ascii=False)

def _rpc_err(req_id, code, msg):
    return json.dumps({"jsonrpc": "2.0", "id": req_id,
                       "error": {"code": code, "message": msg}}, ensure_ascii=False)

def mcp_handle(line: str) -> str:
    try:
        req = json.loads(line)
    except ValueError:
        return _rpc_err(None, -32700, "Parse error")
    method = req.get("method", "")
    req_id = req.get("id")
    if method == "initialize":
        return _rpc_ok(req_id, {
            "protocolVersion": req.get("params", {}).get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "gouxuan", "version": "0.1.0",
                           "title": "钩玄 gouxuan — 任意文件转 Markdown"}})
    if method == "ping":
        return _rpc_ok(req_id, {})
    if method == "tools/list":
        return _rpc_ok(req_id, {"tools": TOOLS})
    if method == "tools/call":
        params = req.get("params", {})
        name = params.get("name", "")
        args = params.get("arguments", {})
        try:
            if name == "convert_file":
                md = convert_file(args.get("path", ""))
            elif name == "convert_bytes":
                import base64
                raw = base64.b64decode(args.get("data_b64", ""))
                md = convert_bytes(raw, args.get("name", "input"))
            elif name == "supported_formats":
                md = supported_formats()
            else:
                return _rpc_err(req_id, -32602, "Unknown tool: %s" % name)
        except Exception as e:
            md = "> [钩玄] 内部错误：%s" % e
        return _rpc_ok(req_id, {"content": [{"type": "text", "text": md}]})
    if req_id is not None:
        return _rpc_err(req_id, -32601, "Method not found: %s" % method)
    return ""  # notification

def mcp_serve():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try:
            resp = mcp_handle(line)
        except Exception as e:
            resp = _rpc_err(None, -32603, "Internal error: %s" % e)
        if resp:
            sys.stdout.write(resp + "\n")
            sys.stdout.flush()

# ============================================================
# CLI
# ============================================================
def main():
    ap = argparse.ArgumentParser(add_help=False, description="钩玄 gouxuan — 任意文件转干净 Markdown")
    ap.add_argument("files", nargs="*", help="要转换的文件")
    ap.add_argument("--mcp", action="store_true", help="以 MCP stdio 服务运行")
    ap.add_argument("--formats", action="store_true", help="列出支持格式")
    args = ap.parse_args()
    if args.mcp:
        mcp_serve(); return 0
    if args.formats:
        print(supported_formats()); return 0
    if not args.files:
        ap.print_help(); return 1
    for i, p in enumerate(args.files):
        if i: print("\n---\n")
        print(convert_file(p))
    return 0

if __name__ == "__main__":
    sys.exit(main())
