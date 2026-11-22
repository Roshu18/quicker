<div align="center">

# ⚡ Quicker

### Let AI agents use your Windows PC — fast, cheap, and safe.

**One tool. Many actions per call. Replies that show only what changed.**

[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)](#-install)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](#-install)
[![MCP](https://img.shields.io/badge/MCP-1%20tool-8A2BE2?style=for-the-badge)](#-use-with-claude)
[![Tokens](https://img.shields.io/badge/up%20to-50x%20fewer%20tokens-2EA44F?style=for-the-badge)](#-benchmarks)

[Install](#-install) · [Benchmarks](#-benchmarks) · [Comparison](#-quicker-vs-other-tools) · [Commands](#-commands) · [Safety](#-safety)

</div>

---

## ✨ What is Quicker?

Quicker gives an AI agent **eyes and hands** on Windows. It can see windows, click, type, run the terminal, drive the browser, and call app APIs like Excel, Word and Electron apps.

Most computer-use tools send huge tool schemas, one action per call, and the full screen every time. Quicker does the opposite:

- 🪶 **Tiny** — one command language, about 600 tokens to learn
- 🚀 **Batched** — many actions in a single call
- 🔍 **Delta replies** — only what changed comes back
- 🧩 **Everything** — desktop apps, browser, Electron apps, terminal, files, COM APIs

```bash
python q.py "focus calculator; click Seven; click Plus; click Five; click Equals"
```
```diff
after: [Calculator]
-40 41
+5 text Expression is 7 + 5=
+6 text Display is 12
```

## 📊 Benchmarks

Measured against the real `@playwright/mcp` 0.0.86 on the same pages. Tokens counted with `cl100k_base`.

| Task | Playwright MCP | ⚡ Quicker | Saving |
|---|---:|---:|---:|
| Tool definitions, sent every turn | 5,406 | **635** | 8.5x |
| First look at a page | 15,869–24,051 | **6,426–6,529** | 2.5–3.7x |
| Look again, nothing changed | 15,869–24,051 | **1** | ~20,000x |
| Click, then see the result | 15,966–24,139 | **467–694** | 23–52x |

More results:

- **Canva editor:** DOM 341 tokens in 0.13 s · UI Automation 342 · vision 675 · screenshot ~1,196
- **Code Mode:** a 9-step workflow ran as **1 call** with a 1-token reply
- **Visual delta:** a changed Calculator result cost **~15 tokens** instead of 522

Scripts are in [`benchmarks/`](benchmarks/).

## 🆚 Quicker vs other tools

| | ⚡ Quicker | Playwright MCP | Screenshot / desktop MCPs |
|---|:---:|:---:|:---:|
| Tools the model must learn | **1** | ~25 | 10–20+ |
| Actions per model call | **many** | one | one |
| Observation | **changes only** | full tree | full tree or image |
| Desktop apps | ✅ | ❌ | ✅ |
| Browser + Electron apps | ✅ | ✅ | partly |
| Terminal, files, app APIs | ✅ | ❌ | partly |
| Canvas UIs (OCR + vision) | ✅ | ❌ | screenshot only |
| Headless / cross-browser / macOS / Linux | 🔜 | ✅ | varies |

> **Use Playwright MCP** for headless web testing.
> **Use Quicker** when an agent needs to really use a Windows PC — cheaply and quickly.

## 📦 Install

**Needs:** Windows 10/11 · Python 3.11+ · Chrome or Edge (for web commands)

```bash
git clone https://github.com/Roshu18/quicker.git
cd quicker
pip install -r requirements.txt
python q.py help
```

The first call starts a small background service on `127.0.0.1`, protected by a random token. Stop it any time with `python q.py __stop__`.

## 🤖 Use with Claude

<details open>
<summary><b>Claude Code</b></summary>

Copy `integrations/claude-code-skill/` to `~/.claude/skills/quicker/`. Or tell any agent that has a shell:

> To use the computer, run `python <path>/q.py "<commands>"`. Run `help` once first.

</details>

<details>
<summary><b>Claude Desktop (MCP)</b></summary>

Add the one-tool bridge to `%APPDATA%\Claude\claude_desktop_config.json`, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "quicker": { "command": "python", "args": ["C:\\path\\to\\quicker\\quicker_mcp.py"] }
  }
}
```

</details>

## 🧰 Commands

| Area | Commands |
|---|---|
| 🖥️ Shell & files | `ps` `sh` `cd` `ls` `read` `write` `find` |
| 🪟 Windows | `open` `wins` `focus` `target` |
| 🖱️ Desktop UI | `see` `click` `fill` `type` `paste` `key` `scroll` `press` `set` `reveal` |
| 👁️ Seeing | `ocr` `boxes` `shot` `zoom` `marks` |
| 🌐 Web & Electron | `web` `page` `text` `js` `attach` |
| 🔌 App APIs | `apis` `members` `py` (Code Mode) |
| 🔁 Flow | `wait` `def` `run` `more` |

Run `python q.py help` for the full sheet.

## 🛡️ Safety

- Clicks are refused if the target is covered or has moved.
- `focus` pins a window, so input never goes to the wrong app.
- The service listens on localhost only and needs a token.
- `py` runs Python with your permissions — use it with care.

## ⚠️ Limits

- Windows only for now — macOS, Linux and Android are planned.
- Admin windows need Quicker to run as admin too.
- `paste` replaces your clipboard.

## 🤝 Contributing

Issues and pull requests are welcome!

```bash
python -m unittest discover -s tests -t .
```

<div align="center">

**If Quicker saves you tokens, please give it a ⭐**

</div>
