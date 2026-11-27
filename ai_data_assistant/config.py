"""Settings in one place: product name, navigation pages and prompts."""

APP_NAME = "AI_Data_assistant"
TAGLINE = "Chat with your data. Get answers you can trust."

# (key, label, material icon). The index of a page is its position in this list. Page 0 is the chat.
PAGES = [
    ("chat", "Chat", "chat_bubble"),
    ("library", "Library", "local_library"),
    ("connections", "Connections", "hub"),
    ("api", "APIs", "api"),
    ("data", "Data", "table_view"),
    ("explore", "Explore", "monitoring"),
    ("export", "Export", "ios_share"),
    ("settings", "Settings", "settings"),
]
CHAT_PAGE = 0
LIBRARY_PAGE = 1
CONNECTIONS_PAGE = 2
