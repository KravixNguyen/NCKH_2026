import json
from collections import defaultdict
from datasets import Dataset

from ragas.run_config import RunConfig
from ragas import evaluate
from ragas.metrics import (
    Faithfulness,
    AnswerCorrectness,
    ContextPrecision,
    ContextRecall
)

# Import pipeline từ file RAG của bạn (đã sửa thành 7b ở file kia)
from rag_engine_4_tracing import (
    retrieve_documents_with_trace,
    ask_rag_with_trace
)

from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from langchain_ollama import ChatOllama
from langchain_huggingface import HuggingFaceEmbeddings

# ==============================
# CONFIG (Test / Full)
# ==============================

MODE = "FULL"   
DEBUG_PRINT_ONLY = False 
RUN_ENV = "LOCAL_GPU"  

# Đang để số nhỏ để chạy test thử vài câu cho nhanh
TEST_SAMPLES_PER_TYPE = 1   
TEST_MAX_TOTAL = 4         

CONFIG_MAP = {
    "LOCAL_CPU": {
        "device": "cpu",
        "batch_size": 8,
        "num_thread": 4,
        "num_gpu": 0,
        "multi_query": False,
        "num_queries": 1,
        "max_workers": 1
    },
    "LOCAL_GPU": {
        "device": "cuda",
        "batch_size": 2,       
        "num_thread": 6,
        "num_gpu": 1,
        "multi_query": True,
        "num_queries": 3,
        "max_workers": 1       
    }
}

CFG = CONFIG_MAP[RUN_ENV]

print(f"\n🚀 RUN ENV: {RUN_ENV}")

def prepare_data(data):
    if MODE == "FULL":
        print("Running FULL dataset")
        return data

    elif MODE == "TEST":
        print("Running TEST mode (balanced by type)")
        grouped = defaultdict(list)
        for item in data:
            grouped[item["type"]].append(item)

        num_types = len(grouped)
        limit_per_type = max(1, TEST_MAX_TOTAL // num_types) if TEST_MAX_TOTAL else TEST_SAMPLES_PER_TYPE
        
        sample_data = []
        for t in grouped:
            actual_limit = min(len(grouped[t]), limit_per_type, TEST_SAMPLES_PER_TYPE)
            sample_data.extend(grouped[t][:actual_limit])

        import random
        random.shuffle(sample_data)
        
        return sample_data[:TEST_MAX_TOTAL] if TEST_MAX_TOTAL else sample_data

# ==============================
# LLM + EMBEDDINGS (Dùng cho Evaluator)
# ==============================

# LLM TÁCH RIÊNG cho Ragas Evaluator (Dùng 7b, ép JSON, tăng context)
eval_llm_model = ChatOllama(
    model="qwen2.5:7b",     # Đồng bộ dùng 7B
    format="json",          # Ép đầu ra phải là cấu trúc JSON hợp lệ
    temperature=0,
    num_predict=2048,       
    num_ctx=4096,           
    num_thread=CFG["num_thread"],
    num_gpu=CFG["num_gpu"]
)

evaluator_llm = LangchainLLMWrapper(eval_llm_model)

embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-m3",
    model_kwargs={"device": CFG["device"]},
    encode_kwargs={
        "normalize_embeddings": True,
        "batch_size": CFG["batch_size"]
    }
)

evaluator_embeddings = LangchainEmbeddingsWrapper(embeddings)

# ==============================
# Sanity Checks
# ==============================

def sanity_check_pipeline():
    print("🔍 Checking RAG pipeline...")
    try:
        test_query = "thuế thu nhập cá nhân là gì?"
        answer, contexts = rag_pipeline(test_query)

        if not answer:
            raise Exception("Empty answer")
        if not contexts:
            raise Exception("Empty contexts")

        print("✅ RAG pipeline OK")
        return True
    except Exception as e:
        print("❌ RAG pipeline error:", e)
        return False

def sanity_check_build():
    print("🔍 Checking dataset build...")
    try:
        data = load_data()
        data = prepare_data(data)
        results = build_dataset(data[:1])  # Test nhanh 1 câu
        print("✅ Build dataset OK")
        return True
    except Exception as e:
        print("❌ Build dataset error:", e)
        return False

