import fitz  # PyMuPDF
import os
import re
import json
import requests
from pathlib import Path
from collections import defaultdict
import uuid

try:
    from unidecode import unidecode
except ImportError:
    print("Cài đặt: pip install unidecode")
    exit()

try:
    from docx2pdf import convert as docx2pdf_convert
    HAS_DOCX2PDF = True
except ImportError:
    HAS_DOCX2PDF = False
    print("[!] Không có docx2pdf — bỏ qua bước chuyển đổi DOCX.")

# ─────────────────────────────── CẤU HÌNH ────────────────────────────────────
INPUT_DIR  = Path(r"D:\NCKH\TaskW8\DATA")
OUTPUT_DIR = Path(r"D:\NCKH\TaskW8\Form2.1")
FORM_DIR      = OUTPUT_DIR / "BieuMau"
APPENDIX_DIR  = OUTPUT_DIR / "PhuLuc"

ENABLE_OCR_FALLBACK = False

# CẤU HÌNH AI (OLLAMA)
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "gemma2:9b"  
# ─────────────────────────────────────────────────────────────────────────────

def clean_filename(text: str, max_len: int = 80) -> str:
    if not text:
        return "tai_lieu_khong_ten"
    text = unidecode(text).lower()
    text = re.sub(r'[^a-z0-9]+', '_', text)
    text = text.strip('_')
    return text[:max_len] if text else "tai_lieu_khong_ten"

def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    for i in range(1, 1000):
        candidate = parent / f"{stem}_{i:03d}{suffix}"
        if not candidate.exists():
            return candidate
    return path

def extract_text_from_page(page: fitz.Page) -> str:
    blocks = page.get_text("blocks", sort=True)
    text = "\n".join(b[4] for b in blocks if b[4].strip())
    if ENABLE_OCR_FALLBACK and len(text.strip()) < 30:
        text = _ocr_page(page)
    return text

def _ocr_page(page: fitz.Page) -> str:
    try:
        import pytesseract
        from PIL import Image
        import io
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(img, lang="vie")
    except Exception:
        return ""

_JUNK_PATTERNS = [
    re.compile(r"CÔNG\s*BÁO", re.I | re.U),
    re.compile(r"^Số\s+\d+.*ngày", re.I | re.U),
    re.compile(r"^\d{1,4}$"),
    re.compile(r"^www\.", re.I),
    re.compile(r"^https?://", re.I),
    re.compile(r"^\s*[-─═]+\s*$"),
]

def filter_junk_lines(raw_text: str) -> list[str]:
    lines = []
    for line in raw_text.split("\n"):
        s = line.strip()
        if not s:
            continue
        if any(p.search(s) for p in _JUNK_PATTERNS):
            continue
        lines.append(s)
    return lines

def _fix_wps_spacing(text: str) -> str:
    text = re.sub(r'(?i)(số|so)(\d)', r'\1 \2', text)
    text = re.sub(r'(?i)(phụ)(lục)', r'\1 \2', text)
    text = re.sub(r'(?i)(mẫu)(số|so)', r'\1 \2', text)
    text = re.sub(r'(V/v)([^\s])', r'\1 \2', text)
    text = re.sub(r'(?i)(đủ)(điều)', r'\1 \2', text)
    text = re.sub(r'(?i)(đề)(nghị)', r'\1 \2', text)
    return text

def _normalize_code(raw_code: str) -> str:
    code = _fix_wps_spacing(raw_code.strip())
    code = re.sub(r'\s+', ' ', code).upper().strip()
    return code

_RE_MAU_SO = re.compile(
    r"""
    ^
    (?:
        (?:mẫu|mau)\s*(?:số|so)?\s*[:\-]?\s* |
        biểu\s*mẫu\s*(?:số|so)?\s*[:\-]?\s* |
        form\s*(?:số|so|no\.?)?\s*[:\-]?\s* |
        MS\s*[:\-]?\s*
    )
    (
        [A-Za-z0-9]{1,10}
        (?:[\/\.\-][A-Za-z0-9]{1,15})*
    )
    """,
    re.IGNORECASE | re.VERBOSE | re.UNICODE,
)

_RE_PHU_LUC = re.compile(
    r"""
    ^
    (?:
        (?:phụ|phu)\s*(?:lục|luc)
        (?:
            \s*$
          | \s+kèm\s+theo
          | \s+(?:số\s+)?([IVXLCDM]+|\d{1,3}[A-Za-z]?|[A-Z]{1,3})
        )
      |
        danh\s*mục\s+(?:biểu\s*mẫu|phụ\s*lục|các\s*biểu\s*mẫu|các\s*phụ\s*lục)
      |
        bảng\s+(?:tổng\s*hợp|danh\s*sách|kê\s*khai)
    )
    """,
    re.IGNORECASE | re.VERBOSE | re.UNICODE,
)

_PROSE_INDICATORS = frozenset([
    "ban hành", "kèm theo", "quy định", "tại khoản", "theo mẫu",
    "thuộc diện", "áp dụng", "hướng dẫn tại", "gửi kèm",
    "như sau", "quy định tại",
])

_PROSE_END_CHARS = (";", ",", ":")

_HIDDEN_FORM_KEYWORDS = [
    "GIẤY PHÉP", "GIẤY CHỨNG NHẬN", "GIẤY ĐỀ NGHỊ",
    "GIẤY XÁC NHẬN", "GIẤY UỶ QUYỀN", "GIẤY ỦY QUYỀN",
    "ĐƠN ĐỀ NGHỊ", "ĐƠN KHIẾU NẠI", "ĐƠN XIN", "ĐƠN YÊU CẦU",
    "TỜ KHAI", "BÁO CÁO", "BIÊN BẢN", "PHƯƠNG ÁN",
    "HỢP ĐỒNG", "SƠ YẾU LÝ LỊCH", "DANH SÁCH",
    "BẢN CAM KẾT", "BẢN KHAI", "BẢN ĐĂNG KÝ",
    "CHỨNG NHẬN", "XÁC NHẬN", "PHIẾU", "BẢNG KÊ", "BẢNG TỔNG HỢP",
]

def _count_mau_so_in_page(lines: list[str]) -> int:
    count = 0
    for line in lines:
        m = re.match(
            r"^(?:mẫu|mau)\s*(?:số|so)?\s*[:\-]?\s*\d+[A-Za-z]?(?:[\/\.\-]\S+)?\s+\S",
            line.strip(), re.IGNORECASE | re.UNICODE
        )
        if m:
            count += 1
    return count

