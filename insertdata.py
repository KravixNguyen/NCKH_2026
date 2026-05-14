"""
patch_usage_to_chromadb.py — UPSERT `usage` VÀO CHROMADB METADATA
===================================================================
Mục đích:
    Đọc metadata_bieu_mau.json → tìm từng document trong ChromaDB
    bằng text field → upsert thêm trường `usage` vào metadata.

    KHÔNG rebuild embedding, KHÔNG thay đổi vector, KHÔNG mất thời gian.
    Toàn bộ 207 bản ghi xử lý trong vài giây.

Cách dùng:
    1. Chỉnh CHROMADB_PATH và METADATA_JSON_PATH bên dưới
    2. python patch_usage_to_chromadb.py

Sau khi chạy:
    - Mỗi document trong ChromaDB sẽ có thêm metadata["usage"]
    - _build_pair_text() trong querytoans.py có thể đọc trực tiếp
      qua candidate["usage"] mà không cần cache ngoài
"""

import os
import re
import json
import logging

import chromadb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ==============================================================================
# CẤU HÌNH — chỉnh 2 đường dẫn này
# ==============================================================================
CHROMADB_PATH      = r"D:\NCKH\TaskW8\Form2.1\ChromaDB"
METADATA_JSON_PATH = r"D:\NCKH\TaskW8\Form2.1\metadata_bieu_mau.json"
# ==============================================================================


def normalize(text: str) -> str:
    """Chuẩn hoá để so sánh: lowercase, bỏ khoảng trắng thừa."""
    return re.sub(r'\s+', ' ', text.strip().lower())


def load_usage_map(json_path: str) -> dict:
    """
    Xây dict:  normalize(text) → usage
    Key là normalize(record["text"]) — trùng chính xác với document ChromaDB lưu.
    """
    with open(json_path, "r", encoding="utf-8") as f:
        records = json.load(f)

    usage_map = {}
    for rec in records:
        text  = rec.get("text", "").strip()
        usage = rec.get("usage", "").strip()
        if text:
            key = normalize(text)
            # Nếu trùng key, giữ usage dài hơn
            if key not in usage_map or len(usage) > len(usage_map[key]):
                usage_map[key] = usage

    logger.info(f"📋 Đọc JSON xong: {len(usage_map)} usage entries")
    return usage_map


def patch_chromadb(chroma_path: str, usage_map: dict):
    """
    Với mỗi document trong ChromaDB:
      1. Lấy normalized document text làm key
      2. Tra usage_map
      3. Nếu tìm thấy và metadata chưa có usage → upsert
    """
    client = chromadb.PersistentClient(path=chroma_path)
    colls  = client.list_collections()
    if not colls:
        logger.error("❌ ChromaDB trống, không có collection nào!")
        return

    collection = client.get_collection(name=colls[0].name)
    total_docs = collection.count()
    logger.info(f"✅ Collection: '{colls[0].name}' — {total_docs} documents")

    # Lấy toàn bộ documents + metadatas + ids (không cần embeddings)
    all_data  = collection.get(include=["documents", "metadatas"])
    doc_ids   = all_data["ids"]
    documents = all_data["documents"]
    metadatas = all_data["metadatas"]

    # ----------------------------------------------------------------
    # Phân loại: cần patch / đã có / không match
    # ----------------------------------------------------------------
    to_update_ids   = []
    to_update_metas = []
    already_has     = 0
    not_found       = []

    for doc_id, doc, meta in zip(doc_ids, documents, metadatas):
        meta = meta or {}

        # Bỏ qua nếu đã có usage hợp lệ
        if meta.get("usage", "").strip():
            already_has += 1
            continue

        key   = normalize(doc)
        usage = usage_map.get(key, "")

        if usage:
            new_meta = {**meta, "usage": usage}
            to_update_ids.append(doc_id)
            to_update_metas.append(new_meta)
        else:
            not_found.append((doc_id, doc[:80]))

    logger.info(f"📊 Thống kê:")
    logger.info(f"   - Đã có usage sẵn   : {already_has}")
    logger.info(f"   - Cần upsert         : {len(to_update_ids)}")
    logger.info(f"   - Không match JSON   : {len(not_found)}")

    if not_found:
        logger.warning("⚠️  Các document KHÔNG tìm được usage (kiểm tra lại JSON):")
        for doc_id, snippet in not_found:
            logger.warning(f"   [{doc_id}] {snippet}...")

    if not to_update_ids:
        logger.info("✅ Không có gì cần cập nhật.")
        return

    # ----------------------------------------------------------------
    # UPDATE theo batch — CHỈ cập nhật metadata, KHÔNG đụng embedding
    # Dùng collection.update() thay vì upsert() để tuyệt đối không
    # trigger re-embedding (upsert không truyền embeddings vẫn có thể
    # re-embed tuỳ version ChromaDB)
    # ----------------------------------------------------------------
    BATCH_SIZE = 50
    total_batches = (len(to_update_ids) + BATCH_SIZE - 1) // BATCH_SIZE
    updated = 0

    for i in range(total_batches):
        batch_ids   = to_update_ids[i * BATCH_SIZE : (i + 1) * BATCH_SIZE]
        batch_metas = to_update_metas[i * BATCH_SIZE : (i + 1) * BATCH_SIZE]

        # update() chỉ ghi đè metadata — vector và document text giữ nguyên
        collection.update(
            ids       = batch_ids,
            metadatas = batch_metas,
        )
        updated += len(batch_ids)
        logger.info(f"   Batch {i+1}/{total_batches}: update {len(batch_ids)} docs ({updated}/{len(to_update_ids)})")

    logger.info(f"🎉 Hoàn tất! Đã upsert usage cho {updated} documents.")


