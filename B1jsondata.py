import json
import re
import os
import unicodedata

def make_htmlid(prefix, num):
    return f"{prefix}_{num}"

def clean_header(text):
    lines = text.split("\n")
    start_idx = 0
    
    for i, line in enumerate(lines):
        line_strip = line.strip()
        if not line_strip:
            start_idx = i + 1
            continue
        
        upper_line = line_strip.upper()
        is_header = False
        
        if "CỘNG HÒA" in upper_line or "CỘNG HOÀ" in upper_line:
            is_header = True
        elif "ĐỘC LẬP" in upper_line and "TỰ DO" in upper_line:
            is_header = True
        elif upper_line.startswith("SỐ:") or upper_line.startswith("SỐ :") or upper_line.startswith("SỐ: "):
            is_header = True
        elif "NGÀY" in upper_line and "THÁNG" in upper_line and "NĂM" in upper_line and len(line_strip) < 100:
            is_header = True
        elif upper_line in ["CHỈ THỊ", "QUYẾT ĐỊNH", "THÔNG TƯ", "NGHỊ QUYẾT", "THÔNG BÁO", "KẾ HOẠCH", "BÁO CÁO", "HƯỚNG DẪN"]:
            is_header = True
        elif upper_line.startswith("V/V") or upper_line.startswith("VỀ VIỆC"):
            is_header = True
        elif upper_line == line_strip and len(line_strip) > 5:
            is_header = True
        elif re.match(r'^[\*=\-]+$', line_strip):
            is_header = True
            
        if is_header:
            start_idx = i + 1
        else:
            break
            
    return "\n".join(lines[start_idx:]).strip()

def read_and_clean_lines(filepath):
    re_broken_header = re.compile(r"^(Phần|Chương|Mục|[ĐDÐ]iều)\s*$", re.IGNORECASE)
    re_fix_spacing = re.compile(r"^(Phần|Chương|Mục|[ĐDÐ]iều)\s*([IVXLCDM]+|\d+|thứ[ \t]+[a-zA-ZđĐ \t]+)\s*([.:\-\/])?", re.IGNORECASE)

    with open(filepath, "r", encoding="utf-8-sig") as f:
        buffer = ""
        for line in f:
            line = unicodedata.normalize('NFC', line)
            line = line.replace('\x0c', '').replace('\u200b', '')

            line = re.sub(r"(?i)[ĐDÐ]\s*i\s*ề\s*u", "Điều", line)
            line = re.sub(r"(?i)P\s*h\s*ầ\s*n", "Phần", line)
            line = re.sub(r"(?i)C\s*h\s*ư\s*ơ\s*n\s*g", "Chương", line)
            line = re.sub(r"(?i)M\s*ụ\s*c", "Mục", line)

            line = re_fix_spacing.sub(r"\1 \2\3", line)
            line_strip = line.strip()
            
            if not line_strip or line_strip.startswith("CÔNG BÁO"):
                continue
                
            if buffer:
                line_strip = buffer + line_strip
                buffer = ""
                
            if re_broken_header.match(line_strip):
                buffer = line_strip + " "
                continue
                
            yield line_strip
            
        if buffer:
            yield buffer.strip()

# =========================================================================
# BỘ LỌC KIỂM TRA RỚT DÒNG 
# =========================================================================
def is_fake_structure(line, regex, prev_line=""):
    if line.strip().startswith(('"', '“', '”')):
        return True
        
    match = regex.match(line)
    if not match: return False
    
    prefix_raw = match.group(1) 
    rest = line[len(prefix_raw):].strip() 
    
    prev_lower = prev_line.strip().lower()
    prefix_lower = prefix_raw.lower()

    is_big_header = prefix_lower.startswith(("phần", "chương", "mục", "điều", "diều", "ðiều"))

    # CHỐNG VĂN BẢN SỬA ĐỔI VÀ RỚT DÒNG
    if prev_lower.endswith(":"):
        if re.search(r"(sửa đổi|bổ sung|thay thế|như sau|thành điều|thêm điều|bãi bỏ)", prev_lower):
            if is_big_header:
                return True

    # CÂU LỬNG LƠ 
    if prev_lower and not prev_lower.endswith((".", ";", "!")):
        words = re.findall(r'\w+', prev_lower)
        last_words = words[-4:] if words else []
        hanging_keywords = {"khoản", "điểm", "điều", "mục", "phần", "của", "tại", "và", "là", "thành", "bỏ", "đổi", "thêm", "sau", "đây", "số", "với", "vào", "từ", "đến", "nay", "như", "về", "thuộc", "cho", "hoặc", "các", "những"}
        
        if any(kw in last_words for kw in hanging_keywords):
            if is_big_header:
                return True

    # KIỂM TRA DẤU CÂU VÀ CHÍNH TẢ
    has_punctuation = bool(re.match(r"^[\.\:\-\/\)]", rest))
    clean = re.sub(r"^[\.\:\-\/\)]+\s*", "", rest).strip()
    if not clean: 
        return False 
        
    clean_lower = clean.lower()
    
    if not has_punctuation:
        patterns = r"^(của|và|hoặc|thuộc|tại|theo|do|nay|bản|mới|cũ|quy|quy định|quy chế|điều lệ|được|bị|này|đó|nêu|trên|dưới|cùng|trong|về|đã|đang|sẽ|các|những|một|mọi|khi)\b|^(sắc lệnh|nghị quyết|thông tư|luật|pháp lệnh|chỉ thị|quyết định|nghị định|lệnh|khoản|điểm|điều|mục|chương|phần)\b"
        if re.search(patterns, clean_lower):
            return True 
            
        first_word_of_rest = clean.split()[0]
        if first_word_of_rest.islower():
            return True
            
    else:
        if re.search(r"^(của nghị quyết|của thông tư|của luật|của sắc lệnh|của nghị định)", clean_lower):
            return True

    return False

