"""
rag_fusion_v5_2.py  —  RAG Engine V5.2 (BẢN CHỐT HẠ - LEXICON OPTIMIZED)
=============================================================================
Phiên bản V5.2: 
- Loại bỏ LLM trung gian (Ollama) do thực nghiệm cho thấy gây nhiễu (Hallucination) và tăng độ trễ.
- Tích hợp Bộ từ điển chuyên ngành (Lexicon Patch) để xử lý triệt để từ lóng (phôi, bằng, sổ đỏ...).
- Sửa lỗi Evaluator (Script chấm điểm) không còn cắt nhầm số hiệu phức tạp (VD: Phụ lục VI - Mẫu 13).
"""
from __future__ import annotations

import os
import re
import pickle
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from collections import defaultdict

import numpy as np
import torch
import chromadb
from chromadb.utils import embedding_functions
from rank_bm25 import BM25Okapi
from pyvi import ViTokenizer
from sentence_transformers import CrossEncoder

os.environ["TOKENIZERS_PARALLELISM"] = "false"
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# =============================================================================
# 1. DATA MODEL 
# =============================================================================
@dataclass
class FormDoc:
    doc_id:      str = ""
    form_number: str = ""
    form_title:  str = ""
    usage:       str = ""
    source_pdf:  str = ""
    keywords:    str = ""
    domain:      str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id":          self.doc_id,
            "form_number": self.form_number,
            "form_title":  self.form_title,
            "usage":       self.usage,
            "source_pdf":  self.source_pdf,
            "keywords":    self.keywords,
            "domain":      self.domain,
        }

# =============================================================================
# 2. QUERY EXPANSION & LEXICON PATCH (GIẢI QUYẾT TỪ LÓNG)
# =============================================================================
_ACTION_SYNONYM = {
    "xin phép": ["đề nghị", "đăng ký"],
    "xin cấp": ["đề nghị cấp", "đăng ký cấp"],
    "làm đơn": ["đơn đề nghị"],
    "nộp hồ sơ": ["đơn đề nghị", "đăng ký"],
    "kiểm tra": ["đánh giá", "thẩm định", "biên bản"],
    "bị mất": ["cấp lại"],
    "mất giấy": ["cấp lại"],
    "bị hỏng": ["cấp lại"],
    "bị rách": ["cấp lại"],
    "hết hạn": ["gia hạn"],
    "sắp hết hạn": ["gia hạn"],
}

_DOC_TYPE_SYNONYM = {
    "giấy phép": ["giấy chứng nhận", "chứng chỉ", "quyết định"],
    "chứng nhận": ["giấy chứng nhận", "công nhận", "bằng"],
    "chứng chỉ": ["giấy chứng nhận", "bằng"],
    "tài liệu mô tả": ["bản thuyết minh"],
    
    # --- BẢN VÁ TỪ LÓNG (LEXICON PATCH) ---
    # Ép các từ lóng dân dã về đúng chuẩn văn bản pháp luật để BM25 và Vector quét chuẩn
    "phôi": ["mẫu", "giấy chứng nhận", "quyết định"],
    "phôi bằng": ["mẫu", "giấy chứng nhận", "quyết định"],
    "bằng": ["giấy chứng nhận", "quyết định", "văn bằng"],
    "chuẩn gmp": ["gmp", "thực hành tốt sản xuất"],
}

def expand_query(query: str) -> str:
    q_lower = query.lower()
    extras = []
    for trigger, expansions in {**_ACTION_SYNONYM, **_DOC_TYPE_SYNONYM}.items():
        if trigger in q_lower:
            for term in expansions:
                if term.lower() not in q_lower:
                    extras.append(term)
    return query + " " + " ".join(extras) if extras else query

def extract_form_hint(query: str) -> Optional[str]:
    match = re.search(r"(mẫu\s*(?:số\s*)?[\w./-]+|phụ\s*lục\s*[\w./-]+)", query, re.IGNORECASE)
    return match.group(0).strip().lower() if match else None

# =============================================================================
# 3. WEIGHTED RRF
# =============================================================================
def weighted_rrf(ranked_lists: List[List[Tuple[Any, float]]], weights: List[float], k: int = 60) -> List[Tuple[Any, float]]:
    scores: Dict[Any, float] = defaultdict(float)
    for ranked, w in zip(ranked_lists, weights):
        for rank, (idx, _) in enumerate(ranked):
            scores[idx] += w / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: -x[1])

