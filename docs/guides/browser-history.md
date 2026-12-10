# Recover chats from a previous browser login

LightRAG stores the conversations you see in the browser in that browser profile. With account login enabled, each account and workspace has a separate history. When upgrading from a shared API key, old conversations stay in their original browser storage. The new account opens with its own empty history. Documents, chunks, indexes and the graph live on the server.

## Export a workspace's earlier conversations

Use the **same browser profile and address** you used before the upgrade, including the scheme and port. A different browser, a private window, a new hostname or a different port has separate storage. On a shared computer, export only the workspace history you are entitled to read.

1. Choose the workspace in LightRAG. Confirm the ID in the address, such as `/workspaces/research/webui/`.
2. Open browser developer tools. In Chrome or Edge choose **Application → Storage → Local storage** and select the LightRAG origin. In Firefox choose **Storage → Local Storage**.
3. Look for the exact keys in the table. Select a key and copy its value to a local UTF-8 JSON file. The value contains the saved messages and their references. Open the copy before closing developer tools. Repeat for the other entry or workspace if needed.

| Previous browser data | Workspace `research` | Legacy-storage workspace |
| --- | --- | --- |
| Conversations in `webui` | `lightrag:research:webui-retrieval-history` | `lightrag::webui-retrieval-history` |
| Conversations in `workspace` | `lightrag:research:workspace-retrieval-history` | `lightrag::workspace-retrieval-history` |
| Query settings | `lightrag:research:query-settings-storage` | `lightrag::query-settings-storage` |
| Graph search history | `lightrag:research:search-history` | `lightrag_search_history` |

Replace `research` with the exact workspace ID. The legacy-storage workspace owns the original double-colon keys even if the gateway's routing default changed later. Its ID is the configured `LIGHTRAG_LEGACY_STORAGE_WORKSPACE` if set, otherwise the routing default. If a browser never opened that workspace or entry, its history key can be absent.

Older unsplit installations can have a `settings-storage` envelope (or `lightrag:research:settings-storage`) containing prompt history, preferences and, in some versions, an API-key field. Read and copy the individual history or preference fields you want. Keep downloads private. Exporting selected keys in this way leaves both the previous history and the current account's history in place.