def verify(chroma_path: str, sample_n: int = 3):
    """Xác minh nhanh: in thử metadata của vài document sau khi patch."""
    client     = chromadb.PersistentClient(path=chroma_path)
    colls      = client.list_collections()
    collection = client.get_collection(name=colls[0].name)

    all_data  = collection.get(include=["documents", "metadatas"])
    has_usage = [(d, m) for d, m in zip(all_data["documents"], all_data["metadatas"])
                 if m and m.get("usage", "").strip()]

    print(f"\n{'='*70}")
    print(f"✅ XÁC MINH: {len(has_usage)}/{collection.count()} documents có usage")
    print(f"{'='*70}")
    for doc, meta in has_usage[:sample_n]:
        print(f"\n  form_number : {meta.get('form_number','N/A')}")
        print(f"  form_title  : {meta.get('form_title','N/A')[:60]}")
        print(f"  usage       : {meta.get('usage','')[:100]}...")


# ==============================================================================
# MAIN
# ==============================================================================
if __name__ == "__main__":
    if not os.path.exists(METADATA_JSON_PATH):
        logger.error(f"❌ Không tìm thấy: {METADATA_JSON_PATH}")
        exit(1)
    if not os.path.exists(CHROMADB_PATH):
        logger.error(f"❌ Không tìm thấy ChromaDB: {CHROMADB_PATH}")
        exit(1)

    usage_map = load_usage_map(METADATA_JSON_PATH)
    patch_chromadb(CHROMADB_PATH, usage_map)
    verify(CHROMADB_PATH)

    print("\n" + "="*70)
    print("BƯỚC TIẾP THEO: Sửa querytoans.py theo hướng dẫn bên dưới")
    print("="*70)


# ==============================================================================
# HƯỚNG DẪN TÍCH HỢP VÀO querytoans.py (3 chỗ sửa)
# ==============================================================================
"""
─────────────────────────────────────────────────────────────────────────────
[SỬA 1] Trong __init__, chỗ build candidates của doc_dict — thêm "usage":
─────────────────────────────────────────────────────────────────────────────

    self.doc_dict = {
        doc_id: {"doc": doc, "meta": meta}
        for doc_id, doc, meta in zip(self.doc_ids, self.documents, self.metadatas)
    }
    # KHÔNG cần sửa gì ở đây — usage đã nằm trong meta sau khi patch


─────────────────────────────────────────────────────────────────────────────
[SỬA 2] Trong search(), chỗ build candidates list — thêm key "usage":
─────────────────────────────────────────────────────────────────────────────

    candidates.append({
        "id":       doc_id,
        "number":   str(meta.get("form_number") or meta.get("number") or "N/A"),
        "title":    str(meta.get("form_title")  or meta.get("title")  or "N/A"),
        "keywords": str(meta.get("keywords") or ""),
        "usage":    str(meta.get("usage") or ""),   # ← THÊM DÒNG NÀY
        "content":  item["doc"],
    })


─────────────────────────────────────────────────────────────────────────────
[SỬA 3] Trong _build_pair_text() — thêm usage vào pair text:
─────────────────────────────────────────────────────────────────────────────

    def _build_pair_text(self, candidate: dict) -> str:
        content   = candidate['content']
        head      = content[:150].replace('\\n', ' ')
        mid_start = len(content) // 3
        mid       = content[mid_start: mid_start + 100].replace('\\n', ' ')
        usage     = candidate.get('usage', '')[:200].replace('\\n', ' ')  # ← THÊM

        return (
            f"Số hiệu: {candidate['number']}. "
            f"Tên biểu mẫu: {candidate['title']}. "
            f"Tên biểu mẫu: {candidate['title']}. "
            f"Mục đích sử dụng: {usage}. "                                 # ← THÊM
            f"Từ khóa: {candidate['keywords']}. "
            f"Nội dung: {head} ... {mid}"
        )
"""