def txt_to_json(input_txt, output_json, max_items_per_chunk=50):
    document_structure = [] 
    preamble = {"type": "preamble", "title": "Phần mở đầu", "content": "", "children": []}
    has_preamble_content = False
    
    current_part, current_chapter, current_section, current_article = None, None, None, None
    current_clause, current_point, current_appendix = None, None, None
    
    part_count, chapter_count, section_count, article_count, appendix_count = 0, 0, 0, 0, 0
    is_skipping_footer, has_passed_footer = False, False 
    
    def append_text(node, text):
        if node["content"] == "": node["content"] = text
        else: node["content"] += "\n" + text

    re_kem_theo = re.compile(r"\(?(?:Kèm|Ban hành kèm)\s+theo.*?(?:Thông tư|Quyết định|Nghị định|Luật|Nghị quyết|Lệnh)", re.IGNORECASE)
    re_phuluc_gian = re.compile(r"P\s*H\s*Ụ\s*L\s*Ụ\s*C")
    
    vi_num = r"(?:\d+|nhất|hai|ba|tư|năm|sáu|bảy|tám|chín|mười|mươi|mốt|lăm|linh|lẻ)"
    text_num = r"thứ\s+" + vi_num + r"(?:\s+" + vi_num + r"){0,5}"

    re_part = re.compile(r"^(Phần\s*(?:[IVXLCDM]+(?=$|[\s\.\:\-\/])|\d+|" + text_num + r"))[\.\:\-]?\s*", re.IGNORECASE)
    re_chapter = re.compile(r"^(Chương\s*(?:[IVXLCDM]+(?=$|[\s\.\:\-\/])|\d+|" + text_num + r"))[\.\:\-]?\s*", re.IGNORECASE)
    re_section = re.compile(r"^(Mục\s*(?:[IVXLCDM]+(?=$|[\s\.\:\-\/])|\d+|" + text_num + r"))[\.\:\-]?\s*", re.IGNORECASE)
    re_article = re.compile(r"^([ĐDÐ]iều\s*(?:\d+[a-zA-ZđĐ]*|[IVXLCDM]+(?=$|[\s\.\:\-\/])|" + text_num + r"))[\.\:\-\/]?\s*", re.IGNORECASE)
    re_clause = re.compile(r"^(\d{1,3})\s*[\.\/\-\)]+(?:\s+|$)")
    
    re_point = re.compile(
        r"^("
        r"[a-zđĐ]\d*\)|"
        r"[a-zđĐ]\d*\.|"
        r"(?!\d{1,3}(?:[\.\,]\d{3})+(?:\s+|$))\d+(?:\.\d+)+[\.\)]?|"
        r"[\-\+\*\•]"
        r")(?:\s+|$)", 
        re.IGNORECASE
    )
    re_roman = re.compile(r"^([IVXLCDM]+)\s*[\.\/\-\)]+(?:\s+|$)", re.IGNORECASE)

    # KHỞI TẠO BỘ NHỚ NGẮN HẠN
    prev_line_for_filter = ""

    # =========================================================================
    # VÒNG LẶP XỬ LÝ CHÍNH
    # =========================================================================
    for line_strip in read_and_clean_lines(input_txt):
        upper_line = line_strip.upper()

        if upper_line.startswith(("NƠI NHẬN", "NƠI NHẬN:", "TM.", "KT.", "TL.", "TUQ.", "KT.BỘ TRƯỞNG")):
            if article_count > 0: 
                is_skipping_footer = True
                has_passed_footer = True 
                continue

        appendix_keywords = [
            "PHỤ LỤC", "DANH MỤC", "DANH SÁCH", "BIỂU MẪU", 
            "QUY CHẾ", "ĐIỀU LỆ", "HIỆP ĐỊNH", "NGHỊ ĐỊNH THƯ", 
            "QUY CHUẨN", "TIÊU CHUẨN", "HƯỚNG DẪN", "KẾ HOẠCH", "CHƯƠNG TRÌNH",
            "MẪU SỐ", "MẪU", "QUY TRÌNH"
        ]
        
        is_appendix_header = False
        cond_1 = any(upper_line.startswith(kw) for kw in appendix_keywords)
        cond_2 = bool(re_kem_theo.search(line_strip))
        cond_4 = bool(re_phuluc_gian.search(upper_line))

        if cond_1 or cond_4 or (upper_line.startswith("CÁC NỘI DUNG") and line_strip.isupper()):
            if has_passed_footer:
                is_appendix_header = True
            elif line_strip.isupper() and len(line_strip) < 150:
                is_appendix_header = True

        if cond_2:
            if line_strip.startswith("("):
                is_appendix_header = True
            elif has_passed_footer:
                is_appendix_header = True

        if is_appendix_header and ("CỘNG HÒA" in upper_line or "ĐỘC LẬP" in upper_line):
            is_appendix_header = False

        if is_appendix_header:
            if current_article and len(current_article["content"].strip()) < 5:
                is_appendix_header = False
            elif current_clause and len(current_clause["content"].strip()) < 5:
                is_appendix_header = False

        if is_skipping_footer:
            if is_appendix_header:
                is_skipping_footer = False 
            else:
                continue 
                
        is_appendix = False
        if is_appendix_header:
            if article_count > 0 or has_passed_footer:
                is_appendix = True

        if is_appendix:
            appendix_count += 1
            current_appendix = {
                "type": "appendix",
                "title": line_strip,
                "html_id": make_htmlid("phuluc", appendix_count),
                "content": "",
                "children": []
            }
            document_structure.append(current_appendix)
            current_part, current_chapter, current_section, current_article, current_clause, current_point = None, None, None, None, None, None
            continue
            
        if current_appendix:
            roman_match = re_roman.match(line_strip)
            if roman_match or (re_article.match(line_strip) and not is_fake_structure(line_strip, re_article, prev_line_for_filter)):
                chunk_title = roman_match.group(1).upper() if roman_match else re_article.match(line_strip).group(1)
                current_clause = {
                    "type": "clause",
                    "title": chunk_title,
                    "content": line_strip, 
                    "children": []
                }
                current_appendix["children"].append(current_clause)
                current_point = None
                continue

        # =====================================================================
        # BƯỚC LỌC ĐÃ ĐƯỢC TRUYỀN ĐẦY ĐỦ THAM SỐ
        # =====================================================================
        is_part = bool(re_part.match(line_strip)) and not is_fake_structure(line_strip, re_part, prev_line_for_filter)
        is_chapter = bool(re_chapter.match(line_strip)) and not is_fake_structure(line_strip, re_chapter, prev_line_for_filter)
        is_section = bool(re_section.match(line_strip)) and not is_fake_structure(line_strip, re_section, prev_line_for_filter)
        is_article = bool(re_article.match(line_strip)) and not is_fake_structure(line_strip, re_article, prev_line_for_filter)
        is_clause = bool(re_clause.match(line_strip)) and not is_fake_structure(line_strip, re_clause, prev_line_for_filter)
        is_point = bool(re_point.match(line_strip)) and not is_fake_structure(line_strip, re_point, prev_line_for_filter)

        if is_part:
            part_count += 1
            current_part = {
                "type": "part",
                "title": line_strip,
                "html_id": make_htmlid("phan", part_count),
                "content": "",
                "children": []
            }
            document_structure.append(current_part)
            current_chapter, current_section, current_article, current_clause, current_point, current_appendix = None, None, None, None, None, None
            
        elif is_chapter:
            chapter_count += 1
            current_chapter = {
                "type": "chapter",
                "title": line_strip,
                "html_id": make_htmlid("chuong", chapter_count),
                "content": "",
                "children": []
            }
            if current_part: current_part["children"].append(current_chapter)
            else: document_structure.append(current_chapter)
            current_section, current_article, current_clause, current_point, current_appendix = None, None, None, None, None
            
        elif is_section:
            section_count += 1
            current_section = {
                "type": "section",
                "title": line_strip,
                "html_id": make_htmlid("muc", section_count),
                "content": "",
                "children": []
            }
            if current_chapter: current_chapter["children"].append(current_section)
            elif current_part: current_part["children"].append(current_section)
            else: document_structure.append(current_section)
            current_article, current_clause, current_point, current_appendix = None, None, None, None
            
        elif is_article:
            article_count += 1
            current_article = {
                "type": "article",
                "title": line_strip,
                "html_id": make_htmlid("dieu", article_count),
                "content": "",
                "children": []
            }
            if current_section: current_section["children"].append(current_article)
            elif current_chapter: current_chapter["children"].append(current_article)
            elif current_part: current_part["children"].append(current_article)
            else: document_structure.append(current_article) 
            current_clause, current_point, current_appendix = None, None, None

        elif is_clause:
            match = re_clause.match(line_strip)
            clause_number = match.group(1)
            current_clause = {
                "type": "clause",
                "title": clause_number,
                "content": line_strip, 
                "children": []
            }
            if current_article: current_article["children"].append(current_clause)
            elif current_section: current_section["children"].append(current_clause)
            elif current_chapter: current_chapter["children"].append(current_clause)
            elif current_part: current_part["children"].append(current_clause)
            elif current_appendix: current_appendix["children"].append(current_clause)
            else: document_structure.append(current_clause)
            current_point = None
            
        elif is_point:
            has_parent = bool(current_clause or current_article or current_section or current_chapter or current_part or current_appendix)
            if has_parent:
                match_title = re_point.match(line_strip)
                point_title = match_title.group(1) if match_title else "point"
                current_point = {
                    "type" : "point",
                    "title": point_title,
                    "content": line_strip
                }
                if current_clause: current_clause["children"].append(current_point)
                elif current_article: current_article["children"].append(current_point)
                elif current_section: current_section["children"].append(current_point)
                elif current_chapter: current_chapter["children"].append(current_point)
                elif current_part: current_part["children"].append(current_point)
                elif current_appendix: current_appendix["children"].append(current_point)
            else:
                current_point = None
                append_text(preamble, line_strip)
                has_preamble_content = True
        
        else:
            if current_point: append_text(current_point, line_strip)
            elif current_clause: append_text(current_clause, line_strip)
            elif current_article: append_text(current_article, line_strip)
            elif current_section: append_text(current_section, line_strip)
            elif current_chapter: append_text(current_chapter, line_strip)
            elif current_part: append_text(current_part, line_strip)
            elif current_appendix: append_text(current_appendix, line_strip)
            else:
                append_text(preamble, line_strip)
                has_preamble_content = True

        # NẠP DỮ LIỆU VÀO BỘ NHỚ NGẮN HẠN
        if line_strip.strip():
            prev_line_for_filter = line_strip

    if has_preamble_content:
        cleaned_preamble_content = clean_header(preamble["content"])
        if cleaned_preamble_content:
            preamble["content"] = cleaned_preamble_content
            if len(document_structure) == 0:
                preamble["type"] = "unstructured_text"
                preamble["title"] = "Nội dung toàn văn"
                document_structure.append(preamble)
            else:
                document_structure.insert(0, preamble)

    base_name, ext = os.path.splitext(output_json)
    
    if os.path.exists(output_json):
        os.remove(output_json)
        
    if len(document_structure) <= max_items_per_chunk:
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(document_structure, f, ensure_ascii=False, indent=3)
    else:
        for i in range(0, len(document_structure), max_items_per_chunk):
            chunk_data = document_structure[i : i + max_items_per_chunk]
            part_number = (i // max_items_per_chunk) + 1
            chunk_filepath = f"{base_name}_part_{part_number}{ext}"
            with open(chunk_filepath, "w", encoding="utf-8") as f:
                json.dump(chunk_data, f, ensure_ascii=False, indent=3)

if __name__ == "__main__":
    # --- BẠN THAY ĐỔI ĐƯỜNG DẪN Ở ĐÂY CHO PHÙ HỢP VỚI MÁY CỦA BẠN ---
    input_folder = "D:/NCKH/TaskW5/DATA/Thue"
    output_folder = "D:/NCKH/TaskW5/DATA/Outputjson" 
    os.makedirs(output_folder, exist_ok=True)

    success_count = 0
    error_count = 0

    for root, dirs, files in os.walk(input_folder):
        for filename in files:
            if filename.lower().endswith(".txt"):
                txt_path = os.path.join(root, filename)
                basename = os.path.splitext(filename)[0]
                dir_name = os.path.basename(root)
                
                if dir_name == os.path.basename(input_folder):
                    output_path = output_folder
                else:
                    output_path = os.path.join(output_folder, dir_name)
                    
                os.makedirs(output_path, exist_ok=True)
                json_path = os.path.join(output_path, basename + ".json")
                
                try:
                    txt_to_json(txt_path, json_path, max_items_per_chunk=50)
                    success_count += 1
                except Exception as e:
                    error_count += 1

    print(f" HOÀN TẤT! Thành công: {success_count} file")