def _is_prose_line(line: str) -> bool:
    clean_line = line.strip()
    if not clean_line:
        return False
    ll = clean_line.lower()
    if any(kw in ll for kw in _PROSE_INDICATORS):
        return True
    if clean_line.endswith(_PROSE_END_CHARS):
        return True
    if len(clean_line) > 120:
        return True
    return False

class PageSignals:
    __slots__ = (
        "lines", "top_text", "full_text",
        "has_quoc_hieu", "has_fill_blanks", "has_date_field",
        "has_signature_block", "has_table",
    )

    def __init__(self, lines: list[str], full_text: str):
        self.lines     = lines
        self.full_text = full_text
        self.top_text  = "\n".join(lines[:20])

        up = self.top_text.upper()
        self.has_quoc_hieu   = "CỘNG HÒA" in up or "CỘNG HOÀ" in up
        self.has_fill_blanks = bool(re.search(r"\.{15,}|_{15,}", full_text))
        self.has_date_field  = bool(re.search(
            r"ngày\s*\.+\s*tháng\s*\.+\s*năm|ngày\s+\.\.\.|"
            r"ngày.*tháng.*năm\s+\d{4}",
            full_text, re.IGNORECASE))
        self.has_signature_block = bool(re.search(
            r"(ký\s*,?\s*ghi\s*rõ\s*họ\s*tên|chữ\s*ký|thủ\s*trưởng|"
            r"quyền\s*hạn.*chức\s*vụ)",
            full_text, re.IGNORECASE))
        self.has_table = bool(re.search(r"\||\t.*\t", full_text))

    @property
    def is_form_like(self) -> bool:
        signals = [
            self.has_quoc_hieu,
            self.has_fill_blanks,
            self.has_date_field,
            self.has_signature_block,
        ]
        return sum(signals) >= 2

def detect_boundary(sig: PageSignals, current_title: str = "") -> tuple[str, str]:
    scan_lines = sig.lines[:25]
    mau_so_listing_count = _count_mau_so_in_page(sig.lines)
    is_listing_page = mau_so_listing_count >= 3

    for i, line in enumerate(scan_lines):
        ls = line.strip()
        if not ls or len(ls) < 3:
            continue

        m_pl = _RE_PHU_LUC.match(ls)
        if m_pl and len(ls) < 60 and not _is_prose_line(ls):
            return ("phu_luc", ls)

        if is_listing_page:
            continue

        ls_fixed = _fix_wps_spacing(ls)
        m_ms = _RE_MAU_SO.match(ls_fixed)
        if m_ms and len(ls_fixed) < 60 and not _is_prose_line(ls_fixed):
            ma_so = m_ms.group(1) or ""
            if re.search(r"\d", ma_so) or (ma_so.isupper() and len(ma_so) >= 1):
                is_top_line = i <= 3
                is_image_form = len(sig.lines) < 10
                has_strong_signals = (sig.has_quoc_hieu or sig.has_fill_blanks or
                                      sig.has_date_field or sig.has_signature_block)
                if is_top_line or is_image_form or has_strong_signals:
                    return ("mau_so", m_ms.group(0).strip())

    if not is_listing_page and sig.is_form_like:
        if not sig.has_fill_blanks:
            return ("", "")

        for line in scan_lines[:20]:
            lu = line.strip().upper()
            for kw in _HIDDEN_FORM_KEYWORDS:
                if lu.startswith(kw):
                    if current_title:
                        words_cur = set(re.findall(r'[a-z0-9]+', unidecode(current_title).lower()))
                        page_text = " ".join(scan_lines[:15])
                        words_page = set(re.findall(r'[a-z0-9]+', unidecode(page_text).lower()))

                        stop_words = {"cong", "hoa", "xa", "hoi", "chu", "nghia", "viet", "nam",
                                      "doc", "lap", "tu", "do", "hanh", "phuc", "mau", "so", "phu", "luc"}
                        words_cur  = words_cur  - stop_words
                        words_page = words_page - stop_words

                        if words_cur:
                            overlap = words_cur.intersection(words_page)
                            match_ratio = len(overlap) / len(words_cur)
                            if match_ratio >= 0.4:
                                return ("", "")

                    return ("hidden", f"BM_{kw.capitalize()}")

    return ("", "")

_FORM_TITLE_KEYWORDS = re.compile(
    r"^(BẰNG|GIẤY|ĐƠN|TỜ\s*KHAI|BÁO\s*CÁO|BIÊN\s*BẢN|PHƯƠNG\s*ÁN|KẾ\s*HOẠCH|"
    r"THÔNG\s*BÁO|HỢP\s*ĐỒNG|SƠ\s*YẾU|DANH\s*SÁCH|BẢN\s*CAM\s*KẾT|BẢN\s*KHAI|"
    r"BẢN\s*ĐĂNG\s*KÝ|CHỨNG\s*NHẬN|XÁC\s*NHẬN|PHIẾU|BẢNG|SỔ|THẺ|"
    r"QUYẾT\s*ĐỊNH|LÝ\s*LỊCH|VĂN\s*BẢN|HƯỚNG\s*DẪN|QUY\s*TRÌNH)\b",
    re.I
)

_TITLE_STOP = re.compile(
    r"^(kính\s*gửi|căn\s*cứ|\d+\.|i\.|điều\s*\d+)", re.I
)

_EN_KEYWORDS = re.compile(
    r'(?i)\b(appendix|form\b|decision|circular|decree|socialist|republic|'
    r'independence|freedom|report\b|document|title\b|name\b|summary|plan\b|list\b|'
    r'template|certificate|application|announcement|minutes|proposal)\b'
)

def _preprocess_snippet(lines: list[str], n: int = 45) -> str:
    cleaned = []
    for line in lines[:n]:
        line = _fix_wps_spacing(line.strip())
        line = re.sub(r'\s+', ' ', line)
        if line:
            cleaned.append(line)
    return "\n".join(cleaned)

def _is_valid_code(code: str, btype: str) -> bool:
    if not code or len(code) < 2:
        return False
    c = code.strip()
    if btype == "phu_luc":
        return bool(re.search(r'(?i)(phụ\s*lục|danh\s*mục|phu\s*luc)', c))
    if re.search(r'(?i)(mẫu|biểu\s*mẫu|mau\b|^MS\b)', c):
        return True
    if re.fullmatch(r'[\dA-Za-z]+(?:[./\-][\dA-Za-zÀ-ỹĐđ]+)*', c) and re.search(r'\d', c):
        return True
    return False

