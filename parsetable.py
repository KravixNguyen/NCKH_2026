import os
import json
import glob
import pdfplumber
from docx import Document

def generate_semantic_text(table_title, row_data, doc_name):
    """
    Tạo văn bản ngữ nghĩa (semantic text) cho từng dòng để đưa vào Vector DB.
    """
    valid_data = {k: v for k, v in row_data.items() if v and str(v).strip()}
    
    if not valid_data:
        return ""
        
    details = ", ".join([f"{k}: {v}" for k, v in valid_data.items()])
    semantic_text = f"Trong bảng/mẫu '{table_title}' của văn bản {doc_name}, có các thông tin sau: {details}."
    return semantic_text

def process_pdf_table(pdf_path):
    """Trích xuất bảng từ file PDF."""
    file_name = os.path.basename(pdf_path)
    extracted_chunks = []
    
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            tables = page.extract_tables()
            
            for table_idx, table in enumerate(tables):
                if not table or len(table) < 2:
                    continue
                
                table_title = table[0][0] if table[0][0] else f"Bảng số {table_idx + 1} trang {page_num}"
                table_title = str(table_title).replace('\n', ' ').strip()
                
                parent_id = f"parent_{file_name}_p{page_num}_tbl{table_idx}"
                
                # CHUNK CẤP CHA
                parent_chunk = {
                    "chunk_id": parent_id,
                    "type": "parent",
                    "metadata": {
                        "source_filename": file_name,
                        "start_page": page_num,
                        "end_page": page_num,
                        "table_title": table_title
                    },
                    "content": f"Bảng: {table_title}. Nguồn: {file_name}, trang {page_num}.",
                    "semantic_text": f"Thông tin tổng quan về bảng {table_title} được quy định tại văn bản {file_name}."
                }
                extracted_chunks.append(parent_chunk)
                
                # CHUNK CẤP CON
                headers = table[0]
                headers = [str(h).replace('\n', ' ').strip() if h else f"Cột_{i}" for i, h in enumerate(headers)]
                
                for row_idx, row in enumerate(table[1:], start=1):
                    if not any(row):
                        continue
                        
                    row_data = {}
                    for col_idx, cell_value in enumerate(row):
                        header_name = headers[col_idx] if col_idx < len(headers) else f"Cột_{col_idx}"
                        row_data[header_name] = str(cell_value).replace('\n', ' ').strip() if cell_value else ""
                        
                    child_id = f"child_{parent_id}_row{row_idx}"
                    semantic_text = generate_semantic_text(table_title, row_data, file_name)
                    
                    if semantic_text:
                        child_chunk = {
                            "chunk_id": child_id,
                            "parent_id": parent_id,
                            "type": "child",
                            "metadata": {
                                "row_index": row_idx
                            },
                            "content": json.dumps(row_data, ensure_ascii=False),
                            "semantic_text": semantic_text
                        }
                        extracted_chunks.append(child_chunk)
                        
    return extracted_chunks

def process_word_table(docx_path):
    """Trích xuất bảng từ file Word (.docx)."""
    file_name = os.path.basename(docx_path)
    extracted_chunks = []
    doc = Document(docx_path)
    
    for table_idx, table in enumerate(doc.tables):
        if len(table.rows) < 2:
            continue
            
        table_title = f"Bảng biểu {table_idx + 1}" 
        parent_id = f"parent_{file_name}_tbl{table_idx}"
        
        # CHUNK CẤP CHA
        parent_chunk = {
            "chunk_id": parent_id,
            "type": "parent",
            "metadata": {
                "source_filename": file_name,
                "table_title": table_title
            },
            "content": f"Bảng: {table_title}. Nguồn: {file_name}.",
            "semantic_text": f"Thông tin tổng quan về bảng {table_title} được quy định tại văn bản {file_name}."
        }
        extracted_chunks.append(parent_chunk)
        
        # CHUNK CẤP CON
        headers = [cell.text.replace('\n', ' ').strip() for cell in table.rows[0].cells]
        
        for row_idx, row in enumerate(table.rows[1:], start=1):
            row_data = {}
            for col_idx, cell in enumerate(row.cells):
                header_name = headers[col_idx] if col_idx < len(headers) else f"Cột_{col_idx}"
                row_data[header_name] = cell.text.replace('\n', ' ').strip()
                
            child_id = f"child_{parent_id}_row{row_idx}"
            semantic_text = generate_semantic_text(table_title, row_data, file_name)
            
            if semantic_text:
                child_chunk = {
                    "chunk_id": child_id,
                    "parent_id": parent_id,
                    "type": "child",
                    "metadata": {
                        "row_index": row_idx
                    },
                    "content": json.dumps(row_data, ensure_ascii=False),
                    "semantic_text": semantic_text
                }
                extracted_chunks.append(child_chunk)
                
    return extracted_chunks

# ==========================================
# CÁCH SỬ DỤNG BỘ CODE
# ==========================================
if __name__ == "__main__":
    # Thư mục chứa dữ liệu gốc
    DATA_DIR = r"D:\NCKH\TaskW8\DATA"
    
    # Tạo thư mục OUTPUT nằm cùng cấp để lưu kết quả
    OUTPUT_DIR = r"D:\NCKH\TaskW8\OUTPUT"
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Đổi đuôi thành .jsonl (JSON Lines) để lưu từng dòng an toàn cho RAM
    output_file_path = os.path.join(OUTPUT_DIR, "extracted_database.jsonl")
    
    print(f"Đang quét dữ liệu tại: {DATA_DIR}")
    
    # Lấy danh sách tất cả file Word (.docx) và PDF
    # Lưu ý: python-docx mặc định chỉ hỗ trợ .docx, không hỗ trợ .doc cũ
    all_files = glob.glob(os.path.join(DATA_DIR, "*.*"))
    target_files = [f for f in all_files if f.lower().endswith(('.pdf', '.docx'))]
    
    print(f"Tìm thấy tổng cộng {len(target_files)} file hợp lệ (.pdf, .docx).")
    
    # Mở file chế độ 'w' (ghi đè) hoặc 'a' (ghi tiếp)
    with open(output_file_path, "w", encoding="utf-8") as outfile:
        for file_path in target_files:
            file_name = os.path.basename(file_path)
            print(f"Đang xử lý: {file_name}...", end=" ")
            
            try:
                file_chunks = []
                if file_path.lower().endswith('.pdf'):
                    file_chunks = process_pdf_table(file_path)
                elif file_path.lower().endswith('.docx'):
                    file_chunks = process_word_table(file_path)
                    
                # Ghi ngay các chunk vừa lấy được xuống ổ cứng
                for chunk in file_chunks:
                    json.dump(chunk, outfile, ensure_ascii=False)
                    outfile.write('\n') # Ký tự xuống dòng cho JSON Lines
                    
                print(f"[THÀNH CÔNG] - Trích xuất {len(file_chunks)} chunks.")
            except Exception as e:
                print(f"[LỖI] - Bỏ qua do lỗi: {e}")
                
    print(f"\n[HOÀN TẤT] Toàn bộ dữ liệu đã được tổng hợp an toàn tại: {output_file_path}")