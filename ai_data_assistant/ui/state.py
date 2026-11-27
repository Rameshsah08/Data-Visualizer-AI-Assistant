"""Per-user session memory (Streamlit's session_state): the data, the current chat, connections, the Library."""
import streamlit as st

from ai_data_assistant.ai.llm_agent import check_ollama
from ai_data_assistant.ai.tools import AppContext
from ai_data_assistant.core.security import SecretStore
from ai_data_assistant.library.connections import ApiBook, ConnectionBook
from ai_data_assistant.library.store import Library, title_from

ss = st.session_state  # short name for Streamlit's per-user memory


def blank_chat():
    """An empty conversation (it is only written to the Library once it has a message)."""
    return {"id": None, "title": "New chat", "messages": [], "dataset_id": None, "dataset_name": "", "pinned": False}


def init_state():
    """Create the session memory the first time the page opens."""
    if "ctx" not in ss:
        secrets = SecretStore()                  # passwords and keys live only here, in session memory
        ss.ctx = AppContext(secrets)
        ss.lib = Library(secrets=secrets)        # the Library scrubs known secrets before writing files
        ss.book = ConnectionBook(ss.lib.root)    # saved connection details (never passwords)
        ss.apibook = ApiBook(ss.lib.root)        # saved API requests (never keys or tokens)
        ss.ctx.instructions = ss.lib.load_settings().get("instructions", "")
        ss.page = 0                              # index into config.PAGES
        ss.connections = {}                      # active database connections: name -> {"kind", "engine"}
        ss.tables = {}                           # cached table lists per connection
        ss.mode = "Analyze"                      # "Analyze" (ask questions) or "Clean" (change the data)
        ss.history = []                          # Analyze chat memory sent to the model
        ss.clean_hist = []                       # Clean chat memory sent to the model
        ss.chat = blank_chat()
        ss.snap_key = None                       # remembers which data version was last saved to the Library
        ss.llm_msg = check_ollama()              # None if the model is reachable, else a help message


def get_ctx() -> AppContext:
    """The AppContext of this session (data, tools, evidence)."""
    return ss.ctx


def new_chat():
    """Start a fresh conversation. The loaded data stays attached, so you can keep working on it."""
    ss.chat = blank_chat()
    ss.history, ss.clean_hist = [], []


def attach(df, info):
    """Make `df` the data of this workspace and tell the chat about it."""
    ctx = get_ctx()
    ctx.set_data(df, info)
    ss.history, ss.clean_hist = [], []
    ss.chat["dataset_id"], ss.chat["dataset_name"] = None, ctx.session.source
    rows, cols = ctx.session.df.shape
    ss.chat["messages"].append({"role": "assistant", "kind": "note",
                                "text": f"Attached {ctx.session.source}: {rows:,} rows × {cols} columns."})
    persist()


def persist():
    """Save the current chat (and a snapshot of its data, when it changed) to the Library."""
    chat, ctx = ss.chat, get_ctx()
    if not chat["messages"]:
        return
    first_user = next((m["text"] for m in chat["messages"] if m["role"] == "user"), None)
    if chat["title"] == "New chat" and first_user:
        chat["title"] = title_from(first_user)
    if ctx.session is not None:
        key = (id(ctx.session), ctx.session.version, chat.get("id"))
        if key != ss.snap_key or not chat.get("dataset_id"):
            try:
                chat["dataset_id"] = ss.lib.save_dataset(ctx.session.df, ctx.session.source, "chat data",
                                                         chat.get("dataset_id"))
                chat["dataset_name"] = ctx.session.source
            except ValueError:
                pass  # data too large for the Library: the chat is still saved
            ss.snap_key = (id(ctx.session), ctx.session.version, chat.get("id"))
    chat["id"] = ss.lib.save_chat(chat)
    ss.snap_key = (id(ctx.session), ctx.session.version, chat["id"]) if ctx.session is not None else None


def open_chat(chat_id):
    """Load a chat from the Library, together with its data snapshot. Returns False if it cannot be opened."""
    chat = ss.lib.load_chat(chat_id)
    if chat is None:
        return False
    chat.setdefault("dataset_id", None)
    ss.chat = chat
    ss.history, ss.clean_hist = [], []  # the model starts without memory, but you can read the whole chat
    if chat.get("dataset_id"):
        try:
            df, meta = ss.lib.load_dataset(chat["dataset_id"])
            get_ctx().set_data(df, {"name": meta["name"]})
            ss.snap_key = (id(get_ctx().session), get_ctx().session.version, chat["id"])
        except ValueError:
            pass
    return True
