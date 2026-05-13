# RAG Luật Việt Nam

Hệ thống hỏi-đáp pháp luật Việt Nam sử dụng kiến trúc **Retrieval-Augmented Generation (RAG)** với Hybrid Search (BM25 + Vector), HyDE, MMR, RRF và Reranking.

---

## Cấu trúc thư mục

```
project/
│
├── B1jsondata.py            # Bước 1 – Chuyển đổi .txt → JSON cây phân cấp
├── B2chunking.py            # Bước 2 – Chunking thông minh theo cấu trúc pháp lý
├── B3embedding.py           # Bước 3 – Embedding BAAI/bge-m3 → ChromaDB
├── B4ragengine.py           # Bước 4 – RAG Engine (BM25 + HyDE + Vector + Rerank)
├── B5app.py                 # Bước 5 – Giao diện Streamlit
├── RAGAS.py                 # Đánh giá pipeline bằng RAGAS metrics
├── requirements.txt         # Danh sách thư viện Python
├── README.md
│
├── Tools/                  # Công cụ hỗ trợ kiểm tra & thống kê
│   ├── checkdata.py         # Kiểm tra cấu trúc pháp lý trong file JSON
│   └── countchunk.py        # Thống kê số chunk và phân phối độ dài text
│
└──  DATA/                   # Dữ liệu (tạo ra trong quá trình chạy pipeline)
    │
    ├──  Thue/               # [INPUT] Văn bản pháp luật gốc (.txt)
    │   ├──  thongtu_120_2003.txt
    │   ├──  luat_thue_TNCN.txt
    │   └── ...                 # Các file .txt pháp luật khác
    │
    ├──  Outputjson/         # [B1 OUTPUT] JSON cây phân cấp pháp lý
    │   ├── thongtu_120_2003.json
    │   ├── thongtu_120_2003_part_1.json   # Tự động tách nếu > 50 items
    │   ├── luat_thue_TNCN.json
    │   └── ...
    │
    ├──  Outputchunking/     # [B2 OUTPUT] Chunks JSON có metadata đầy đủ
    │   ├── thongtu_120_2003_chunking.json
    │   ├── luat_thue_TNCN_chunking.json
    │   └── ...                 # Mỗi file chứa list các chunk {text, metadata}
    │
    ├── Chromadb1/          # [B3 OUTPUT] Vector Database (ChromaDB persistent)
    │   ├── a7c3d.../       # Segment files của ChromaDB (tự sinh)
    │   ├── chroma.sqlite3   # Index metadata
    │   └── ...
    │
    └── test_groundtruth.json  # [RAGAS INPUT] Bộ câu hỏi & đáp án chuẩn
```

> **Lưu ý:** Thư mục `DATA/` không có sẵn trong repo. Các thư mục con sẽ được tạo tự động khi chạy từng bước pipeline. Chỉ cần chuẩn bị thư mục `DATA/Thue/` chứa các file `.txt` pháp luật trước khi bắt đầu.

---

## Pipeline tổng quan

```
[.txt] ──B1──► [JSON cây] ──B2──► [Chunks JSON] ──B3──► [ChromaDB]
                                                              │
                                                         B4 RAG Engine
                                                      ┌───────────────┐
                                              Query ──► BM25 + HyDE   │
                                                      │ Vector Search  │
                                                      │ RRF Merge      │
                                                      │ MMR + Dedup    │
                                                      │ Rerank         │
                                                      │ LLM (Qwen2.5) ─►  Answer
                                                      └───────────────┘
                                                              │
                                                         B5 Streamlit UI
```

---

## Yêu cầu hệ thống

| Thành phần | Yêu cầu tối thiểu |
|---|---|
| Python | >= 3.10 |
| RAM | >= 16 GB |
| VRAM (GPU) | >= 6 GB (RTX 4050 trở lên) |
| Ollama | Cài sẵn, model `qwen2.5:7b` đã pull |
| OS | Windows 10/11 hoặc Linux |

---

## 🚀 Hướng dẫn cài đặt

### 1. Clone repo và tạo môi trường ảo

```bash
git clone <repo-url>
cd <repo-folder>

python -m venv venv
# Windows
venv\Scripts\activate
# Linux / macOS
source venv/bin/activate
```

### 2. Cài đặt dependencies

```bash
pip install -r requirements.txt
```

> **GPU (CUDA):** Thay thế dòng `torch` trong `requirements.txt` bằng lệnh cài đặt phù hợp từ https://pytorch.org/get-started/locally/ trước khi chạy lệnh trên.

### 3. Cài đặt Ollama và pull model

```bash
# Cài Ollama: https://ollama.com
ollama pull qwen2.5:7b
```

---

## Hướng dẫn sử dụng từng bước

### Bước 1 – Chuyển đổi TXT → JSON (`B1jsondata.py`)

Phân tích và chuyển các file văn bản pháp luật `.txt` thành cấu trúc JSON phân cấp (Phần → Chương → Mục → Điều → Khoản → Điểm).

```python
# Chỉnh sửa 2 đường dẫn trong __main__:
input_folder  = "D:/NCKH/TaskW5/DATA/Thue"        # Thư mục chứa file .txt
output_folder = "D:/NCKH/TaskW5/DATA/Outputjson"  # Thư mục lưu JSON

python B1jsondata.py
```

**Output:** Các file `.json` cấu trúc cây tương ứng.

---

