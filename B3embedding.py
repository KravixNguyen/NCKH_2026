import os
import json
import chromadb
import torch 
from sentence_transformers import SentenceTransformer

# =========================================================
# Mở GPU
# =========================================================
if torch.cuda.is_available():
    torch.set_float32_matmul_precision('high')
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True

def sanitize_metadata(metadata):
    clean_metadata = {}
    for key, value in metadata.items():
        if value is None:
            clean_metadata[key] = "" 
        elif isinstance(value, (dict, list)):
            clean_metadata[key] = json.dumps(value, ensure_ascii=False)
        else:
            clean_metadata[key] = value
    return clean_metadata

def embed_data_to_chroma(input_chunk_folder, persist_directory, collection_name="legal_vn"):
    os.makedirs(persist_directory, exist_ok=True)
    client = chromadb.PersistentClient(path=persist_directory)
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Đang khởi tạo mô hình BAAI/bge-m3 trên thiết bị: {device.upper()}")
        
    # TỐI ƯU 1: Sử dụng FP32 gốc kết hợp TF32 để tối đa độ chính xác
    if device == "cuda":
        print("Đã bật chế độ TensorFloat-32 (TF32) tối ưu cho RTX 4050!")
        model = SentenceTransformer("BAAI/bge-m3", device=device)
    else:
        model = SentenceTransformer("BAAI/bge-m3", device=device)
        
    # TỐI ƯU 2: KHÓA CHỐNG TRÀN VRAM (Bắt buộc cho FP32 trên 6GB VRAM)
    model.max_seq_length = 1024 
    print(f"Đã khóa giới hạn max_seq_length = {model.max_seq_length} tokens để bảo vệ VRAM.")
    
    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"}
    )
    
    print(f"Đã kết nối ChromaDB tại: {persist_directory}")

    # Ghi vào ổ cứng 2000 chunk một lần để giảm thiểu bottleneck I/O
    MAX_BATCH_SIZE = 2000 
    
    batch_docs = []
    batch_metas = []
    batch_ids = []
    total_chunks_added = 0
    
    def process_batch():
        nonlocal total_chunks_added
        if not batch_docs:
            return
            
        print(f"Đang Embedding {len(batch_docs)} chunks...")
        
        # TỐI ƯU 3: Hạ Batch Size xuống để nhường VRAM cho mô hình FP32
        GPU_BATCH_SIZE = 16 if device == "cuda" else 8
        
        embeddings = model.encode(batch_docs, batch_size=GPU_BATCH_SIZE, show_progress_bar=True,normalize_embeddings=True).tolist()
        
        collection.add(
            documents=batch_docs,
            embeddings=embeddings, 
            metadatas=batch_metas,
            ids=batch_ids
        )
        total_chunks_added += len(batch_docs)
        print(f"Đã nạp thành công {total_chunks_added} chunks vào DB.")
        
        batch_docs.clear()
        batch_metas.clear()
        batch_ids.clear()

    for root, dirs, files in os.walk(input_chunk_folder):
        for filename in files:
            if filename.lower().endswith("_chunking.json"):
                file_path = os.path.join(root, filename)
                
                with open(file_path, "r", encoding="utf-8") as f:
                    try:
                        chunks_data = json.load(f)
                    except Exception as e:
                        print(f"Lỗi đọc JSON {filename}: {e}")
                        continue
                
                if not chunks_data:
                    continue

                for idx, chunk in enumerate(chunks_data):
                    text = chunk.get("text", "").strip()
                    if not text:
                        continue
                        
                    raw_meta = chunk.get("metadata", {})
                    clean_meta = sanitize_metadata(raw_meta)
                    chunk_id = f"{os.path.splitext(filename)[0]}_chunk_{idx}"
                    
                    batch_docs.append(text)
                    batch_metas.append(clean_meta)
                    batch_ids.append(chunk_id)
                    
                    if len(batch_docs) >= MAX_BATCH_SIZE:
                        process_batch()

    if len(batch_docs) > 0:
        process_batch()

    print("="*50)
    print(f"HOÀN TẤT! Đã nạp tổng cộng {total_chunks_added} chunks vào ChromaDB.")
    print("="*50)

if __name__ == "__main__":
    INPUT_CHUNK_FOLDER = "D:/NCKH/TaskW5/DATA/Outputchunking"
    
    # Đích đến của Vector Database
    CHROMA_DB_DIR = "D:/NCKH/TaskW5/DATA/Chromadb1"
    
    embed_data_to_chroma(INPUT_CHUNK_FOLDER, CHROMA_DB_DIR)