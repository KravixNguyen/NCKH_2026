# RAG Legal Form Retrieval System

Hệ thống RAG (Retrieval-Augmented Generation) chuyên biệt để **tìm kiếm và truy vấn biểu mẫu hành chính pháp lý tiếng Việt**. Pipeline tự động đi từ thu thập dữ liệu thô → bóc tách biểu mẫu → xây dựng vector database → truy vấn ngữ nghĩa kết hợp BM25 + Cross-Encoder Reranking.

---

## Kiến trúc tổng quan

```
[Thu thập / Chuyển đổi]   [Bóc tách & Làm giàu]   [Lập chỉ mục]   [Truy vấn]
  ngoaile.py                 parsetest2_1.py          embed.py        querytoans.py
  convertdoctopdf.py    →    parsetest2_1add.py   →   insertdata.py
  parsetable.py              (Ollama gemma2:9b)        (ChromaDB)      (BGE-M3 + BM25
                                                                         + CrossEncoder)
```

---

## Cấu trúc thư mục

```
project/
│
├── 📄 parsetest2_1.py          # [BƯỚC 1] Bóc tách biểu mẫu từ PDF (AI + Regex)
├── 📄 parsetest2_1add.py       # [BƯỚC 2] Phân loại lĩnh vực (domain) bằng Ollama
├── 📄 embed.py                 # [BƯỚC 3] Nhúng (embed) và xây dựng ChromaDB
├── 📄 insertdata.py            # [BƯỚC 4] Vá/bổ sung trường `usage` vào ChromaDB
├── 📄 querytoans.py            # [BƯỚC 5] Engine tìm kiếm RAG Fusion V5.2
│
├── 📄 convertdoctopdf.py       # [Tiện ích] Batch chuyển đổi .docx → .pdf (Windows)
├── 📄 ngoaile.py               # [Tiện ích] Crawl văn bản pháp luật từ vbpl.vn
├── 📄 parsetable.py            # [Tiện ích] Trích xuất bảng từ PDF/DOCX → JSONL
│
├── 📄 requirements.txt
├── 📄 README.md
│
├── 📁 data/
│   ├── 📁 input/               # Đặt file PDF/DOCX nguồn vào đây
│   │   └── *.pdf / *.docx
│   │
│   └── 📁 output/
│       ├── 📁 Form2.1/         # Output chính của parsetest2_1.py
│       │   ├── 📁 BieuMau/     # Các file PDF biểu mẫu đã tách + .json metadata
│       │   ├── 📁 PhuLuc/      # Các file PDF phụ lục đã tách + .json metadata
│       │   ├── 📁 ChromaDB/    # Vector database (ChromaDB persistent)
│       │   │   └── bm25_fusion_v5_2.pkl    # BM25 index cache
│       │   ├── metadata_bieu_mau.json      # Metadata gốc sau bóc tách
│       │   ├── metadata_bieu_mau_updated.json  # Metadata đã có domain
│       │   └── titles_extracted.txt
│       │
│       └── 📁 PDF/             # Output của convertdoctopdf.py
│
└── 📁 testcase/
    └── testcase.txt            # File kiểm thử cho querytoans.py
```

---

## Yêu cầu hệ thống

| Thành phần | Yêu cầu tối thiểu |
|---|---|
| Python | 3.10+ |
| RAM | 16 GB (32 GB khuyến nghị) |
| GPU VRAM | 6 GB (RTX 3060+), tốt nhất RTX 4050+ |
| OS | Windows 10/11 (một số tính năng), Linux |
| Ollama | gemma2:9b đã pull sẵn |
| wkhtmltopdf | Cài ngoài Python (cho `ngoaile.py`) |

---

## Cài đặt

### 1. Cài Python dependencies

```bash
pip install -r requirements.txt
```

Cài PyTorch với CUDA (GPU RTX 40xx / CUDA 12.1):
```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
```

### 2. Cài Ollama và pull model

```bash
# Cài Ollama: https://ollama.com/
ollama pull gemma2:9b
```

### 3. Cài wkhtmltopdf (chỉ cần cho `ngoaile.py`)

- **Windows:** Tải tại https://wkhtmltopdf.org/downloads.html
- **Ubuntu:** `sudo apt-get install wkhtmltopdf`

---

## Hướng dẫn sử dụng

### Bước 1 — Bóc tách biểu mẫu từ PDF

Cấu hình `INPUT_DIR` và `OUTPUT_DIR` trong file, sau đó chạy:

```bash
python parsetest2_1.py
```

Script sẽ:
- Tự động tìm ranh giới biểu mẫu (Mẫu số, Phụ lục) bằng regex và PageSignals
- Gọi Ollama (`gemma2:9b`) để đọc tiêu đề, usage, keywords
- Fallback sang regex cơ học nếu AI lỗi
- Xuất từng biểu mẫu thành file PDF riêng + file JSON metadata
- Tổng hợp toàn bộ vào `metadata_bieu_mau.json`

### Bước 2 — Phân loại lĩnh vực (domain)

```bash
python parsetest2_1add.py
```

Đọc `metadata_bieu_mau.json`, gọi Ollama để tự động gán tên lĩnh vực (VD: "Y tế", "Nông nghiệp"), lưu ra `metadata_bieu_mau_updated.json`.

### Bước 3 — Xây dựng Vector Database

```bash
python embed.py
```

