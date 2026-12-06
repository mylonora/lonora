# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-conversation.tool-definition.ts
"""Texts of the MCP and app-connection tools (09 §§2–3) and their results."""

ADD_MCP_SERVER = (
    "Add a remote MCP server so its tools become available. Give the server a short name and "
    "its https endpoint. The user approves the server before it is added; its tools appear "
    "from your next turn. Local (stdio) servers are not supported."
)
ADD_MCP_SERVER_NAME = "A short name for the server, such as Linear."
ADD_MCP_SERVER_TRANSPORT = "streamable_http (the only supported transport)."
ADD_MCP_SERVER_ENDPOINT = "The server's https URL."
ADD_MCP_SERVER_HEADERS = "Extra request headers that are not secret, by name."
ADD_MCP_SERVER_SECRET = (
    "A credential the server needs, by reference: header is the request header to send it in "
    "(Authorization sends it as a Bearer token) and name is a secret saved with request_secret. "
    "Never put a credential value here."
)
ADD_MCP_SERVER_ASSIGN = "True (default) to give only you this server; false for every agent."
REMOVE_MCP_SERVER = (
    "Remove an MCP server by name: its tools, its assignments and its saved credentials. "
    "Local (stdio) servers are not supported."
)
REMOVE_MCP_SERVER_NAME = "The server's name or slug."
CONNECT_APP = (
    "Show an inline card to connect an app in this chat when you need an unconnected app or "
    "the user asks to connect one. Then wait for the user instead of directing them elsewhere."
)
CONNECT_APP_APP = "The app to connect, such as Telegram."

UNAVAILABLE = (
    "The MCP server {name} is unavailable, so its tools are not offered in this run: {error}. "
    "Calling this tool only repeats this message."
)
SIGN_IN_NEEDED = "the server needs the user to sign in again"
SERVER_UNREACHABLE = "the server could not be reached ({code})"
SERVER_NOT_ASSIGNED = "This MCP server is no longer available to you."
TOOL_NOT_ALLOWED = "This MCP tool is no longer allowed for you."
SERVER_DISABLED = "This MCP server is turned off."
SERVER_CHANGED = (
    "This MCP server changed after the call was approved; it was not called. Call it again to "
    "get a new approval."
)
TOOL_FINANCIAL = "MCP tools that can trade or move money are never offered."
TOOL_SCHEMA_INVALID = "This MCP tool's input schema is not an object schema."
TOOL_FAILED = "The MCP tool reported an error."
CALL_FAILED = "The MCP call failed ({code})."
RESULT_TRUNCATED = "\n[result truncated at {limit} characters]"
SERVER_ADDED = "Added the MCP server {name} ({slug}). Its tools are available from your next turn."
SERVER_REMOVED = "Removed the MCP server {name}."
SERVER_UNKNOWN = "No MCP server is named {name}."
SERVER_EXISTS = "An MCP server already uses that endpoint: {slug}."
SECRET_UNKNOWN = "No saved secret is named {name}; ask for it with request_secret first."