# =============================================================================
# 4. MAIN RETRIEVER CLASS
# =============================================================================
class FusionRetriever:
    def __init__(self, db_path: str, bm25_cache_suffix: str = "fusion_v5_2"):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info(f"Thiết bị: {self.device.upper()}")

        self.emb_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="BAAI/bge-m3", device=self.device)
        client = chromadb.PersistentClient(path=db_path)
        colls  = client.list_collections()
        if not colls: raise ValueError("ChromaDB trống!")
        self.collection = client.get_collection(name=colls[0].name, embedding_function=self.emb_fn)
        
        self.docs, self.doc_id_to_idx = self._load_docs()
        logger.info(f"Đã tải {len(self.docs)} FormDoc")

        cache_path = os.path.join(db_path, f"bm25_{bm25_cache_suffix}.pkl")
        self.bm25 = self._build_or_load_bm25(cache_path)

        model_kwargs = {"torch_dtype": torch.float16} if self.device == "cuda" else {}
        self.reranker = CrossEncoder("BAAI/bge-reranker-v2-m3", device=self.device, model_kwargs=model_kwargs, automodel_args={"use_safetensors": True})

    def _load_docs(self) -> Tuple[List[FormDoc], Dict[str, int]]:
        all_data = self.collection.get(include=["documents", "metadatas"])
        docs, idx_map = [], {}
        for i, (doc_id, meta) in enumerate(zip(all_data["ids"], all_data["metadatas"])):
            meta = meta or {}
            
            raw_kws = meta.get("keywords", "")
            kw_str = ", ".join(raw_kws) if isinstance(raw_kws, list) else str(raw_kws)

            d = FormDoc(
                doc_id      = doc_id,
                form_number = str(meta.get("form_number", "")).strip(),
                form_title  = str(meta.get("form_title",  "")).strip(),
                usage       = str(meta.get("usage",       "")).strip(),
                source_pdf  = str(meta.get("source_pdf_filename", "")).strip(),
                keywords    = kw_str.strip(),
                domain      = str(meta.get("domain", "")).strip(),
            )
            docs.append(d)
            idx_map[doc_id] = i
        return docs, idx_map

    def _build_or_load_bm25(self, cache_path: str):
        n = self.collection.count()
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "rb") as f:
                    cache = pickle.load(f)
                if cache.get("doc_count") == n:
                    return cache["bm25_model"]
            except: pass
        
        logger.info("Xây dựng BM25 corpus...")
        corpus = []
        for d in self.docs:
            combined = f"{d.domain} {d.form_title} {d.usage} {d.keywords} {d.form_number}".lower()
            corpus.append(ViTokenizer.tokenize(combined).split())
        bm25_model = BM25Okapi(corpus)
        with open(cache_path, "wb") as f:
            pickle.dump({"bm25_model": bm25_model, "doc_count": n}, f)
        return bm25_model

    def _build_pair_text(self, d: FormDoc) -> str:
        return f"Lĩnh vực: {d.domain}. Số hiệu: {d.form_number}. Tiêu đề: {d.form_title}. Mục đích sử dụng: {d.usage}. Từ khóa: {d.keywords}"

    def search(self, query: str, top_k: int = 5, retrieve_k: int = 75) -> Tuple[List[Dict[str, Any]], str]:
        form_hint = extract_form_hint(query)
        expanded  = expand_query(query)
        q_lower   = expanded.lower()

        # 1. RETRIEVAL (BGE-M3 + BM25)
        sem_results = self.collection.query(query_texts=[expanded], n_results=retrieve_k)
        sem_ids     = sem_results["ids"][0] if sem_results.get("ids") else []
        sem_ranked  = [(self.doc_id_to_idx[did], 0.0) for did in sem_ids if did in self.doc_id_to_idx]

        tokenized_q  = ViTokenizer.tokenize(q_lower).split()
        bm25_scores  = self.bm25.get_scores(tokenized_q)
        top_bm25_idx = np.argsort(bm25_scores)[::-1][:retrieve_k]
        bm25_ranked  = [(int(i), float(bm25_scores[i])) for i in top_bm25_idx if bm25_scores[i] > 0]

        # 2. FUSION RRF
        fused = weighted_rrf([sem_ranked, bm25_ranked], weights=[1.0, 1.2])
        
        candidates = [self.docs[idx] for idx, _ in fused[:50]]
        if not candidates: return [], "LOW"

        # 3. CROSS-ENCODER 
        pairs  = [[query, self._build_pair_text(c)] for c in candidates]
        scores = self.reranker.predict(pairs, show_progress_bar=False)

        # 4. POST-SCORE & DEDUPLICATION
        result_dicts = []
        for d, raw_score in zip(candidates, scores):
            fs = float(raw_score)
            num_lower = d.form_number.lower()
            title_lower = d.form_title.lower()

            if form_hint and form_hint in num_lower:
                fs += 5.0 
            if title_lower in q_lower:
                fs += 3.0

            result_dicts.append({**d.to_dict(), "final_score": fs, "source_pdf": d.source_pdf})

        result_dicts.sort(key=lambda x: -x["final_score"])

        seen, unique = set(), []
        for r in result_dicts:
            f_num = r["form_number"].strip().lower()
            title = r["form_title"].strip().lower()
            key = f"{f_num} | {title}" 
            if key not in seen:
                seen.add(key)
                unique.append(r)

        top = unique[:top_k]
        conf = "HIGH" if (len(top) >= 2 and (top[0]["final_score"] - top[1]["final_score"]) > 1.0) else "MEDIUM"
        return top, conf

