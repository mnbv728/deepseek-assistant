# DeepSeek Assistant

A native desktop AI assistant (macOS / Windows / Linux) powered by the DeepSeek API, built with Python + Qt (PySide6).

## Features
- Replies stream in as they're generated, with Markdown, code blocks and tables
- `deepseek-chat` and `deepseek-reasoner` support, with an optional "Thinking" view for the reasoner
- Multiple conversations, saved locally, that you can rename and delete
- Stop and regenerate replies, and copy the last reply
- Lives in the menu bar / system tray. Closing the window keeps it running
- Always-on-top mode, a custom system prompt, temperature and context-length settings
- API key stored in the OS keychain (macOS Keychain / Windows Credential Manager)

## Run
```bash
./run.sh          # first run creates .venv and installs dependencies
```
Or manually:
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```
On first launch you'll be asked for an API key. Get one at https://platform.deepseek.com/api_keys.
You can also set `DEEPSEEK_API_KEY` in your environment.

## Shortcuts
| Action | Shortcut |
|---|---|
| Send / newline | Enter / Shift+Enter |
| Stop generating | Esc |
| New chat | Cmd/Ctrl+N |
| Regenerate | Cmd/Ctrl+R |
| Copy last reply | Cmd/Ctrl+Shift+C |
| Always on top | Cmd/Ctrl+T |
| Settings | Cmd/Ctrl+, |
| Quit | Cmd/Ctrl+Q |

## Data
Settings and chats are stored in:
- macOS: `~/Library/Application Support/DeepSeek Assistant/`
- Windows: `%APPDATA%\DeepSeek Assistant\`
- Linux: `~/.config/DeepSeek Assistant/`

## Build a standalone app (optional)
```bash
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller --windowed --name "DeepSeek Assistant" main.py   # output in dist/
```

## Project layout
```
main.py                      entry point
assistant/api.py             DeepSeek streaming client (SSE parsing, errors, model list)
assistant/storage.py         settings, API key (keychain) and conversation persistence
assistant/render.py          Markdown to HTML rendering of the chat
assistant/settings_dialog.py settings window
assistant/ui.py              main window, tray icon, background streaming worker
```
