import streamlit as st
import time

st.set_page_config(page_title="RAG Luật", layout="wide")

st.title("⚖️ Hệ thống RAG Luật (Prototype)")
st.markdown("---")

# -------------------------
# LOAD RAG ENGINE
# -------------------------

@st.cache_resource
def load_rag():
    from rag_engine import ask_rag, retrieve_documents
    return ask_rag, retrieve_documents

ask_rag, retrieve_documents = load_rag()


# -------------------------
# SIDEBAR
# -------------------------

with st.sidebar:

    st.header("⚙️ Cấu hình hệ thống")

    st.info("RAG Pipeline Demo")

    model_choice = st.selectbox(
        "LLM Model",
        ["Qwen2.5 7B (Ollama)"]
    )

    top_k = st.number_input(
        "Top K Retrieval",
        value=5
    )


# -------------------------
# CHAT HISTORY
# -------------------------

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:

    with st.chat_message(message["role"]):
        st.markdown(message["content"])


# -------------------------
# USER INPUT
# -------------------------

query = st.chat_input(
    "Hỏi về dữ liệu luật (ví dụ: Hợp đồng lao động là gì?)"
)

if query:

    st.session_state.messages.append({
        "role": "user",
        "content": query
    })

    with st.chat_message("user"):
        st.markdown(query)

    with st.chat_message("assistant"):

        with st.status(
            "Đang xử lý truy vấn theo pipeline RAG...",
            expanded=True
        ) as status:

            try:

                # STEP 1 Retrieval
                st.write("🔎 **Bước 1: Retrieval (Hybrid Search)**")

                docs = retrieve_documents(query)

                st.write(f"Tìm được **{len(docs)}** đoạn tài liệu liên quan")

                time.sleep(0.5)

                # STEP 2 LLM
                st.write("🤖 **Bước 2: LLM tổng hợp câu trả lời**")

                answer = ask_rag(query, docs)

                status.update(
                    label="✅ Hoàn tất!",
                    state="complete",
                    expanded=False
                )

                st.markdown(answer)

                # -------------------------
                # HIỂN THỊ NGUỒN
                # -------------------------

                with st.expander("📚 Xem nguồn trích dẫn"):

                    for i, doc in enumerate(docs[:5]):

                        st.write(f"**Nguồn {i+1}:**")

                        st.write(doc.page_content[:500] + "...")

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": answer
                })

            except Exception as e:

                st.error("❌ Lỗi khi chạy RAG")

                st.exception(e)