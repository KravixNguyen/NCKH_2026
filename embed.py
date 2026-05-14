import chromadb
from chromadb.utils import embedding_functions
import json
import os
import torch
import shutil
import uuid # Import thêm để tạo ID duy nhất

# ================= CẤU HÌNH ĐƯỜNG DẪN =================
DB_DIR = r"D:\NCKH\TaskW8\Form2.1\ChromaDB"
JSON_FILE_PATH = r"D:\NCKH\TaskW8\Form2.1\metadata_bieu_mau_updated.json"
# Nâng cấp sang BGE-M3 (1024 dimensions)
MODEL_NAME = "BAAI/bge-m3" 

# ================= TỐI ƯU HÓA GPU (RTX 4050) =================
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

def build_database():
    print("="*65)
    print("📦 NÂNG CẤP DATABASE VECTOR VỚI BGE-M3 (TÍCH HỢP KEYWORDS)")
    print(f"🚀 Thiết bị xử lý: [{DEVICE.upper()}]")
    print("="*65)

    if not os.path.exists(JSON_FILE_PATH):
        print(f"❌ Lỗi: Không tìm thấy file JSON tại {JSON_FILE_PATH}")
        return

    # 1. Kiểm tra và xử lý xung đột Dimension
    if os.path.exists(DB_DIR):
        print("⚠️ Phát hiện Database cũ.")
        confirm = input("Bạn CẦN xóa Database cũ để nạp lại dữ liệu mới (có keywords). Đồng ý? (y/n): ")
        if confirm.lower() == 'y':
            shutil.rmtree(DB_DIR)
            print("  ➜ Đã xóa Database cũ thành công.")
        else:
            print("❌ Đã hủy. Cần xóa DB cũ để tránh xung đột dữ liệu.")
            return

    # 2. Khởi tạo ChromaDB mới
    client = chromadb.PersistentClient(path=DB_DIR)
    
    # 3. Khởi tạo Model BGE-M3
    print(f"⏳ Đang tải model '{MODEL_NAME}' lên {DEVICE.upper()} (Vui lòng chờ)...")
    bge_m3_ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=MODEL_NAME,
        device=DEVICE
    )
    
    collection = client.get_or_create_collection(
        name="legal_forms_collection",
        embedding_function=bge_m3_ef,
        metadata={"hnsw:space": "cosine"} # Tối ưu cho so khớp văn bản pháp luật
    )

    # 4. Đọc dữ liệu
    print(f"📥 Đang đọc dữ liệu từ: {JSON_FILE_PATH}...")
    with open(JSON_FILE_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
        
    documents, metadatas, ids = [], [], []

    for index, item in enumerate(data):
        form_num   = str(item.get('form_number', '')).strip()
        title      = str(item.get('form_title', '')).strip() or f"Biểu mẫu {form_num}"
        
        source_pdf = str(item.get('source_pdf_filename', '')).strip()
        usage      = str(item.get('usage', '')).strip()
        text       = str(item.get('text', '')).strip()
        
        # --- ĐOẠN ĐÃ ĐƯỢC CẬP NHẬT ---
        # Xử lý list keywords thành chuỗi cách nhau bởi dấu phẩy
        raw_keywords = item.get('keywords', [])
        if isinstance(raw_keywords, list):
            keywords = ", ".join(raw_keywords)
        else:
            keywords = str(raw_keywords).strip()
        # -----------------------------

        # BGE-M3 hiểu ngữ cảnh rất tốt, ta cung cấp format giàu thông tin hơn
        # CHÚ Ý: Đưa trực tiếp `keywords` vào chuỗi này để Vector Model "học" từ đồng nghĩa
        document_content = (
            f"Số hiệu: {form_num}. "
            f"Tiêu đề biểu mẫu: {title}. "
            f"Từ khóa liên quan, từ lóng: {keywords}. "
            f"Công dụng và mục đích: {usage}. "
            f"Nội dung tóm lược: {text[:500]}"
        )

        # Vá lỗi uuid_short chưa được định nghĩa ở code cũ
        unique_id = f"doc_{index}_{uuid.uuid4().hex[:8]}"

        meta = {
            "form_number":          form_num,
            "form_title":           title,
            "source_pdf_filename":  source_pdf,
            "usage":                usage,
            "keywords":             keywords, # Lưu chuỗi keywords đã nối bằng dấu phẩy vào metadata
        }

        documents.append(document_content)
        metadatas.append(meta)
        ids.append(unique_id)

    # 5. Nạp dữ liệu theo Batch (BGE-M3 nặng hơn nên dùng batch nhỏ hơn)
    batch_size = 64 # Giữ mức 64 an toàn cho VRAM
    total = len(documents)
    print(f"⏳ Bắt đầu nhúng (Embedding) {total} văn bản...")
    
    for i in range(0, total, batch_size):
        end_idx = min(i + batch_size, total)
        collection.add(
            documents=documents[i:end_idx],
            metadatas=metadatas[i:end_idx],
            ids=ids[i:end_idx]
        )
        print(f"  ➜ Hoàn thành đợt: [{end_idx}/{total}]")

    print("="*65)
    print(f"✅ XONG! Database chuẩn BGE-M3 (Siêu ngữ nghĩa) đã sẵn sàng tại {DB_DIR}")
    print("="*65)

if __name__ == "__main__":
    build_database()