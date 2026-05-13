import json
import os
import re

def chunk_legal_document(tree_json_path, raw_json_path, output_json_path):
    chunks = []
    basename = os.path.basename(tree_json_path)
    
    with open(tree_json_path, "r", encoding="utf-8") as f:
        tree_data = json.load(f)

    def fix_broken_characters(text):
        if not text: return ""
        text = text.replace("\r\n", "\n")
        protected_kw = r'(?im)^(phần|chương|mục|điều|khoản|điểm|phụ lục)\s+([A-Z0-9IVXLCDM]+|[a-z])[\.\)]?'
        text = re.sub(protected_kw, r'\1 \2', text)
        text = re.sub(r'\b(\w+)\n+([a-zA-ZđĐ0-9][\)\.])', r'\1 \2', text)

        def safe_merge(match):
            w1 = match.group(1) 
            w2 = match.group(2) 
            if len(w2) == 1 and re.match(r'^[a-zA-ZđĐ]$', w2):
                valid_finals = ['c', 'm', 'n', 'p', 't', 'g', 'h']
                if w2.lower() in valid_finals: return f"{w1}{w2}" 
                else: return f"{w1} {w2}" 
            return f"{w1}{w2}"

        for _ in range(2):
            text = re.sub(
                r'\b([A-ZĐa-zđàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]{1,5})\n([A-ZĐa-zđàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]{1,3})\b', 
                safe_merge, text
            )

        text = re.sub(r'(?<=\w)\n(?=\w)', ' ', text)
        text = re.sub(r'\n[-–—]{3,}\n', '\n', text)
        text = re.sub(r'\n\s*-\s+', '\n- ', text)
        text = re.sub(r'\n\s*\(\d+\)', lambda m: "\n" + m.group().strip(), text)
        text = re.sub(r'[ \t]+', ' ', text)
        text = re.sub(r'\s+([,.;:!?])', r'\1', text)
        text = re.sub(r'([,.;:!?])(?=[^\s\d])', r'\1 ', text) 
        text = re.sub(r'\n\s+', '\n', text)
        text = re.sub(r'[ \t]+\n', '\n', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    def apply_fix_to_tree(nodes):
        for node in nodes:
            if "content" in node: node["content"] = fix_broken_characters(node["content"])
            if "title" in node: node["title"] = fix_broken_characters(node["title"])
            if "children" in node: apply_fix_to_tree(node["children"])

    apply_fix_to_tree(tree_data)

    merged_tree_data = []
    temp_text = []

    for item in tree_data:
        t = item.get("type", "")
        if t in ["preamble", "unstructured_text"] or (t == "point" and not item.get("children")):
            title = item.get("title", "").strip()
            content = item.get("content", "").strip()
            
            if title and title not in content and t != "point": temp_text.append(title)
            if content: temp_text.append(content)
        else:
            if temp_text:
                merged_tree_data.append({"type": "unstructured_text", "title": "Nội dung chung", "content": "\n".join(temp_text).strip(), "children": []})
                temp_text = []
            merged_tree_data.append(item)

    if temp_text:
        merged_tree_data.append({"type": "unstructured_text", "title": "", "content": "\n".join(temp_text).strip(), "children": []})

    tree_data = merged_tree_data 

    def check_is_structured(nodes):
        for n in nodes:
            if n.get("type", "") in ["part", "chapter", "section", "article", "clause"]: return True
            if check_is_structured(n.get("children", [])): return True
        return False
        
    is_doc_structured = check_is_structured(tree_data)
        
    raw_document_info, source_metadata = {}, {}
    if os.path.exists(raw_json_path):
        try:
            with open(raw_json_path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
                if isinstance(raw_data, dict):
                    raw_document_info = raw_data.get("document_info", {})
                    parsed_block = raw_data.get("parsed_result", raw_data)
                    source_metadata = {"metadata": parsed_block.get("metadata", {}), "attachments": parsed_block.get("attachments", [])}
        except Exception as e:
            pass

    file_document_info = {"document": basename, "raw_document_info": raw_document_info, "source_metadata": source_metadata}

    def estimate_tokens(text):
        return int(len(text.split()) * 1.3)

    def split_long_text(text, max_tokens=500):
        paragraphs = text.split("\n")
        chunks = []
        current = ""
        
        for p in paragraphs:
            candidate = current + "\n" + p if current else p
            
            if estimate_tokens(candidate) > max_tokens:
                if current:
                    chunks.append(current.strip())
                    candidate = p 
                
                if estimate_tokens(candidate) > max_tokens:
                    words = candidate.split()
                    temp_chunk = []
                    for w in words:
                        temp_chunk.append(w)
                        if estimate_tokens(" ".join(temp_chunk)) >= max_tokens:
                            chunks.append(" ".join(temp_chunk))
                            temp_chunk = []
                    
                    current = " ".join(temp_chunk) if temp_chunk else ""
                else:
                    current = candidate
            else:
                current = candidate
                
        if current.strip():
            tail = current.strip()
            if chunks and len(tail.split()) < 15:
                chunks[-1] += "\n" + tail
            else:
                chunks.append(tail)
                
        return chunks

    def split_markdown_table(table_text, max_tokens=500):
        lines = table_text.strip().split('\n')
        header_lines, data_lines = [], []
        is_header_parsed = False
        
        for line in lines:
            if "|" in line:
                if not is_header_parsed:
                    header_lines.append(line)
                    if re.match(r'^[\s\|:-]+$', line) and "-" in line: 
                        is_header_parsed = True
                else:
                    data_lines.append(line)
            else:
                data_lines.append(line)

        if not is_header_parsed: 
            return split_long_text(table_text, max_tokens)

        table_chunks, current_chunk_lines = [], header_lines.copy()
        for row in data_lines:
            candidate_lines = current_chunk_lines + [row]
            candidate_text = "\n".join(candidate_lines)
            
            if estimate_tokens(candidate_text) > max_tokens:
                if len(current_chunk_lines) > len(header_lines):
                    table_chunks.append("\n".join(current_chunk_lines))
                    current_chunk_lines = header_lines.copy() + [row]
                else:
                    table_chunks.extend(split_long_text(candidate_text, max_tokens))
                    current_chunk_lines = header_lines.copy()
            else:
                current_chunk_lines = candidate_lines
                
        if len(current_chunk_lines) > len(header_lines):
            table_chunks.append("\n".join(current_chunk_lines))
            
        return table_chunks

    def append_smart_chunk(text, metadata):
        text_strip = text.strip()
        
        if not text_strip: 
            return
        
        max_tokens = 555 
        base_type = metadata.get("chunk_type", "unknown")
        
        if estimate_tokens(text_strip) <= max_tokens:
            chunks.append({"text": text_strip, "metadata": metadata, "documentinfo": file_document_info})
            return
            
        # 🌟 CẬP NHẬT QUAN TRỌNG:
        # Vẫn giữ nguyên khối Điều/Khoản, NHƯNG Bổ sung ngưỡng an toàn 1000 tokens!
        # Nếu lớn hơn 1000 tokens (tầm 1300 chữ), TƯỚC QUYỀN MIỄN CẮT để bảo vệ Database.
        if base_type in ["clause", "article"] and estimate_tokens(text_strip) <= 1000:
            chunks.append({"text": text_strip, "metadata": metadata, "documentinfo": file_document_info})
            return

        # Vượt quá giới hạn -> Giao cho máy chém xử lý
        if text_strip.count("|") > 3 and "\n" in text_strip:
            split_parts = split_markdown_table(text_strip, max_tokens)
        else:
            split_parts = split_long_text(text_strip, max_tokens)
            
        for i, part in enumerate(split_parts):
            part_strip = part.strip()
            
            if not part_strip:
                continue
                
            meta_copy = metadata.copy()
            meta_copy["chunk_type"] = f"{base_type}_part_{i+1}"
            chunks.append({"text": part_strip, "metadata": meta_copy, "documentinfo": file_document_info})

    # =====================================================================
    # LUỒNG XỬ LÝ CHUNKING CHÍNH
    # =====================================================================
    if not is_doc_structured:
        all_text_parts = []
        def gather_unstructured_text(nodes):
            for n in nodes:
                if n.get("type") in ["preamble", "unstructured_text"]:
                    all_text_parts.append(f"{n.get('title', '')}\n{n.get('content', '')}".strip())
                else:
                    if n.get("content"): all_text_parts.append(n.get("content", ""))
                gather_unstructured_text(n.get("children", []))
        
        gather_unstructured_text(tree_data)
        full_unstructured_text = "\n".join([t for t in all_text_parts if t.strip()])
        if full_unstructured_text:
            append_smart_chunk(
                full_unstructured_text,
                {
                    "part": "", "chapter": "", "section": "", "article": "", "article_id": "", "clause": "", "appendix": "", "point": None,
                    "chunk_type": "unstructured_text", "is_structured": False
                }
            )
    else:
        def traverse(node, context, meta_context):
            node_type = node.get("type", "")
            node_title = node.get("title", "")
            node_content = node.get("content", "")
            children = node.get("children", [])
            
            curr_context = context.copy()
            curr_meta = meta_context.copy()

            def smart_merge(title, content):
                t = title.strip()
                c = content.strip()
                if not t: return c
                if not c: return t
                clean_t = re.sub(r'[.:\s]+$', '', t).lower()
                clean_c = c.lower()
                if clean_c.startswith(clean_t):
                    return c
                return f"{t}\n{c}"

            def extract_short_meta(n_type, title_text):
                t = title_text.strip()
                if not t: return ""
                
                patterns = {
                    "part": r"^(Phần\s+(?:[IVXLCDM]+|\d+|thứ\s+[\w\s]+))",
                    "chapter": r"^(Chương\s+(?:[IVXLCDM]+|\d+|thứ\s+[\w\s]+))",
                    "section": r"^(Mục\s+(?:[IVXLCDM]+|\d+|thứ\s+[\w\s]+))",
                    "article": r"^(Điều\s+(?:\d+[a-zA-ZđĐ]*|[IVXLCDM]+))",
                    "clause": r"^(\d+[a-zA-ZđĐ]*)", 
                    "appendix": r"^(Phụ\s*lục\s*[A-Z0-9IVXLCDM\-]*)"
                }
                
                if n_type in patterns:
                    match = re.search(patterns[n_type], t, re.IGNORECASE)
                    if match:
                        return match.group(1).strip()
                
                parts = re.split(r'[.:\-]', t)
                if parts:
                    return parts[0].strip()[:40] 
                return t[:40].strip()

            context_string = smart_merge(node_title, node_content)
            meta_string = extract_short_meta(node_type, node_title)

            if node_type == "part": 
                curr_context["part"] = context_string
                curr_meta["part"] = meta_string
            elif node_type == "chapter": 
                curr_context["chapter"] = context_string
                curr_meta["chapter"] = meta_string
            elif node_type == "section": 
                curr_context["section"] = context_string
                curr_meta["section"] = meta_string
            elif node_type == "article": 
                curr_context["article"] = context_string
                curr_meta["article"] = meta_string
                curr_meta["article_id"] = node.get("html_id", "")
            elif node_type == "clause": 
                curr_context["clause"] = context_string
                curr_meta["clause"] = meta_string
            
            # Chỉ truyền Tiêu đề xuống cho con, KHÔNG truyền Nội dung xuống
            elif node_type == "appendix": 
                curr_context["appendix"] = node_title.strip() 
                curr_meta["appendix"] = meta_string

            def build_full_text(base_text, points_text=""):
                parts = []
                if curr_context.get("appendix"): parts.append(curr_context.get("appendix"))
                if curr_context.get("part"): parts.append(curr_context.get("part"))
                if curr_context.get("chapter"): parts.append(curr_context.get("chapter"))
                if curr_context.get("section"): parts.append(curr_context.get("section"))
                if curr_context.get("article"): parts.append(curr_context.get("article"))
                
                combined_so_far = "\n".join(parts)
                
                if base_text:
                    bt = base_text.strip()
                    if bt and bt not in combined_so_far:
                        parts.append(bt)
                
                if points_text: parts.append(points_text.strip())
                
                seen = set()
                unique_parts = []
                for p in parts:
                    p_strip = p.strip()
                    if p_strip and p_strip not in seen:
                        seen.add(p_strip)
                        unique_parts.append(p_strip)
                        
                return "\n\n".join(unique_parts)

            def create_metadata(point_status=None, chunk_type=""):
                return {
                    "part": curr_meta.get("part", ""),
                    "chapter": curr_meta.get("chapter", ""),
                    "section": curr_meta.get("section", ""),
                    "article": curr_meta.get("article", ""),
                    "article_id": curr_meta.get("article_id", ""),
                    "clause": curr_meta.get("clause", ""),
                    "appendix": curr_meta.get("appendix", ""),
                    "point": point_status, "chunk_type": chunk_type, "is_structured": True
                }

            if node_type in ["preamble", "unstructured_text"]:
                if node_content.strip():
                    append_smart_chunk(node_content.strip(), create_metadata(chunk_type="unstructured_text"))
                    
            elif node_type == "article":
                has_clauses = any(child.get("type") == "clause" for child in children)
                if not has_clauses:
                    p_text = "\n".join([child.get("content", "") for child in children if child.get("type") == "point"])
                    append_smart_chunk(build_full_text("", p_text), create_metadata(point_status="multiple" if p_text else None, chunk_type="article"))
                else:
                    for child in children: traverse(child, curr_context, curr_meta)
                    
            elif node_type == "clause":
                p_text = "\n".join([child.get("content", "") for child in children if child.get("type") == "point"])
                append_smart_chunk(build_full_text(curr_context.get("clause", ""), p_text), create_metadata(point_status="multiple" if p_text else None, chunk_type="clause"))
                
            elif node_type == "appendix":
                if node_content.strip():
                    append_smart_chunk(build_full_text(node_content.strip()), create_metadata(chunk_type="appendix_intro"))
                
                for child in children:
                    traverse(child, curr_context, curr_meta)
                    
            else:
                clean_content = node_content.strip()
                if clean_content and node_type != "root":
                    assigned_type = "unstructured_text" if node_type == "point" else (node_type if node_type else "unknown")
                    if node_type in ["part", "chapter", "section"]:
                        append_smart_chunk(build_full_text(""), create_metadata(chunk_type=assigned_type))
                    else:
                        append_smart_chunk(build_full_text(clean_content), create_metadata(chunk_type=assigned_type))
                
                for child in children: 
                    traverse(child, curr_context, curr_meta)

        for item in tree_data:
            traverse(item, {}, {})
        
        for chunk in chunks:
            meta = chunk.get("metadata", {})
            if meta.get("is_structured") == True and meta.get("chunk_type") in ["unstructured_text", "unknown"]:
                meta["chunk_type"] = "preamble"

    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

def chunking_pipeline(folder1, folder2, out_folder):
    os.makedirs(out_folder, exist_ok=True)
    for root, dirs, files in os.walk(folder1):
        for filename in files:
            if filename.lower().endswith(".json"):
                tree_json_path = os.path.join(root, filename)
                rel_path = os.path.relpath(root, folder1)
                raw_json_dir = folder2 if rel_path == "." else os.path.join(folder2, rel_path)
                raw_json_path = os.path.join(raw_json_dir, filename)
                out_dir = out_folder if rel_path == "." else os.path.join(out_folder, rel_path)
                os.makedirs(out_dir, exist_ok=True)
                
                basename = os.path.splitext(filename)[0]
                out_json_path = os.path.join(out_dir, basename + "_chunking.json")
                
                print(f"🔄 Đang xử lý: {filename}")
                try:
                    chunk_legal_document(tree_json_path, raw_json_path, out_json_path)
                    print(f"   ✅ Đã lưu chunk tại: {out_json_path}")
                except Exception as e:
                    print(f"   ❌ Lỗi xử lý file {filename}: {e}")

if __name__ == "__main__":
    input_folder1 = "D:/NCKH/TaskW5/DATA/Outputjson"
    input_folder2 = "D:/NCKH/TaskW5/DATA/Thue"
    output_folder = "D:/NCKH/TaskW5/DATA/Outputchunking"
    
    chunking_pipeline(input_folder1, input_folder2, output_folder)