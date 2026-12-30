"""UI Streamlit untuk Qalbu RAG."""

import streamlit as st

from rag_engine import QalbuRAG

st.set_page_config(page_title="Qalbu RAG", page_icon="📖", layout="centered")

st.title("Qalbu RAG")
st.write(
    "Harness RAG personal: jawaban memakai konteks memori profil Irfan, "
    "langsung ke inti, dan menghindari saran generik."
)


@st.cache_resource
def get_engine() -> QalbuRAG:
    """Muat engine sekali per proses agar vectorstore tidak dibangun ulang."""
    return QalbuRAG()


question = st.text_input(
    "Apa yang ingin kamu bahas?",
    placeholder="Contoh: aku bingung memilih jalur karier berikutnya",
)

if st.button("Dapatkan Jawaban Personal"):
    if not question.strip():
        st.warning("Tulis pertanyaan dulu.")
    else:
        try:
            with st.spinner("Menyusun jawaban personal..."):
                answer = get_engine().ask(question)
            st.success("Jawaban personal")
            st.write(answer)
        except Exception as exc:
            st.error(str(exc))