def _is_valid_title(title: str, btype: str) -> bool:
    if not title:
        return False
    t = title.strip()
    min_len = 10 if btype == "phu_luc" else 15
    if len(t) < min_len:
        return False
    _GENERIC_SINGLES = {
        "quyết định", "tờ khai", "báo cáo", "biên bản",
        "đơn đề nghị", "tờ trình", "thông báo", "hợp đồng",
        "giấy phép", "giấy chứng nhận",
    }
    if t.lower() in _GENERIC_SINGLES:
        return False
    return True

def _generate_missing_fields(form_number: str, form_title: str) -> tuple[str, list]:
    prompt = (
        f"Tên biểu mẫu: {form_title}\n"
        f"Mã số: {form_number}\n"
        "Trả về JSON (KHÔNG giải thích thêm):\n"
        '{"usage":"<mục đích 1 câu>","keywords":["kw1","kw2","kw3","kw4","kw5"]}'
    )

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.1,
            "num_ctx": 256,        
            "num_predict": 150,    
            "repeat_penalty": 1.1,
        }
    }

    MAX_RETRIES = 2
    TIMEOUT_SEC = 90  

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            res = requests.post(OLLAMA_URL, json=payload, timeout=TIMEOUT_SEC)
            if res.status_code == 200:
                txt = res.json().get('response', '{}').strip()
                m = re.search(r'\{[\s\S]*?\}', txt)
                if m:
                    txt = m.group(0)

                parsed = json.loads(txt)
                usage = parsed.get("usage", "").strip()
                kw_list = parsed.get("keywords", [])
                
                # Trả về thẳng kiểu list thay vì ép chuỗi
                if not isinstance(kw_list, list):
                    kw_list = [kw_list]
                return usage, kw_list
            else:
                print(f"      [!] Ollama HTTP {res.status_code} (lần {attempt}/{MAX_RETRIES})")
        except requests.exceptions.Timeout:
            print(f"      [!] Timeout vá dữ liệu lần {attempt}/{MAX_RETRIES}...")
        except json.JSONDecodeError:
            print(f"      [!] JSON lỗi khi vá dữ liệu (lần {attempt}) — bỏ qua.")
            break  
        except Exception as e:
            print(f"      [!] Lỗi vá dữ liệu (lần {attempt}): {e}")
            break

    return "", []

def extract_title_with_ollama(lines: list[str], btype: str) -> tuple[str, str, str, str, list]:
    text_snippet = _preprocess_snippet(lines, n=45)

    if btype == "phu_luc":
        prompt = f"""Bạn là chuyên gia phân tích tài liệu hành chính Việt Nam. Đọc phần đầu Phụ lục/Danh mục và trả về JSON.
YÊU CẦU:
- "form_number": Mã số ĐẦY ĐỦ bao gồm tiền tố (VD: "Phụ lục IA").
- "summary": Tóm tắt NGẮN GỌN nội dung cốt lõi dùng làm tên thư mục.
- "usage": Tóm tắt mục đích sử dụng (1-2 câu).
- "keywords": Sinh ra mảng 5-10 từ khóa, từ đồng nghĩa dân dã.

PHẢI trả về JSON định dạng: {{"form_number": "...", "summary": "...", "usage": "...", "keywords": ["...", "..."]}}
Văn bản cần phân tích:
{text_snippet}"""
    else:
        prompt = f"""Bạn là chuyên gia trích xuất dữ liệu biểu mẫu hành chính Việt Nam. Đọc phần đầu biểu mẫu và trả về JSON.
YÊU CẦU:
- "form_number": Mã số ĐẦY ĐỦ bao gồm tiền tố "Mẫu số" (VD: "Mẫu số 01.TACN").
- "form_title": Tên CHÍNH XÁC của biểu mẫu.
- "usage": Tóm tắt mục đích sử dụng của biểu mẫu (1-2 câu).
- "keywords": Sinh ra mảng 5-10 từ khóa, từ đồng nghĩa, cách gọi dân dã.

PHẢI trả về JSON định dạng: {{"form_number": "...", "form_title": "...", "usage": "...", "keywords": ["...", "..."]}}
Văn bản cần phân tích:
{text_snippet}"""

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_ctx": 768,        
            "num_predict": 200,    
            "repeat_penalty": 1.1,
        }
    }

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=180)

        if response.status_code == 200:
            result_text = response.json().get('response', '{}')
            m = re.search(r'\{[\s\S]*\}', result_text)
            if m:
                result_text = m.group(0)

            parsed_json = json.loads(result_text)

            code  = str(parsed_json.get("form_number", "")).strip(' :,-.\n')
            title = str(
                parsed_json.get("summary", "") if btype == "phu_luc"
                else parsed_json.get("form_title", "")
            ).strip(' :,-.\n')
            usage = str(parsed_json.get("usage", "")).strip()
            
            # Giữ nguyên kiểu danh sách list
            kw_list = parsed_json.get("keywords", [])
            if not isinstance(kw_list, list):
                kw_list = [kw_list]

            combined = code + " " + title + " " + usage
            if (re.search(r'[\u4e00-\u9FFF\u3040-\u30FF\u0400-\u04FF\u0E00-\u0E7F]', combined)
                    or _EN_KEYWORDS.search(combined)):
                print(f"    [!] AI trả lời sai ngôn ngữ → fallback regex.")
                mech_code, mech_title, mech_full = extract_title(lines)
                return mech_code, mech_title, mech_full, "", []

            if re.search(r'(?i)(tên\s*(cơ\s*quan|tổ\s*chức)|cộng\s*h[òo]a|độc\s*lập|hạnh\s*phúc)', title):
                print(f"    [!] AI lấy nhầm header → xóa title, giữ code.")
                title = ""

            code_ok  = _is_valid_code(code, btype)
            title_ok = _is_valid_title(title, btype)

            if not code_ok and code and re.search(r'\d', code):
                if btype == "phu_luc": code = f"Phụ lục {code}"
                else: code = f"Mẫu số {code}"
                code_ok = True

            if not code_ok or not title_ok:
                mech_code, mech_title, mech_full = extract_title(lines)
                if not code_ok and mech_code: code = mech_code; code_ok = True
                if not title_ok and mech_title: title = mech_title; title_ok = True

            code  = _fix_wps_spacing(re.sub(r'\s+', ' ', code).strip())
            title = _fix_wps_spacing(re.sub(r'\s+', ' ', title).strip())
            full_title = f"{code} - {title}" if (code and title) else (title if title else code)

            return code, title, full_title, usage, kw_list

    except requests.exceptions.RequestException:
        print(f"    [!] Ollama timeout (Hệ thống quá tải) → fallback regex.")
    except json.JSONDecodeError:
        print(f"    [!] AI trả về JSON lỗi → fallback regex.")
    except Exception as e:
        print(f"    [!] Lỗi AI: {e} → fallback regex.")

    mech_code, mech_title, mech_full = extract_title(lines)
    return mech_code, mech_title, mech_full, "", []


