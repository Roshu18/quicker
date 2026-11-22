<div align="center">

<img src="assets/logo.svg" width="110" alt="Quicker logo">

# Quicker

### Let AI agents use your Windows PC. Fast, cheap and safe.

**One tool. Many actions per call. Replies that show only what changed.**

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-1%20tool-8A2BE2?style=for-the-badge)
![Tokens](https://img.shields.io/badge/up%20to-50x%20fewer%20tokens-2EA44F?style=for-the-badge)

</div>

## <img src="assets/icons/about.svg" width="24" align="top"> What is Quicker?

Quicker gives an AI agent eyes and hands on Windows. It can see windows, click, type, run the terminal, drive the browser, and call app APIs like Excel, Word and Electron apps.

Most computer-use tools send huge tool schemas, run one action per call, and resend the full screen every time. Quicker does the opposite:

- <img src="assets/icons/feather.svg" width="16"> **Tiny:** one command language, about 600 tokens to learn
- <img src="assets/icons/layers.svg" width="16"> **Batched:** many actions in a single call
- <img src="assets/icons/delta.svg" width="16"> **Delta replies:** only what changed comes back
- <img src="assets/icons/grid.svg" width="16"> **Everything:** desktop apps, browser, Electron apps, terminal, files and COM APIs

```bash
python q.py "focus calculator; click Seven; click Plus; click Five; click Equals"
```
```diff
after: [Calculator]
-40 41
+5 text Expression is 7 + 5=
+6 text Display is 12
```

## <img src="assets/icons/chart.svg" width="24" align="top"> Benchmarks

Measured against the real `@playwright/mcp` 0.0.86 on the same pages. Tokens counted with `cl100k_base`.

| Task | Playwright MCP | Quicker | Saving |
|---|---:|---:|---:|
| Tool definitions, sent every turn | 5,406 | **635** | 8.5x |
| First look at a page | 15,869 to 24,051 | **6,426 to 6,529** | 2.5x to 3.7x |
| Look again, nothing changed | 15,869 to 24,051 | **1** | about 20,000x |
| Click, then see the result | 15,966 to 24,139 | **467 to 694** | 23x to 52x |

More results:

- **Canva editor:** DOM 341 tokens in 0.13 s, UI Automation 342, vision 675, screenshot about 1,196
- **Code Mode:** a 9-step workflow ran as **1 call** with a 1-token reply
- **Visual delta:** a changed Calculator result cost **about 15 tokens** instead of 522

The scripts are in [`benchmarks/`](benchmarks/).

## <img src="assets/icons/compare.svg" width="24" align="top"> Quicker vs other tools

| | Quicker | Playwright MCP | Screenshot / desktop MCPs |
|---|:---:|:---:|:---:|
| Tools the model must learn | **1** | about 25 | 10 to 20+ |
| Actions per model call | **many** | one | one |
| Observation | **changes only** | full tree | full tree or image |
| Desktop apps | Yes | No | Yes |
| Browser and Electron apps | Yes | Yes | Partly |
| Terminal, files, app APIs | Yes | No | Partly |
| Canvas UIs (OCR and vision) | Yes | No | Screenshot only |
| Headless, cross-browser, macOS, Linux | Planned | Yes | Varies |

- **Use Playwright MCP** for headless web testing.
- **Use Quicker** when an agent needs to really use a Windows PC, cheaply and quickly.

## <img src="assets/icons/install.svg" width="24" align="top"> Install

**Needs:** Windows 10 or 11, Python 3.11+, and Chrome or Edge for web commands.

```bash
git clone https://github.com/Roshu18/quicker.git
cd quicker
pip install -r requirements.txt
python q.py help
```

- The first call starts a small background service on `127.0.0.1`.
- It is protected by a random token.
- Stop it any time with `python q.py __stop__`.

## <img src="assets/icons/bot.svg" width="24" align="top"> Use with Claude

<details open>
<summary><b>Claude Code</b></summary>

- Copy `integrations/claude-code-skill/` to `~/.claude/skills/quicker/`.
- Or tell any agent that has a shell: *To use the computer, run `python <path>/q.py "<commands>"`. Run `help` once first.*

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

## <img src="assets/icons/terminal.svg" width="24" align="top"> Commands

| Area | Commands |
|---|---|
| Shell and files | `ps` `sh` `cd` `ls` `read` `write` `find` |
| Windows | `open` `wins` `focus` `target` |
| Desktop UI | `see` `click` `fill` `type` `paste` `key` `scroll` `press` `set` `reveal` |
| Seeing | `ocr` `boxes` `shot` `zoom` `marks` |
| Web and Electron | `web` `page` `text` `js` `attach` |
| App APIs | `apis` `members` `py` (Code Mode) |
| Flow | `wait` `def` `run` `more` |

Run `python q.py help` for the full sheet.

## <img src="assets/icons/shield.svg" width="24" align="top"> Safety

- Clicks are refused if the target is covered or has moved.
- `focus` pins a window, so input never goes to the wrong app.
- The service listens on localhost only and needs a token.
- `py` runs Python with your permissions, so use it with care.

## <img src="assets/icons/alert.svg" width="24" align="top"> Limits

- Windows only for now. macOS, Linux and Android are planned.
- Admin windows need Quicker to run as admin too.
- `paste` replaces your clipboard.

## <img src="assets/icons/git.svg" width="24" align="top"> Contributing

- Issues and pull requests are welcome.
- Run the tests with `python -m unittest discover -s tests -t .`

<div align="center">

**If Quicker saves you tokens, please give it a star.**

</div>
