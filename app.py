import streamlit as st
import os
import json
import time
import base64
import requests
from dotenv import load_dotenv
from typing import Dict, Any, List

# Local modules (assuming they exist)
from file_loader import get_raw_text
from qa_engine import build_qa_engine, save_vectorstore, load_vectorstore

# ---------------- Load Environment ----------------
dotenv_path = os.path.join(os.path.dirname(__file__), ".env")
load_dotenv(dotenv_path=dotenv_path)

# ---------------- Environment Variables ----------------
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_API_BASE = os.getenv("OPENAI_API_BASE") 
TENANT_ID = os.getenv("TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")

# ---------------- Session State Defaults ----------------
defaults = {
    "page_initialized": False,
    "chat_history": [],
    "qa": None,
    "current_cache_name": None,
    "page": "chat",  # Start with chat
    "authorized_settings": False,
}

for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

# ---------------- Global CSS ----------------
GLOBAL_CSS = """
<style>
.chatbox {
    max-width: 100%;
    margin: 0 auto;
    padding: 20px;
    border: 2px solid #ccc;
    border-radius: 10px;
    background: #f9f9f9;
}

.chat-input {
    width: 100%;
    padding: 12px;
    margin-top: 10px;
    border-radius: 5px;
    border: 1px solid #ddd;
    font-size: 16px;
}

.header-bar {
    display: flex;
    justify-content: space-between;
    background-color: #0073e6;
    color: white;
    padding: 10px;
    border-radius: 5px;
    margin-bottom: 20px;
}

.header-title {
    font-size: 24px;
    font-weight: bold;
}

.badge {
    background-color: #0073e6;
    color: white;
    padding: 5px 10px;
    border-radius: 10px;
}
</style>
"""
st.set_page_config(page_title="Doc Chatbot", layout="wide")

st.markdown(GLOBAL_CSS, unsafe_allow_html=True)

# ---------------- Utility Functions ----------------
def render_header():
    """ Renders the top header with cache selection and settings access """
    st.markdown('<div class="header-bar">', unsafe_allow_html=True)
    c1, c2 = st.columns([8, 2])

    with c1:
        st.markdown('<div class="header-title">Doc Chatbot</div>', unsafe_allow_html=True)

    with c2:
        caches = ["-- select --"] + list_caches()
        selected = st.selectbox(
            "Cache",
            options=caches,
            index=caches.index(st.session_state.current_cache_name) if st.session_state.current_cache_name in caches else 0,
            key="header_cache_select"
        )
        if selected and selected != "-- select --":
            if selected != st.session_state.current_cache_name:
                if load_cache_into_memory(selected):
                    st.session_state.chat_history = []
                    st.rerun()

 
        settings_clicked = st.button("⚙️ Settings", key="go_settings", help="Open settings", use_container_width=True)
        if settings_clicked:
            st.session_state.page = "settings"
            st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)

# ---------------- Persistence ----------------
BASE_DIR = os.path.dirname(__file__)
PERSIST_DIR = os.path.join(BASE_DIR, "persisted_data")

# Create the directory if it doesn't exist
os.makedirs(PERSIST_DIR, exist_ok=True)

def list_caches() -> List[str]:
    try:
        # Check if the directory exists
        if not os.path.exists(PERSIST_DIR):
            os.makedirs(PERSIST_DIR, exist_ok=True)
        # List all directories inside PERSIST_DIR
        return [d for d in os.listdir(PERSIST_DIR) if os.path.isdir(os.path.join(PERSIST_DIR, d))]
    except Exception as e:
        # Log the error
        st.error(f"Error while listing caches: {e}")
        return []

def chat_input():
    """ Input field for chatting """
    return st.text_input("Ask something...", key="chat_input", placeholder="Type your question here...", label_visibility="collapsed")

# ---------------- Chat Tab ----------------
def page_chat():
    render_header()
    
    # Chatbox container
    st.markdown('<div class="chatbox">', unsafe_allow_html=True)
    st.header("Chat with your Document")
    user_query = chat_input()

    # Handle user input and chat history
    if user_query:
        with st.spinner("Thinking..."):
            try:
                result = st.session_state.qa({"query": user_query})
                st.session_state.chat_history.append({
                    "question": user_query,
                    "answer": result.get("result", ""),
                    "context": result.get("source_documents", [])
                })
            except Exception as e:
                st.error(f"Query error: {e}")

    # Show chat history
    if st.session_state.chat_history:
        for chat in st.session_state.chat_history:
            with st.chat_message("user"):
                st.markdown(chat["question"])
            with st.chat_message("assistant"):
                st.markdown(chat["answer"])
                
    st.markdown('</div>', unsafe_allow_html=True)