def sanity_check_ragas():
    print("🔍 Checking RAGAS...")
    try:
        fake_data = [{
            "question": "What is tax?",
            "answer": "Tax is money paid to government",
            "contexts": ["Tax is a mandatory financial charge imposed by government"],
            "ground_truth": "Tax is a mandatory payment",
            "type": "test"
        }]

        df_score = run_evaluation(fake_data) 
        print("✅ RAGAS OK")
        return True
    except Exception as e:
        print("❌ RAGAS error:", e)
        return False

def sanity_check_lib():
    print("🔍 Checking libraries...")
    try:
        _ = Faithfulness(llm=evaluator_llm)
        _ = AnswerCorrectness(llm=evaluator_llm, embeddings=evaluator_embeddings)
        print("✅ RAGAS metrics OK")
    except Exception as e:
        print("❌ RAGAS metrics error:", e)
        return False

    print("🎉 Library check passed!")
    return True   

# ==============================
# RAG pipeline & Data Processing
# ==============================

def rag_pipeline(query):
    docs, trace = retrieve_documents_with_trace(query)
    answer = ask_rag_with_trace(query, docs)
    contexts = [d.page_content for d in docs]
    return answer, contexts

def load_data(path=r"D:/NCKH/TaskW5/DATA/test_groundtruth.json"):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

from concurrent.futures import ThreadPoolExecutor

def process_item(item):
    answer, contexts = rag_pipeline(item["query"])
    return {
        "question": item["query"],
        "answer": answer,
        "contexts": contexts,
        "ground_truth": item["expected_answer"],
        "type": item["type"]
    }

def build_dataset(data):
    results = []
    with ThreadPoolExecutor(max_workers=CFG["max_workers"]) as executor:
        futures = []
        for item in data:
            futures.append(executor.submit(process_item, item))

        for i, f in enumerate(futures):
            try:
                res = f.result()
                print(f"[{i+1}/{len(data)}] done")
                results.append(res)
            except Exception as e:
                print("❌ ERROR:", e)
    return results

# ==============================
# Evaluate & Print
# ==============================

run_config = RunConfig(
    max_workers=1,  
    timeout=300,    
    max_retries=3
)

def run_evaluation(full_results):
    ds = Dataset.from_list(full_results)
    result = evaluate(
        dataset=ds,
        metrics=[
            Faithfulness(),
            AnswerCorrectness(),
            ContextPrecision(),
            ContextRecall()
        ],
        llm=evaluator_llm,
        embeddings=evaluator_embeddings,
        run_config=run_config,
        raise_exceptions=False  
    )
    return result.to_pandas()

def print_table(results_dict):
    print("\n" + "="*80)
    print(f"{'TYPE':<25} | {'faith':<10} | {'ans_corr':<10} | {'ctx_prec':<10} | {'ctx_recall':<10}")
    print("-" * 80)

    for k, v in results_dict.items():
        print(f"{k:<25} | "
              f"{v.get('faithfulness', 0):.3f}      | "
              f"{v.get('answer_correctness', 0):.3f}      | "
              f"{v.get('context_precision', 0):.3f}      | "
              f"{v.get('context_recall', 0):.3f}")

    print("="*80)

# ==============================
# Main
# =============================

if __name__ == "__main__":
    if not sanity_check_lib(): exit()
    if not sanity_check_pipeline(): exit()
    if not sanity_check_build(): exit()
    if not sanity_check_ragas(): exit()

    print("\n🚀 All checks passed → RUN FULL")

    data = load_data()
    data = prepare_data(data)
    results = build_dataset(data)

    print("\n🚀 Đang đánh giá dữ liệu (Chỉ chạy 1 lần)...")
    df_results = run_evaluation(results)

    # Khôi phục lại cột 'type' để sửa lỗi KeyError: 'type'
    df_results['type'] = [item['type'] for item in results]

    final_scores = {}
    metrics_cols = ['faithfulness', 'answer_correctness', 'context_precision', 'context_recall']
    available_metrics = [c for c in metrics_cols if c in df_results.columns]

    if not df_results.empty:
        type_stats = df_results.groupby('type')[available_metrics].mean().to_dict('index')
        
        for t, scores in type_stats.items():
            final_scores[t] = scores

        overall_stats = df_results[available_metrics].mean().to_dict()
        final_scores["OVERALL"] = overall_stats

        print_table(final_scores)
    else:
        print("❌ Đánh giá thất bại, DataFrame rỗng.")