Nhúng toàn bộ metadata với model `BAAI/bge-m3` (1024 dimensions) vào ChromaDB. **Lưu ý:** Cần xóa ChromaDB cũ nếu muốn rebuild.

### Bước 4 — Vá trường `usage` vào ChromaDB (nếu cần)

```bash
python insertdata.py
```

Chỉ cập nhật metadata, không rebuild embedding. Dùng khi đã có DB cũ nhưng thiếu trường `usage`.

### Bước 5 — Chạy kiểm thử RAG Engine

Cấu hình `DB_PATH` và `TESTCASE_PATH` trong `querytoans.py`, sau đó:

```bash
python querytoans.py
```

Kết quả in ra độ chính xác TOP-1 và TOP-5 trên bộ testcase.

---

## Sử dụng các tiện ích

### Chuyển đổi hàng loạt DOCX → PDF (Windows)

```bash
python convertdoctopdf.py
```

Cấu hình `INPUT_DIR` và `OUTPUT_DIR`. Script xử lý từng file trong subprocess riêng với timeout 40s để tránh treo.

### Crawl văn bản từ vbpl.vn

```bash
python ngoaile.py
```

Chỉnh `url_test` và `thu_muc_luu` trong file. Script crawl HTML, tách biểu mẫu thành PDF riêng và xuất JSON chunking cho RAG.

### Trích xuất bảng từ PDF/DOCX

```bash
python parsetable.py
```

Cấu hình `DATA_DIR` và `OUTPUT_DIR`. Xuất file `extracted_database.jsonl` với cấu trúc parent-child chunk.

---

## Kiến trúc RAG Fusion V5.2

```
Query Input
    │
    ▼
[Query Expansion]           # Từ đồng nghĩa, từ lóng → chuẩn pháp lý
    │
    ├──► [BGE-M3 Semantic Search]   → top-75 candidates
    │
    └──► [BM25 + ViTokenizer]       → top-75 candidates
              │
              ▼
        [Weighted RRF Fusion]       # Trọng số: Semantic 1.0, BM25 1.2
              │
              ▼
        [BGE Reranker v2-m3]        # Cross-Encoder reranking top-50
              │
              ▼
        [Post-Score Boost]          # Khớp form_number (+5.0), title (+3.0)
              │
              ▼
        [Deduplication]             # Loại bỏ trùng theo (form_number, form_title)
              │
              ▼
        Top-K Results + Confidence
```

### Lexicon Patch (xử lý từ lóng)

| Từ lóng người dùng | Mở rộng thành |
|---|---|
| phôi, phôi bằng | mẫu, giấy chứng nhận, quyết định |
| bằng | giấy chứng nhận, quyết định, văn bằng |
| chuẩn gmp | gmp, thực hành tốt sản xuất |
| hết hạn, sắp hết hạn | gia hạn |
| bị mất, mất giấy | cấp lại |

---

## Định dạng dữ liệu

### `metadata_bieu_mau_updated.json`

```json
[
  {
    "unique_id": "ND108-M01TACN-1",
    "source_pdf_filename": "NghiDinh108.pdf",
    "form_number": "Mẫu số 01.TACN",
    "form_title": "ĐƠN ĐỀ NGHỊ CẤP GIẤY CHỨNG NHẬN ĐỦ ĐIỀU KIỆN SẢN XUẤT THỨC ĂN CHĂN NUÔI",
    "usage": "Dùng cho tổ chức, cá nhân đề nghị cấp giấy chứng nhận sản xuất TACN.",
    "keywords": ["đơn xin", "giấy phép", "thức ăn chăn nuôi", "gmp", "chứng nhận"],
    "domain": "Nông nghiệp",
    "text": "Mẫu số 01.TACN là 'ĐƠN ĐỀ NGHỊ...' (trích từ NghiDinh108.pdf). ...",
    "start_page": 5,
    "end_page": 7
  }
]
```

### Testcase format (`testcase.txt`)

```
{ "q": "Tôi muốn xin giấy phép sản xuất thức ăn chăn nuôi", "ans": "Mẫu số 01.TACN - ĐƠN ĐỀ NGHỊ CẤP GIẤY CHỨNG NHẬN" }
{ "q": "Mẫu biên bản kiểm tra điều kiện vệ sinh thú y", "ans": "Mẫu số 05.TY - BIÊN BẢN KIỂM TRA" }
```

---

## Kết quả benchmark

| Metric | Kết quả |
|---|---|
| TOP-1 Accuracy | ~85–90% (tuỳ dataset) |
| TOP-5 Accuracy | ~95%+ |
| Latency / query | ~1–3s (GPU) |
| Mô hình embedding | BAAI/bge-m3 (1024 dim) |
| Mô hình reranking | BAAI/bge-reranker-v2-m3 |

---

## Lưu ý quan trọng

- `docx2pdf` và `pywin32` **chỉ chạy trên Windows** với Microsoft Word đã cài đặt.
- Ollama cần chạy nền trước khi gọi `parsetest2_1.py`, `parsetest2_1add.py`: `ollama serve`
- Lần đầu chạy `embed.py` sẽ tải model `BAAI/bge-m3` (~2.2 GB) về máy.
- BM25 index được cache tại `ChromaDB/bm25_fusion_v5_2.pkl`; xóa file này để rebuild.
- Để bật OCR fallback: đặt `ENABLE_OCR_FALLBACK = True` và cài `pytesseract` + Tesseract OCR với gói ngôn ngữ tiếng Việt (`vie`).