# ==============================================================================
# CÁC HÀM CƠ HỌC (Giữ nguyên)
# ==============================================================================
def extract_title(lines: list[str]) -> tuple[str, str, str]:
    lines = [_fix_wps_spacing(l) for l in lines]
    for idx, line in enumerate(lines[:10]):
        m_pl = re.match(
            r"^((?:phụ|phu)\s*(?:lục|luc)\s*(?:(?:số|so)\s*)?([IVXLCDM\d]+[A-Za-z]?))",
            line.strip(), re.I
        )
        if m_pl:
            code = m_pl.group(1).strip()
            remainder = line[len(code):].strip()
            if ':' in remainder:
                remainder = remainder.split(':', 1)[1].strip()
            remainder = re.sub(r'^(kèm\s*theo|ban\s*hành|quy\s*định)\s*', '', remainder, flags=re.I)
            remainder = re.sub(r'(của\s*chính\s*phủ|của\s*bộ).*$', '', remainder, flags=re.I)
            remainder = re.sub(r'ngày\s*\d*\s*tháng\s*\d*\s*năm\s*\d*', '', remainder, flags=re.I).strip()

            if not remainder:
                for look in lines[idx + 1: idx + 5]:
                    look = look.strip()
                    if not look: continue
                    if re.search(r'(cộng\s*hòa|cộng\s*hoà|độc\s*lập|tự\s*do|hạnh\s*phúc|kính\s*gửi|kèm\s*theo|ban\s*hành)', look, re.I): continue
                    if re.match(r'^(mẫu\s+số|phụ\s+lục|\d{1,3}$)', look, re.I): continue
                    remainder = look
                    break

            title_clean = remainder if remainder else ""
            title_clean = _normalize_title(title_clean)
            return code, title_clean, f"{code} {title_clean}".strip()

    for idx, line in enumerate(lines[:15]):
        if re.match(r'^V/v\b', line.strip(), re.I):
            parts = [line.strip()]
            for look in lines[idx + 1: idx + 4]:
                look = look.strip()
                if not look: break
                if re.match(r'^(mẫu\s+số|phụ\s+lục|cộng\s*hòa|kèm\s*theo|\d{1,3}$|kính\s*gửi)', look, re.I): break
                parts.append(look)
            raw_title = " ".join(parts)
            title_clean = _normalize_title(raw_title)
            if title_clean: return "", title_clean, title_clean

    valid_lines = []
    for line in lines[:30]:
        s = re.sub(r"[_\.]{3,}", " ", line).strip()
        if len(s) < 5 or re.match(r"^[\W_]+$", s): continue
        if re.search(r"(cộng\s*hòa|cộng\s*hoà|độc\s*lập|tự\s*do|hạnh\s*phúc|kính\s*gửi)", s, re.I): continue
        if re.search(r"(tên\s*(cơ|ngân\s*hàng|tổ\s*chức|doanh\s*nghiệp|đơn\s*vị)|cơ\s*quan\s*cấp|chủ\s*quản)", s, re.I): continue
        if re.search(r"(ngày.*tháng.*năm|số\s*[:/\.])", s, re.I): continue
        if re.search(r"\(?(kèm\s*theo|ban\s*hành|quy\s*định|tại\s*phụ\s*lục|của\s*chính\s*phủ|của\s*bộ)", s, re.I): continue
        if _TITLE_STOP.match(s): break
        valid_lines.append(s)

    candidate_lines = []
    for s in valid_lines:
        s_clean = re.sub(r"^[\)\(\-\+]+|[\)\(\-\+]+$", "", s).strip()
        if not s_clean: continue
        if re.match(r'^(cơ\s*quan\b|tên\s*cq\b|tên\s*(?:cơ\s*sở|tổ\s*chức)\b)', s_clean, re.I): continue

        if not candidate_lines:
            if _FORM_TITLE_KEYWORDS.match(s_clean): candidate_lines.append(s_clean)
            elif s_clean.isupper() and len(s_clean) > 8: candidate_lines.append(s_clean)
        else:
            if re.match(r'^(điều\s*kiện\s*sử\s*dụng|địa\s*chỉ\s*:|cơ\s*sở\s*:|mã\s*số\s*:|số\s*điện\s*thoại|họ\s*và\s*tên)', s_clean, re.I): break
            candidate_lines.append(s_clean)
            if len(candidate_lines) >= 2: break

    if not candidate_lines and valid_lines:
        candidate_lines = [re.sub(r"^[\)\(]+|[\)\(]+$", "", valid_lines[0]).strip()]

    if not candidate_lines: return "", "", "Bieu_mau_khong_ten"

    full = " ".join(candidate_lines)
    full = re.sub(r'\s+', ' ', full).strip()

    code = ""
    m_code = re.match(r"^(mẫu\s+số\s+[\dA-Z/.-]+|MS\s*[\dA-Z/.-]+|biểu\s+mẫu\s+số\s+[\dA-Z/.-]+)", full, re.I)
    if m_code:
        code = m_code.group(1)
        remainder = full[len(code):].strip()
        if remainder.startswith(':'): remainder = remainder[1:].strip()
        title_clean = remainder
    else:
        code = ""
        title_clean = full

    title_clean = _normalize_title(title_clean)
    if len(title_clean) > 200: title_clean = title_clean[:200] + "…"
    
    if code and title_clean: full_title = f"{code} {title_clean}".strip()
    elif title_clean: full_title = title_clean
    else: full_title = code

    return code, title_clean, full_title

