import os 
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

from langchain_ollama import ChatOllama
from langchain_chroma import Chroma
from langchain_community.retrievers import BM25Retriever
from langchain_community.document_compressors.flashrank_rerank import FlashrankRerank
# from langchain_classic.retrievers import EnsembleRetriever
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.documents import Document

"""
Bản đã có câu trả lời đúng --> không chỉnh lại các chỉ sổ nữa
""" 

# ==============================
# 1. LLM
# ==============================

llm = ChatOllama(
    model="qwen2.5:7b",
    temperature=0.1,
    num_predict=512
)

# ==============================
# 2. Embedding (phải giống ingest)
# ==============================

embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-m3",
    model_kwargs={"device": "cpu"},
    encode_kwargs={"normalize_embeddings": True}
)

# ==============================
# 3. Load Vector DB
# ==============================

db_directory = r"D:/NCKH/TaskW5/DATA/Chromadb1"

vectorstore = Chroma(
    persist_directory=db_directory,
    embedding_function=embeddings,
    collection_name="legal_vn"
)

vector_retriever = vectorstore.as_retriever(
    search_kwargs={"k": 20}
)



# ==============================
# 4. BM25 Retriever
# ==============================

def extract_keywords_from_bm25(bm25_docs):
    keywords = " ".join([doc.page_content[:100] for doc in bm25_docs[:3]])
    return keywords

bm25_retriever = None

def create_bm25_retriever():
    print("Đang tải dữ liệu pháp lý từ ChromaDB để khởi tạo BM25...")
    
    all_documents = []
    all_metadatas = []
    
    batch_size = 1000
    offset = 0
    
    while True:
        batch_data = vectorstore.get(limit=batch_size, offset=offset)
        
        docs = batch_data.get("documents", [])
        metas = batch_data.get("metadatas", [])
        
        if not docs:
            break
            
        all_documents.extend(docs)
        all_metadatas.extend(metas)
        offset += batch_size
        print(f"Đã tải được {offset} văn bản...")

    if len(all_documents) == 0:
        raise ValueError("Chroma DB đang rỗng!")

    documents = [
        Document(page_content=doc, metadata=meta or {})
        for doc, meta in zip(all_documents, all_metadatas)
    ]

    bm25 = BM25Retriever.from_documents(documents)
    bm25.k = 20
    
    print("Khởi tạo BM25 thành công!")
    return bm25


#tạo hàm để lazy load BM25 khi cần thiết, tránh tốn thời gian khởi tạo khi không dùng đến
def get_bm25():
    global bm25_retriever

    if bm25_retriever is None:
        print("🔄 Building BM25 (lazy load)...")
        bm25_retriever = create_bm25_retriever()

    return bm25_retriever

#bm25_retriever = create_bm25_retriever()


# ==============================
# 6. HyDE
# ==============================

hyde_prompt = ChatPromptTemplate.from_template("""
Bạn là chuyên gia pháp luật Việt Nam.

Hãy viết một đoạn văn mô tả ngắn có thể trả lời câu hỏi sau.
Đoạn văn này chỉ dùng để hỗ trợ tìm kiếm tài liệu.

Câu hỏi: {question}
""")

hyde_chain = hyde_prompt | llm | StrOutputParser()

def generate_hyde_query(query):
    return hyde_chain.invoke({"question": query})

# ==============================
# 7. Rerank
# ==============================

reranker = FlashrankRerank(
    model="ms-marco-MultiBERT-L-12",
    top_n=10
)

def rerank_documents(query, docs):
    return reranker.compress_documents(documents=docs, query=query)

# ==============================
# 8. Prompt
# ==============================

answer_prompt = ChatPromptTemplate.from_template("""
Bạn là trợ lý pháp lý.

Hãy trả lời dựa trên các đoạn luật dưới đây.

Nếu đoạn luật có danh sách (a,b,c,d,...)
hãy liệt kê đầy đủ tất cả các mục.

Không được bỏ sót mục nào.

Nếu thông tin không có trong ngữ cảnh, hãy nói:
"Tôi không tìm thấy thông tin trong tài liệu."

Ngữ cảnh:
{context}

Câu hỏi:
{question}

Trả lời:
""")

answer_chain = answer_prompt | llm | StrOutputParser()

# ==============================
# 9. Dedup + MMR + RRF
# ==============================

def normalize_text(text):
    return " ".join(text.lower().split())