# ---------------- QA Loader/Builder ----------------
def rebuild_vectorstore_and_save(cache_name: str, raw_text: str):
    try:
        # Rebuild the QA engine and vectorstore
        qa, vectorstore = build_qa_engine(
            raw_text=raw_text,
            openai_api_key=OPENAI_API_KEY,
            openai_api_base=OPENAI_API_BASE,
            cache_name=cache_name
        )
        
        # Save the vectorstore to disk
        save_vectorstore(vectorstore, PERSIST_DIR, cache_name=cache_name)
        
        # Update session state
        st.session_state.qa = qa
        st.session_state.current_cache_name = cache_name
        
        # Provide success message
        st.success(f"Cache '{cache_name}' rebuilt and saved successfully.")
    except Exception as e:
        st.error(f"Error processing file: {e}")

# ---------------- Settings Tab ----------------
def page_settings():
    render_header()
    st.header("Settings")

    if not st.session_state.authorized_settings:
        st.warning("Authorization required to access settings.")
        pwd = st.text_input("Admin password", type="password")
        if st.button("Unlock"):
            if pwd == ADMIN_PASSWORD:
                st.session_state.authorized_settings = True
                st.success("Authorized")
                st.rerun()
            else:
                st.error("Invalid password")
        return

    tabs = st.tabs(["Upload File", "Load from SharePoint", "Memory Management"])

    with tabs[0]:
        st.subheader("Upload a Document")
        uploaded_file = st.file_uploader("Choose a file (PDF, DOCX, XLS, XLSX, ZIP)", type=["pdf", "docx", "xls", "xlsx", "zip"])
        cache_name = st.text_input("Cache Name (unique)")

        if st.button("Process & Save to Memory"):
            if uploaded_file and cache_name:
                try:
                    with st.spinner("Processing..."):
                        raw_bytes = uploaded_file.read()
                        raw_text = get_raw_text(raw_bytes, uploaded_file.name)
                        if raw_text.strip():
                            rebuild_vectorstore_and_save(cache_name, raw_text)
                            st.success(f"Saved knowledge base as '{cache_name}'.")
                        else:
                            st.error("No text extracted from the file.")
                except Exception as e:
                    st.error(f"Error processing file: {e}")

    with tabs[1]:
        st.subheader("SharePoint Integration")
        sp_link = st.text_input("SharePoint File/Folder Link")
        cache_name_sp = st.text_input("Cache Name for SharePoint")
        autosync = st.checkbox("Enable Auto-Sync")

        if st.button("Load from SharePoint"):
            if sp_link and cache_name_sp:
                try:
                    with st.spinner("Loading..."):
                        token = get_graph_token()
                        item_json = share_link_to_drive_item_meta(sp_link, token)
                        files = collect_files_recursively_from_item(item_json, token)
                        text = download_and_extract_text(files)
                        rebuild_vectorstore_and_save(cache_name_sp, text)
                        manifest = build_manifest(files)
                        st.success(f"Loaded SharePoint data as '{cache_name_sp}'.")
                except Exception as e:
                    st.error(f"Error loading from SharePoint: {e}")

    with tabs[2]:
        st.subheader("Manage Memory")
        selected_cache = st.selectbox("Select Cache", options=list_caches())
        if selected_cache and st.button("Load Cache into Memory"):
            load_cache_into_memory(selected_cache)
            st.success(f"Loaded '{selected_cache}' into memory.")
            
        if st.button("Clear Memory"):
            st.session_state.qa = None
            st.session_state.chat_history = []
            st.session_state.current_cache_name = None
            st.success("Memory cleared.")
            
 # ------------- Back to Chat Button -------------
    if st.button("⬅️ Back to Chat"):
        st.session_state.page = "chat"
        st.rerun()  # Rerun to switch the page back to chat

# ---------------- Router ----------------
if st.session_state.page == "chat":
    page_chat()
else:
    page_settings()