def _normalize_title(raw: str) -> str:
    if not raw: return ""
    title = _fix_wps_spacing(raw)
    title = re.sub(r'\s+', ' ', title).strip()
    title = re.sub(r'(?i)(tên\s*cơ\s*quan\s*có\s*thẩm\s*quyền)', ' ', title)
    title = re.sub(r'(?i)(tên\s*tổ\s*chức[,\s]*cá\s*nhân\s*đề\s*nghị)', ' ', title)
    title = re.sub(r'(?i)(cộng\s*h[òo]a\s*xã\s*hội\s*chủ\s*nghĩa\s*việt\s*nam)', ' ', title)
    title = re.sub(r'(?i)(độc\s*lập\s*[\-\–]?\s*tự\s*do\s*[\-\–]?\s*hạnh\s*phúc)', ' ', title)
    title = re.sub(r'(?i)(kính\s*gửi\s*:?.*)$', ' ', title)
    title = re.sub(r'(?i)([,\.\s]*ngày\s*[\d\.…\_]*\s*tháng\s*[\d\.…\_]*\s*năm\s*[\d\.…\_]*)', ' ', title)
    title = re.sub(r'[\.…\_]{4,}', ' ', title)
    title = re.sub(r'^\d{1,3}\s+', '', title)
    title = re.sub(r'\s+\d{1,3}$', '', title)
    title = re.sub(r'^[\s,;:\-\.…]+', '', title)
    title = re.sub(r'[\s,;:\-\.…]+$', '', title)
    title = re.sub(r'\s*\(?(?:kèm\s*theo|ban\s*hành|quy\s*định|tại\s*(?:khoản|điều|phụ\s*lục)|của\s*chính\s*phủ|của\s*bộ|ngày\s*\d+\s*tháng)[^\)]*\)?$', '', title, flags=re.IGNORECASE)
    title = re.sub(r'\s*[\(\[]\s*[\*\d]+\s*[\)\]]\s*$', '', title)
    title = re.sub(r'^[A-Z0-9/\-\.]{1,20}$', '', title.strip())
    title = re.sub(r'\s+(?:Điều kiện sử dụng|Địa chỉ\s*:|Cơ sở\s*:|Mã số\s*:|Số điện thoại|Họ và tên|Ban hành kèm theo|Kèm theo).+$', '', title, flags=re.IGNORECASE)
    title = re.sub(r'\s+', ' ', title).strip()
    title = re.sub(r'(?i)(phụ\s*lục\s*)+', 'Phụ lục ', title)

    for _ in range(2):
        title = re.sub(r'\b(\w{3,}(?:\s+\w+){0,5})\s+\1\b', r'\1', title, flags=re.IGNORECASE)
    
    m_dup = re.match(r'^(.{4,100}?)\s+\1(.*)$', title)
    if m_dup: title = m_dup.group(1) + (m_dup.group(2) or "")
        
    parts = title.split()
    half = len(parts) // 2
    if half >= 2:
        for i in range(half, 1, -1):
            if parts[-i:] == parts[-2*i:-i]:
                parts = parts[:-i]
                title = " ".join(parts)
                break

    title = re.sub(r'\s+', ' ', title).strip()
    if re.fullmatch(r'(?i)(sửa\s*đổi|bổ\s*sung|mới)', title): return ""
    if title: title = title[0].upper() + title[1:]
    return title.strip()