### Bước 2 – Chunking (`B2chunking.py`)

Chia nhỏ cây JSON thành các chunk có ngữ cảnh đầy đủ, xử lý bảng Markdown, và đính kèm metadata pháp lý (phần, chương, mục, điều, khoản).

```python
# Chỉnh sửa 3 đường dẫn trong __main__:
input_folder1 = "D:/NCKH/TaskW5/DATA/Outputjson"      # JSON cây từ Bước 1
input_folder2 = "D:/NCKH/TaskW5/DATA/Thue"            # File .txt gốc (metadata)
output_folder = "D:/NCKH/TaskW5/DATA/Outputchunking"  # Thư mục lưu chunk

python B2chunking.py
```

**Output:** Các file `*_chunking.json` chứa danh sách chunk.

---

### Bước 3 – Embedding → ChromaDB (`B3embedding.py`)

Tính vector embedding bằng `BAAI/bge-m3` và nạp toàn bộ chunk vào ChromaDB.

```python
# Chỉnh sửa 2 đường dẫn trong __main__:
INPUT_CHUNK_FOLDER = "D:/NCKH/TaskW5/DATA/Outputchunking"
CHROMA_DB_DIR      = "D:/NCKH/TaskW5/DATA/Chromadb1"

python B3embedding.py
```

> Lần đầu chạy sẽ tải model `BAAI/bge-m3` (~2.5 GB) về máy.

---

### Bước 4 – RAG Engine (`B4ragengine.py`)

Chạy thử pipeline RAG trực tiếp từ terminal.

```python
# Chỉnh sửa db_directory trong file:
db_directory = "D:/NCKH/TaskW5/DATA/Chromadb1"

python B4ragengine.py
```

**Pipeline truy xuất:**
1. **BM25** – tìm kiếm từ khóa
2. **HyDE** – sinh câu trả lời giả để tăng chất lượng vector search
3. **Vector Search** – tìm kiếm ngữ nghĩa (query gốc + HyDE + BM25 context)
4. **RRF Merge** – hợp nhất kết quả từ nhiều nguồn
5. **Dedup + MMR** – loại trùng lặp, tăng độ đa dạng
6. **FlashRank Rerank** – xếp hạng lại bằng cross-encoder
7. **Qwen2.5 7B** – sinh câu trả lời

---

### Bước 5 – Giao diện Streamlit (`B5app.py`)

```bash
streamlit run B5app.py
```

Truy cập tại `http://localhost:8501`. Giao diện hỗ trợ:
- Chat hỏi đáp về pháp luật
- Hiển thị pipeline RAG từng bước
- Xem nguồn trích dẫn trực tiếp

---

## Đánh giá với RAGAS (`RAGAS.py`)

Đánh giá chất lượng hệ thống theo 4 metrics: **Faithfulness**, **Answer Correctness**, **Context Precision**, **Context Recall**.

```python
# Cấu hình trong file RAGAS.py:
MODE = "FULL"      # hoặc "TEST" để chạy nhanh
RUN_ENV = "LOCAL_GPU"  # hoặc "LOCAL_CPU"

# Đảm bảo file ground truth tồn tại:
# D:/NCKH/TaskW5/DATA/test_groundtruth.json

python RAGAS.py
```

**Định dạng file `test_groundtruth.json`:**
```json
[
  {
    "query": "Câu hỏi pháp luật?",
    "expected_answer": "Câu trả lời mong đợi.",
    "type": "loại_câu_hỏi"
  }
]
```

---

## Tools hỗ trợ (thư mục `Tools/`)

### `checkdata.py` – Kiểm tra cấu trúc JSON

Quét toàn bộ thư mục JSON và báo cáo file nào có/không có cấu trúc pháp lý.

```bash
python Tools/checkdata.py
# Chỉnh sửa biến json_folder bên trong file
```

### `countchunk.py` – Thống kê chunk

Thống kê số lượng chunk, hiển thị 50 chunk ngắn nhất và chunk dài nhất để kiểm tra chất lượng chunking.

```bash
python Tools/countchunk.py
# Chỉnh sửa biến target_folder bên trong file
```

---

## 🔧 Cấu hình nhanh

| Tham số | File | Mô tả |
|---|---|---|
| `model` | `B4ragengine.py` | LLM model Ollama (`qwen2.5:7b`) |
| `db_directory` | `B4ragengine.py` | Đường dẫn ChromaDB |
| `search_kwargs["k"]` | `B4ragengine.py` | Số vector docs trả về (mặc định 20) |
| `top_n` | `B4ragengine.py` | Số docs sau rerank (mặc định 10) |
| `GPU_BATCH_SIZE` | `B3embedding.py` | Batch size embedding (mặc định 16 cho GPU) |
| `MODE` | `RAGAS.py` | `"TEST"` hoặc `"FULL"` |

---

## Xử lý lỗi thường gặp

**`KMP_DUPLICATE_LIB_OK` error**
→ Đã xử lý tự động trong `B4ragengine.py`.

**ChromaDB rỗng khi khởi động BM25**
→ Chạy lại `B3embedding.py` để nạp dữ liệu trước.

**VRAM tràn khi embedding**
→ Giảm `GPU_BATCH_SIZE` trong `B3embedding.py` xuống còn `8` hoặc `4`.

**Ollama không phản hồi**
→ Đảm bảo Ollama đang chạy: `ollama serve` và model đã được pull: `ollama pull qwen2.5:7b`.