# =============================================================================
# 10. CHẠY KIỂM THỬ 
# =============================================================================
def is_number_matched(exp_num: str, ai_num: str) -> bool:
    if exp_num == ai_num: return True
    if exp_num in ai_num and len(exp_num) >= 6: 
        pattern = re.escape(exp_num) + r'(?!\d)'
        return bool(re.search(pattern, ai_num))
    return False

def is_title_matched(exp_title: str, ai_title: str) -> bool:
    if not exp_title: return True
    exp_words = set(re.sub(r'[^\w\s]', '', exp_title).split())
    ai_words = set(re.sub(r'[^\w\s]', '', ai_title).split())
    overlap = len(exp_words & ai_words)
    return overlap >= 3 or (overlap / max(len(exp_words), 1) >= 0.4)

if __name__ == "__main__":
    import sys

    DB_PATH = r"D:\NCKH\TaskW8\Form2.1\ChromaDB1"
    TESTCASE_PATH = r"D:\NCKH\TaskW8\Form2.1\testcase.txt"

    if not os.path.exists(DB_PATH):
        print(f"❌ Không tìm thấy ChromaDB: {DB_PATH}")
        sys.exit(1)

    retriever = FusionRetriever(DB_PATH)
    test_data = []

    try:
        with open(TESTCASE_PATH, "r", encoding="utf-8") as f:
            content = f.read()
            matches = re.findall(r'\{\s*"q"\s*:\s*"(.*?)"\s*,\s*"ans"\s*:\s*"(.*?)"\s*\}', content, re.DOTALL)
            for q, ans in matches:
                test_data.append({"q": re.sub(r'\s+', ' ', q).strip(), "ans": re.sub(r'\s+', ' ', ans).strip()})
        print(f"✅ Đã tải thành công {len(test_data)} câu hỏi.")
    except Exception as e:
        print(f"❌ Lỗi đọc testcase: {e}"); sys.exit(1)

    if not test_data: sys.exit(1)

    print("=" * 80)
    print("🚀 KIỂM THỬ RAG FUSION V5.2 (TỐI ƯU HÓA TỪ ĐIỂN - LOẠI BỎ ẢO GIÁC)")
    print("=" * 80)
    
    correct_top1, correct_top5 = 0, 0
    
    for i, item in enumerate(test_data, 1):
        t0 = time.perf_counter()
        results, conf = retriever.search(item["q"], top_k=5)
        elapsed = time.perf_counter() - t0

        expected_raw = item["ans"].lower().strip()
        
        # Cập nhật thuật toán bóc tách Testcase để không đánh trượt oan (Fix Case 77)
        if " - " in expected_raw: 
            exp_num, exp_title = expected_raw.split(" - ", 1)
        elif "-" in expected_raw and "mẫu" not in expected_raw.split("-")[1]: 
            exp_num, exp_title = expected_raw.split("-", 1)
        else: 
            exp_num, exp_title = expected_raw, ""

        rank_found = -1 
        if results:
            for idx, r in enumerate(results):
                ai_num   = r["form_number"].lower().strip()
                ai_title = r["form_title"].lower().strip()
                
                # Sửa Logic: Thử khớp toàn bộ chuỗi đáp án nguyên bản trước
                if is_number_matched(expected_raw, ai_num) or \
                   (is_number_matched(exp_num.strip(), ai_num) and is_title_matched(exp_title.strip(), ai_title)):
                    rank_found = idx + 1
                    break
        
        is_top1 = (rank_found == 1)
        is_top5 = (rank_found > 0)
        
        if is_top1: correct_top1 += 1
        if is_top5: correct_top5 += 1

        conf_tag = {"HIGH": "🟢", "MEDIUM": "🟡", "LOW": "🔴"}.get(conf, "")
        status = "✅ [TOP 1]" if is_top1 else (f"⚠️ [TOP {rank_found}]" if is_top5 else "❌ [FAIL ]")

        print(f"{status} [{i:02d}] {conf_tag} ({elapsed:.2f}s)  {item['q'][:65]}...")
        
        if not is_top1:
            print(f"       Kỳ vọng : {item['ans']}")
            for j, r in enumerate(results):
                match_marker = "⭐" if (j + 1) == rank_found else "  "
                print(f"       {match_marker} Top {j+1} : {r['form_number']:15s} | {r['form_title'][:55]}")

    total = len(test_data)
    print("=" * 80)
    print(f"📊 KẾT QUẢ TỔNG QUAN V5.2 ({total} câu hỏi):")
    print(f"   - Độ chính xác TOP 1: {correct_top1}/{total} ({correct_top1 / total * 100:.1f}%)")
    print(f"   - Độ chính xác TOP 5: {correct_top5}/{total} ({correct_top5 / total * 100:.1f}%)")
    print(f"   - Hoàn toàn trượt   : {total - correct_top5}/{total}")
    print("=" * 80)