def _build_toc_via_pdfplumber(pdf_path: str, page_numbers: list[int]) -> dict[str, str]:
    try:
        import pdfplumber
    except ImportError:
        return {}
    mapping: dict[str, str] = {}
    try:
        pdf = pdfplumber.open(pdf_path)
    except Exception:
        return {}

    n_pages = len(pdf.pages)
    for pg_idx in page_numbers:
        if pg_idx >= n_pages: continue
        page = pdf.pages[pg_idx]
        words = page.extract_words(x_tolerance=2, y_tolerance=2)
        if not words: continue

        lines_by_y = {}
        for w in words:
            y = round(w['top'] / 4) * 4
            lines_by_y.setdefault(y, []).append(w)

        gaps = []
        for y, line_words in lines_by_y.items():
            line_words.sort(key=lambda w: w['x0'])
            text = " ".join(w['text'].lower() for w in line_words)
            if "mẫu" in text and "số" in text:
                for i in range(len(line_words) - 1):
                    gap = line_words[i+1]['x0'] - line_words[i]['x1']
                    if gap > 15: gaps.append(line_words[i]['x1'] + gap / 2)

        if not gaps: continue
        split_x = sum(gaps) / len(gaps)

        left_by_y: dict[int, list[str]] = {}
        right_by_y: dict[int, list[str]] = {}
        for w in words:
            y = round(w['top'])
            bucket = right_by_y if w['x0'] >= split_x else left_by_y
            bucket.setdefault(y, []).append(w['text'])

        left_mau_count = sum(1 for line in left_by_y.values() if "mẫu số" in " ".join(line).lower() or "mẫu" in " ".join(line).lower())
        right_mau_count = sum(1 for line in right_by_y.values() if "mẫu số" in " ".join(line).lower() or "mẫu" in " ".join(line).lower())

        if left_mau_count >= right_mau_count and left_mau_count > 0: code_raw_by_y, title_raw_by_y = left_by_y, right_by_y
        else: code_raw_by_y, title_raw_by_y = right_by_y, left_by_y

        code_at_y: dict[int, str] = {}
        for y, texts in code_raw_by_y.items():
            t = _fix_wps_spacing(' '.join(texts))
            m = re.search(r'mẫu\s+số\s+(\d{1,3}(?:[./][A-Za-zÀ-ỹĐđ0-9]{1,15})*)', t, re.I)
            if m: code_at_y[y] = _normalize_code(f"MẪU SỐ {m.group(1)}")
        if not code_at_y: continue
        sorted_cy = sorted(code_at_y.keys())

        _junk = re.compile(r'CÔNG\s*BÁO|^\d+$|^Tên biểu mẫu$|^Ghi chú$|^Phụ lục|CÁC BIỂU MẪU|Kèm theo Nghị định|ngày \d+|^Sửa đổi$|^Bổ sung$', re.I)
        title_lines: dict[int, str] = {}
        for y, texts in title_raw_by_y.items():
            t = re.sub(r'\s+', ' ', _fix_wps_spacing(' '.join(texts))).strip()
            if t and len(t) > 3 and not _junk.search(t): title_lines[y] = t
        sorted_ty = sorted(title_lines.keys())

        spacings = [sorted_ty[i+1] - sorted_ty[i] for i in range(len(sorted_ty)-1) if sorted_ty[i+1] - sorted_ty[i] < 35]
        line_h = sorted(spacings)[len(spacings)//2] if spacings else 16
        HALF = line_h * 1.2

        code_parts: dict[int, list[tuple[int, str]]] = {cy: [] for cy in sorted_cy}
        for yt, lt in sorted(title_lines.items()):
            cands = [(abs(yt - cy), cy) for cy in sorted_cy if abs(yt - cy) <= HALF]
            if cands: best = min(cands)[1]
            else:
                best = None
                for cy in sorted_cy:
                    if cy <= yt: best = cy
                    else: break
            if best is not None: code_parts[best].append((yt, lt))

        for cy in sorted_cy:
            parts = sorted(code_parts[cy])
            if parts:
                title = _normalize_title(' '.join(t for _, t in parts))
                if title and len(title) > 5:
                    k = code_at_y[cy]
                    if k not in mapping: mapping[k] = title
    pdf.close()
    return mapping

def build_toc_mapping(doc: fitz.Document) -> dict[str, str]:
    mapping: dict[str, str] = {}
    pages_to_scan = list(range(min(30, len(doc))))
    if len(doc) > 30:
        tail_start = max(30, len(doc) - 30)
        pages_to_scan.extend(range(tail_start, len(doc)))
    pages_to_scan = sorted(set(pages_to_scan))

    pdf_path = doc.name
    if pdf_path:
        toc_candidates = []
        for pg_num in pages_to_scan:
            page = doc[pg_num]
            txt = page.get_text("text")
            n_mau = len(re.findall(r'mẫu\s*số', txt, re.I))
            n_pl  = len(re.findall(r'phụ\s*lục', txt, re.I))
            if n_mau >= 3 or (n_mau >= 2 and n_pl >= 1): toc_candidates.append(pg_num)
        if toc_candidates: mapping.update(_build_toc_via_pdfplumber(pdf_path, toc_candidates))

    for page_num in pages_to_scan:
        page = doc[page_num]
        blocks = page.get_text("blocks", sort=True)
        if not blocks: continue

        mau_blocks = [b for b in blocks if re.search(r'mẫu\s*số', b[4], re.I)]
        if mau_blocks:
            blocks_by_y = {}
            for b in blocks:
                y = round(b[1] / 10) * 10
                blocks_by_y.setdefault(y, []).append(b)

            gaps = []
            for y, line_blocks in blocks_by_y.items():
                line_blocks.sort(key=lambda b: b[0])
                text = " ".join(b[4].lower() for b in line_blocks)
                if "mẫu" in text and "số" in text:
                    for i in range(len(line_blocks) - 1):
                        gap = line_blocks[i+1][0] - line_blocks[i][2]
                        if gap > 20: gaps.append(line_blocks[i][2] + gap / 2)

            if gaps:
                split_x = sum(gaps) / len(gaps)
                left_blocks  = [b for b in blocks if b[2] <= split_x + 20]
                right_blocks = [b for b in blocks if b[0] >= split_x - 20]

                left_mau = sum(1 for b in left_blocks if re.search(r'mẫu\s*số', b[4], re.I))
                right_mau = sum(1 for b in right_blocks if re.search(r'mẫu\s*số', b[4], re.I))

                if left_mau >= right_mau and left_mau > 0: code_blocks, title_blocks = left_blocks, right_blocks
                else: code_blocks, title_blocks = right_blocks, left_blocks

                for b in code_blocks:
                    t = _fix_wps_spacing(b[4]).strip()
                    m = re.search(r'mẫu\s+số\s+([\w./\-]+)', t, re.I)
                    if m:
                        code_k = _normalize_code(f"MẪU SỐ {m.group(1)}")
                        if code_k in mapping: continue
                        by0 = (b[1] + b[3]) / 2
                        best_title = ""
                        best_dist = 9999
                        for tb in title_blocks:
                            ty0 = (tb[1] + tb[3]) / 2
                            dist = abs(ty0 - by0)
                            lt = tb[4].strip()
                            _jk = re.compile(r'CÔNG\s*BÁO|^\d+$|Tên biểu mẫu|Ghi chú|Phụ lục|CÁC BIỂU', re.I)
                            if dist < best_dist and not _jk.search(lt) and len(lt) > 5:
                                best_dist = dist
                                best_title = lt
                        if best_title and best_dist < 40:
                            title = _normalize_title(best_title)
                            if title: mapping[code_k] = title

        text = page.get_text("text")
        lines = [_fix_wps_spacing(l.strip()) for l in text.split('\n') if l.strip()]

        i = 0
        while i < len(lines):
            line = lines[i]
            m_code_first = re.match(r"^(mẫu\s+số\s+[\dA-Za-zÀ-ỹĐđ/.\-]+|phụ\s+lục\s+[\dA-Za-zÀ-ỹĐđ/.\-]*)(.*)$", line, re.I)
            m_title_first = re.match(r"^(.{5,80}?)\s+(mẫu\s+số\s+[\dA-Za-zÀ-ỹĐđ/.\-]+|phụ\s+lục\s+[\dA-Za-zÀ-ỹĐđ/.\-]+)\s*(?:Sửa\s*đổi|Bổ\s*sung|Mới|New)?\s*$", line, re.I)
            m_code_only = re.match(r'^(mẫu\s*số\s*[\dA-Za-zÀ-ỹĐđ./\-]+)$', line, re.I)

            if m_code_first:
                code_norm = _normalize_code(m_code_first.group(1))
                remainder = m_code_first.group(2).strip()
                remainder = re.sub(r"^[:\-|\t]\s*", "", remainder)
                title_parts = [remainder] if remainder else []
                for j in range(i + 1, min(i + 6, len(lines))):
                    nxt = lines[j]
                    if re.match(r"^(mẫu\s+số|phụ\s+lục|cộng\s*hòa|độc\s*lập|ban\s*hành|kèm\s*theo)", nxt, re.I): break
                    if re.fullmatch(r'\d{1,3}', nxt): continue
                    if re.fullmatch(r'(?i)(sửa\s*đổi|bổ\s*sung|mới)', nxt.strip()): continue
                    if len(nxt) > 3: title_parts.append(nxt)
                raw_title = " ".join(title_parts)
                title = _normalize_title(raw_title)
                if title and code_norm not in mapping: mapping[code_norm] = title

            elif m_title_first:
                raw_title_parts = [m_title_first.group(1).strip()]
                code_norm = _normalize_code(m_title_first.group(2))
                if i + 1 < len(lines):
                    nxt = lines[i + 1].strip()
                    if (nxt and len(nxt) > 3 and len(nxt) < 80 and not re.match(r'^(mẫu\s+số|phụ\s+lục|cộng\s*h[oò]a|độc\s*lập|\d{1,3}$|sửa\s*đổi|bổ\s*sung)', nxt, re.I)):
                        raw_title_parts.append(nxt)
                raw_title = " ".join(raw_title_parts)
                title = _normalize_title(raw_title)
                if title and code_norm not in mapping: mapping[code_norm] = title

            elif m_code_only:
                code_norm = _normalize_code(m_code_only.group(1))
                if code_norm not in mapping:
                    prev_lines = [lines[k].strip() for k in range(max(0, i-3), i) if len(lines[k].strip()) > 5]
                    if prev_lines:
                        title = _normalize_title(" ".join(prev_lines[-2:]))
                        if title: mapping[code_norm] = title
            i += 1
    return mapping

# ==============================================================================
# HÀM CHÍNH (Đã được nâng cấp để tạo format JSON mới)
# ==============================================================================

def generate_unique_id(filename: str, form_number: str, global_index: int) -> str:
    """Tự động gen ID kết hợp tiền tố từ file và hậu tố từ mã số. Ví dụ: ND108-PL2-M22"""
    stem = unidecode(Path(filename).stem).upper()
    prefix = re.sub(r'[^A-Z0-9]', '', stem)[:6]  # Lấy 6 ký tự chữ/số đầu làm prefix
    
    fn_upper = unidecode(form_number).upper()
    if "PHU LUC" in fn_upper:
        suffix = "PL" + re.sub(r'[^A-Z0-9]', '', fn_upper.replace("PHU LUC", ""))
    elif "MAU" in fn_upper:
        suffix = "M" + re.sub(r'[^A-Z0-9]', '', fn_upper.replace("MAU", "").replace("SO", ""))
    else:
        suffix = re.sub(r'[^A-Z0-9]', '', fn_upper)[:5]
        
    return f"{prefix}-{suffix}-{global_index}"

def extract_all_forms(input_path: Path) -> list[dict]:
    doc = fitz.open(str(input_path))
    stem = input_path.stem
    name = input_path.name
    n_pages = len(doc)
    print(f"\n[*] Đang xử lý: {name} ({n_pages} trang)")

    toc_mapping = build_toc_mapping(doc)
    print(f"    TOC mapping: {len(toc_mapping)} entries")

    metadata_list: list[dict] = []
    filename_counter: dict[str, int] = defaultdict(int)

    current_doc: fitz.Document | None = None
    cur_boundary_type = ""
    cur_form_number   = ""
    cur_title         = ""
    cur_title_clean   = ""
    cur_usage         = ""
    cur_keywords      = []  # Khởi tạo dưới dạng mảng (list)
    cur_start_page    = 0
    cur_filename      = ""

    def _flush(end_page_exclusive: int):
        nonlocal current_doc
        if current_doc is None: return

        is_phu_luc = (cur_boundary_type == "phu_luc")
        target_dir = APPENDIX_DIR if is_phu_luc else FORM_DIR

        base_name = cur_filename or "tai_lieu_chua_xac_dinh"
        filename_counter[base_name] += 1
        if filename_counter[base_name] > 1:
            base_name = f"{base_name}_{filename_counter[base_name]-1:03d}"

        save_path = unique_path(target_dir / f"{base_name}.pdf")
        current_doc.save(str(save_path))
        current_doc.close()

        doc_type = "Phụ lục" if is_phu_luc else "Biểu mẫu"
        print(f"   => [{doc_type}] {save_path.name}  (trang {cur_start_page}–{end_page_exclusive - 1})")

        # 1. Tự động sinh ID duy nhất
        doc_idx = len(metadata_list) + 1
        unique_id = generate_unique_id(name, cur_form_number, doc_idx)

        # 2. Xây dựng Text theo chuẩn văn xuôi tự nhiên
        _text_value = f"{cur_form_number} là '{cur_title_clean}' (trích từ file {name}). {cur_usage}".strip()

        meta_dict = {
            "unique_id":           unique_id,
            "source_pdf_filename": name,
            "form_number":         cur_form_number,
            "start_page":          cur_start_page,
            "end_page":            end_page_exclusive - 1,
            "form_title":          cur_title_clean,
            "usage":               cur_usage,
            "keywords":            cur_keywords, # 3. Đã là List thay vì String
            "text":                _text_value,
        }

        json_save_path = save_path.with_suffix(".json")
        with open(json_save_path, "w", encoding="utf-8") as jf:
            json.dump(meta_dict, jf, ensure_ascii=False, indent=4)
        
        meta_dict["json_file_path"] = str(json_save_path)
        metadata_list.append(meta_dict)

        current_doc = None

    for page_num in range(n_pages):
        page     = doc[page_num]
        raw_text = extract_text_from_page(page)
        lines    = filter_junk_lines(raw_text)

        if not lines:
            if current_doc is not None:
                current_doc.insert_pdf(doc, from_page=page_num, to_page=page_num)
            continue

        sig            = PageSignals(lines, raw_text)
        btype, bmarker = detect_boundary(sig, cur_title)

        is_new_boundary = bool(btype)

        if is_new_boundary:
            _flush(page_num + 1)

            current_doc       = fitz.open()
            cur_boundary_type = btype
            cur_form_number   = bmarker

            action_log = "tóm tắt Phụ lục" if btype == "phu_luc" else "đọc tiêu đề & trích xuất keyword"
            print(f"    -> Nhờ AI {action_log} ở trang {page_num + 1}...")
            
            form_code, form_title_clean, full_title, form_usage, form_keywords = extract_title_with_ollama(lines, btype)

            if form_code:
                code_norm = _normalize_code(form_code)
                is_title_weak = (
                    not form_title_clean
                    or "Bieu_mau_khong_ten" in form_title_clean
                    or len(form_title_clean) < 15
                    or form_title_clean.lower() in ["quyết định", "tờ khai", "báo cáo", "biên bản", "đơn đề nghị", "tờ trình"]
                    or _normalize_code(form_title_clean) == code_norm
                )
                if is_title_weak and code_norm in toc_mapping:
                    toc_title = _normalize_title(toc_mapping[code_norm])
                    if toc_title and len(toc_title) >= 15:
                        form_title_clean = toc_title
                        full_title = f"{_fix_wps_spacing(form_code)}: {form_title_clean}".strip()
                        print(f"    -> Đã thay thế tiêu đề yếu bằng dữ liệu từ TOC: {form_title_clean}")

            if form_code: cur_form_number = _fix_wps_spacing(form_code)
            cur_title_clean = form_title_clean
            cur_title       = full_title if full_title else bmarker
            cur_usage       = form_usage
            cur_keywords    = form_keywords
            cur_start_page  = page_num + 1

            clean_marker = clean_filename(_fix_wps_spacing(bmarker))
            clean_title  = (clean_filename(cur_title_clean)[:40] if cur_title_clean else clean_filename(cur_title)[:40])
            cur_filename = f"{stem}_p{cur_start_page:04d}_{clean_marker}_{clean_title}"

        if current_doc is not None:
            current_doc.insert_pdf(doc, from_page=page_num, to_page=page_num)

    _flush(n_pages + 1)
    doc.close()
    return metadata_list

def process_directory(input_dir: Path, output_dir: Path):
    for d in (output_dir, FORM_DIR, APPENDIX_DIR):
        d.mkdir(parents=True, exist_ok=True)

    all_metadata: list[dict] = []

    if HAS_DOCX2PDF:
        docx_files = sorted(input_dir.glob("*.docx"))
        if docx_files:
            print(f"[*] Tìm thấy {len(docx_files)} file .docx. Chuyển đổi sang PDF...")
            for docx_path in docx_files:
                pdf_path = docx_path.with_suffix(".pdf")
                if not pdf_path.exists():
                    try:
                        print(f"    -> {docx_path.name}")
                        docx2pdf_convert(str(docx_path), str(pdf_path))
                    except Exception as exc:
                        print(f"    [!] Lỗi: {docx_path.name} — {exc}")
            print("[*] Xong chuyển đổi DOCX → PDF.\n" + "─" * 60)

    pdf_files = sorted(input_dir.glob("*.pdf"))
    if not pdf_files:
        print(f"[-] Không tìm thấy file PDF trong: {input_dir}")
        return

    print(f"[*] Xử lý {len(pdf_files)} file PDF…\n" + "─" * 60)

    for pdf_file in pdf_files:
        try:
            file_meta = extract_all_forms(pdf_file)
            all_metadata.extend(file_meta)
        except Exception as exc:
            print(f"[!] Lỗi nghiêm trọng khi xử lý {pdf_file.name}: {exc}")
        print("─" * 60)

    # =========================================================================
    # BƯỚC QUÉT VÀ VÁ LỖI TỰ ĐỘNG
    # =========================================================================
    print("\n" + "═"*60)
    print("[*] BƯỚC CUỐI: TỰ ĐỘNG QUÉT VÀ VÁ LỖI DỮ LIỆU BỊ THIẾU...")
    fixed_count = 0
    for m in all_metadata:
        needs_usage = not m.get("usage")
        needs_keywords = not m.get("keywords") or len(m.get("keywords", [])) == 0
        
        if needs_usage or needs_keywords:
            form_num = m.get("form_number", "")
            form_title = m.get("form_title", "")
            if form_num or form_title:
                print(f"    -> Đang gọi AI vá lỗi cho: {form_num} - ({form_title[:40]}...)")
                new_usage, new_keywords = _generate_missing_fields(form_num, form_title)
                
                has_changed = False
                if needs_usage and new_usage:
                    m["usage"] = new_usage
                    # Update lại text văn xuôi nếu usage được cập nhật
                    m["text"] = f"{m.get('form_number', '')} là '{m.get('form_title', '')}' (trích từ file {m.get('source_pdf_filename', '')}). {new_usage}".strip()
                    has_changed = True
                
                if needs_keywords and new_keywords:
                    m["keywords"] = new_keywords
                    has_changed = True
                    
                if has_changed:
                    fixed_count += 1
                    jf_path = m.get("json_file_path")
                    if jf_path and Path(jf_path).exists():
                        m_copy = m.copy()
                        m_copy.pop("json_file_path", None)
                        with open(jf_path, "w", encoding="utf-8") as jf:
                            json.dump(m_copy, jf, ensure_ascii=False, indent=4)

    if fixed_count > 0:
        print(f"    => Đã vá/bổ sung thành công {fixed_count} mục.")
    else:
        print("    => Tuyệt vời! Mọi biểu mẫu đều đã đủ 'usage' và 'keywords'.")
    print("═"*60 + "\n")
    # =========================================================================

    for m in all_metadata:
        m.pop("json_file_path", None)

    json_path = output_dir / "metadata_bieu_mau.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_metadata, f, ensure_ascii=False, indent=4)

    titles_path = output_dir / "titles_extracted.txt"
    with open(titles_path, "w", encoding="utf-8") as f:
        for m in all_metadata:
            f.write(f"{m.get('unique_id', '')}\t{m.get('form_title', '')}\t{m.get('text', '')}\n")

    n_bm = sum(1 for m in all_metadata if not re.search(r'(?i)phụ\s*lục', str(m.get("form_number", ""))))
    n_pl = sum(1 for m in all_metadata if re.search(r'(?i)phụ\s*lục', str(m.get("form_number", ""))))

    print(f"""
╔══════════════════════════════════════════════════════════╗
║  HOÀN TẤT BÓC TÁCH (AI GEMMA2 + SELF-HEALING HOÀN HẢO)   ║
╠══════════════════════════════════════════════════════════╣
║  Tổng tài liệu đã trích xuất : {len(all_metadata):>5}                    ║
║  ├─ Biểu mẫu                 : {n_bm:>5}                    ║
║  └─ Phụ lục / Danh mục       : {n_pl:>5}                    ║
║  Thư mục biểu mẫu  : {str(FORM_DIR):<36} ║
║  Thư mục phụ lục   : {str(APPENDIX_DIR):<36} ║
║  File metadata     : {str(json_path):<36} ║
║  File titles       : {str(titles_path):<36} ║
╚══════════════════════════════════════════════════════════╝""")

    if os.name == "nt":
        os.startfile(str(output_dir))


if __name__ == "__main__":
    process_directory(INPUT_DIR, OUTPUT_DIR)