def remove_near_duplicates(docs, threshold=0.9):
    from difflib import SequenceMatcher
    
    filtered = []
    
    for doc in docs:
        is_duplicate = False
        content1 = normalize_text(doc.page_content)
        
        for f in filtered:
            content2 = normalize_text(f.page_content)
            ratio = SequenceMatcher(None, content1, content2).ratio()
            
            if ratio > threshold:
                is_duplicate = True
                break
        
        if not is_duplicate:
            filtered.append(doc)
    
    return filtered

def mmr_select(docs, top_k=15, lambda_param=0.7):
    selected = []
    
    def similarity(a, b):
        a_set = set(a.page_content.split())
        b_set = set(b.page_content.split())
        return len(a_set & b_set) / (len(a_set) + 1e-5)

    docs = docs.copy()

    while docs and len(selected) < top_k:
        if not selected:
            selected.append(docs.pop(0))
            continue
        
        best_doc = None
        best_score = -1
        
        for doc in docs:
            relevance = 1
            diversity = max(similarity(doc, s) for s in selected)
            score = lambda_param * relevance - (1 - lambda_param) * diversity
            
            if score > best_score:
                best_score = score
                best_doc = doc
        
        selected.append(best_doc)
        docs.remove(best_doc)
    
    return selected

def rrf_merge(doc_lists, k=60):
    rrf_scores = {}
    
    for doc_list in doc_lists:
        for rank, doc in enumerate(doc_list):
            content = doc.page_content
            
            if content not in rrf_scores:
                rrf_scores[content] = {"doc": doc, "score": 0.0}
            
            rrf_scores[content]["score"] += 1.0 / (k + rank + 1)
            
    sorted_docs = sorted(rrf_scores.values(), key=lambda x: x["score"], reverse=True)
    
    return [item["doc"] for item in sorted_docs]

def retrieve_documents_with_trace(query):
    trace = {}

    trace["query"] = query

    # ======================
    # 1. BM25
    # ======================
    bm25 = get_bm25()
    bm25_docs = bm25.invoke(query)
    trace["bm25_top"] = [d.page_content[:200] for d in bm25_docs[:5]]

    bm25_docs = remove_near_duplicates(bm25_docs)

    # ======================
    # 2. HyDE
    # ======================
    hyde_query = generate_hyde_query(query)
    trace["hyde_query"] = hyde_query

    # ======================
    # 3. Context query
    # ======================
    bm25_context_query = " ".join([d.page_content[:200] for d in bm25_docs[:2]])
    trace["bm25_context_query"] = bm25_context_query

    # ======================
    # 4. Vector search
    # ======================
    vector_docs_query = vector_retriever.invoke(query)
    vector_docs_hyde = vector_retriever.invoke(hyde_query)
    vector_docs_context = vector_retriever.invoke(bm25_context_query)

    trace["vector_query_top"] = [d.page_content[:200] for d in vector_docs_query[:3]]
    trace["vector_hyde_top"] = [d.page_content[:200] for d in vector_docs_hyde[:3]]

    # ======================
    # 5. RRF
    # ======================
    rrf_docs = rrf_merge([
        vector_docs_query,
        vector_docs_hyde,
        vector_docs_context,
        bm25_docs
    ])[:35]

    trace["rrf_top5"] = [d.page_content[:200] for d in rrf_docs[:5]]

    # ======================
    # 6. Dedup + MMR
    # ======================
    rrf_docs = remove_near_duplicates(rrf_docs)
    rrf_docs = mmr_select(rrf_docs, top_k=25)

    trace["after_mmr"] = [d.page_content[:200] for d in rrf_docs[:5]]

    # ======================
    # 7. Rerank
    # ======================
    docs = rerank_documents(query, rrf_docs)

    trace["reranked_top5"] = [d.page_content[:200] for d in docs[:5]]

    return docs, trace

# ==============================
# 10. Ask
# ==============================

def ask_rag_with_trace(query, docs):
    context = "\n\n".join([d.page_content for d in docs[:6]])

    answer = answer_chain.invoke({
        "question": query,
        "context": context
    })

    return answer

# ==============================
# Test
# ==============================

#test tracing
if __name__ == "__main__":
    q = "Danh sách các loại hàng áp dụng mức thuế suất 10% đối với hàng hoá, dịch vụ theo thông tư 120/2003/TT-BTC"

    docs, trace = retrieve_documents_with_trace(q)
    answer = ask_rag_with_trace(q, docs)

    print("\n===== TRACE =====")
    for k, v in trace.items():
        print(f"\n--- {k} ---")
        print(v)

    print("\n===== ANSWER =====")
    print(answer)



