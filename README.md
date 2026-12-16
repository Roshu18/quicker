<div align="center">

<img src="assets/logo.svg" width="110" alt="Quicker logo">

# Quicker

### A Skydive-style computer agent for Windows. Open source.

**Press Ctrl + Space, say or type what you want, press Enter. Claude does it on your PC.**
"open github" → GitHub opens. "work out 9 × 8 in Calculator" → done, with the answer on screen.
Works with Claude Code out of the box, and with any AI client that supports local MCP.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-1%20tool-8A2BE2?style=for-the-badge)
![Open source](https://img.shields.io/badge/open-source-2EA44F?style=for-the-badge)

</div>

> **Not affiliated with OpenAI.** Skydive is OpenAI's computer-use feature for the ChatGPT Mac app. Quicker is an independent project that brings the same kind of experience to Windows, for any AI.

## <img src="assets/icons/about.svg" width="24" align="top"> Why Quicker?

In December 2026, OpenAI launched Skydive: talk to your Mac and ChatGPT operates it in real time. It is fast, but it is **Mac only**, it needs a **Pro or Business Premium** plan, and it works **only with ChatGPT**.

Quicker gives Windows users the same idea, free and open:

- <img src="assets/icons/feather.svg" width="16"> **A panel on a hotkey:** Ctrl + Space opens a small bar from any app. Type or dictate, press Enter, and Claude Code runs the task in the background. No chat window, no copy and paste.
- <img src="assets/icons/bot.svg" width="16"> **Auto mode:** Quicker answers questions and acts when the request needs your PC.
- <img src="assets/icons/delta.svg" width="16"> **Gets faster as you use it:** Claude Code stays warm between tasks, and a task that worked replays its saved steps next time with no model call (about 1.5 s instead of 15 s).
- <img src="assets/icons/layers.svg" width="16"> **Fast by design:** many actions per call, and replies that list only what changed on screen.
- <img src="assets/icons/delta.svg" width="16"> **Guide mode:** your AI can circle, point at or highlight a control, or write an answer card on top of any app.
- <img src="assets/icons/shield.svg" width="16"> **You stay in control:** Stop, double Esc, mouse takeover, and a review prompt before sensitive actions.
- <img src="assets/icons/grid.svg" width="16"> **Any AI:** one MCP tool. Use Claude Desktop, Claude Code or any local MCP client.

```bash
python q.py "focus calculator; click Seven; click Plus; click Five; click Equals"
```
```diff
after: [Calculator]
-40 41
+5 text Expression is 7 + 5=
+6 text Display is 12
```

## <img src="assets/icons/compare.svg" width="24" align="top"> Quicker vs Skydive

| | Quicker | OpenAI Skydive |
|---|:---:|:---:|
| Platform | **Windows 10 / 11** | macOS 26+ |
| Price | **Quicker is free and open source**; you bring your AI (for example a Claude plan) | ChatGPT Pro or Business Premium |
| AI | **Claude Code built in, or any local MCP client** | ChatGPT only |
| Hotkey panel that runs the task | Ctrl + Space, Enter | Control + Space |
| Voice | Windows dictation (Ctrl + D) | Built in (Command + D) |
| Modes | Auto / Ask / Guide / Act | Guide or act |
| Choose the model | Default / Haiku / Sonnet / Opus | Default / Fastest |
| On-screen pointers, circles, notes | Yes | Yes |
| Stop, double Esc, mouse takeover | Yes | Yes |
| Action speed | Deliberate / Balanced / Fast | Deliberate / Balanced / Fast |
| Review before sensitive actions | Yes, with a 3-second hold | Yes, pauses to review |
| Custom instructions | `~/.quicker/instructions.md` | In settings |
| How the AI sees the screen | UI tree, OCR, vision, visual deltas | Live video stream |
| Runs locally, open code | **Yes** | No |

Skydive's live video and its own real-time model are still faster for reacting to the screen. Quicker's speed comes from doing more per call: one batch can run a whole sequence, and only the changes come back.

## <img src="assets/icons/install.svg" width="24" align="top"> Get started

**Needs:** Windows 10 or 11, Python 3.11+, Chrome or Edge for web commands, and [Claude Code](https://claude.com/claude-code) signed in, for the panel to run tasks itself.

```bash
git clone https://github.com/Roshu18/quicker.git
cd quicker
pip install -r requirements.txt
python q.py help
```

**Open the panel:** run `quicker_panel.pyw`. After that, **Ctrl + Space** shows or hides it. If that key is taken, Quicker tries Ctrl + Alt + Space. Use the tray icon to bring it back or quit.

That's it. With Claude Code installed, the panel runs tasks itself. It starts Claude Code in the background with **only** the Quicker tool loaded and allowed, so a run can't use your other tools or connectors.

**Use Quicker from your own AI client too:** in the panel, open **Settings → Connect an AI** and copy the JSON, TOML or VS Code entry into your client's MCP configuration. Or add it by hand:

<details open>
<summary><b>Claude Desktop</b></summary>

Add to `%APPDATA%\Claude\claude_desktop_config.json`, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "quicker": { "command": "python", "args": ["C:\\path\\to\\quicker\\quicker_mcp.py"] }
  }
}
```

</details>

<details>
<summary><b>Claude Code</b></summary>

- Run `claude mcp add quicker -- python C:\path\to\quicker\quicker_mcp.py`
- Or copy `integrations/claude-code-skill/` to `~/.claude/skills/quicker/`, and Claude Code will call `q.py` from its shell.

</details>

The first call starts a small background service on `127.0.0.1`, protected by a random token. Stop it with `python q.py __stop__`.

## <img src="assets/icons/bot.svg" width="24" align="top"> Using the panel

1. Press **Ctrl + Space** and type, or press **Ctrl + D** to dictate.
2. Press **Enter**. The panel shows each step as it happens, and the answer appears in a card on screen.
3. Press **Stop** or **Esc twice** to cancel. Move your mouse to take over.

Modes:

- **Auto** (default): answers questions, and acts when the request needs your PC.
- **Ask:** a plain answer. It won't touch your apps.
- **Guide:** points at what to click, using on-screen drawings. It doesn't click.
- **Act:** does the work on your desktop.

Destinations: **Claude Code** (default) runs the task right away. **Claude Desktop** opens a prefilled chat that you send yourself; Claude shows its standard caution note for chats started from a link. **Any AI**, ChatGPT, Gemini and others get the prompt copied, ready to paste.

Settings let you pick the Claude model (Haiku is fastest), the action speed, the pointer motion and the review mode.

Ask your AI things like *"Use Quicker to circle where I should click"* or *"Use Quicker to write the answer on my screen."*

## <img src="assets/icons/chart.svg" width="24" align="top"> Benchmarks

**Tokens,** measured against `@playwright/mcp` 0.0.86 on the same pages, counted with `cl100k_base`:

| Task | Playwright MCP | Quicker | Saving |
|---|---:|---:|---:|
| Tool definitions, sent every turn | 5,406 | **635** | 8.5x |
| First look at a page | 15,869 to 24,051 | **6,426 to 6,529** | 2.5x to 3.7x |
| Look again, nothing changed | 15,869 to 24,051 | **1** | about 20,000x |
| Click, then see the result | 15,966 to 24,139 | **467 to 694** | 23x to 52x |

**Browser speed,** warm medians on a local test page, 7 runs each, Playwright MCP 0.0.83:

| Action | Playwright MCP | Quicker |
|---|---:|---:|
| Read the page | 17.06 ms | **7.59 ms** |
| Click | 572.00 ms | **115.47 ms** (Fast) |

**Desktop speed,** synthetic 1080p frames:

| | Before | Now |
|---|---:|---:|
| Grayscale frame processing | 76.07 ms | **9.05 ms** |
| Screen-settle wait, Balanced | | 250 ms |
| Screen-settle wait, Fast | | 93 ms |

**Whole panel task,** "open Calculator and work out 6 × 7", start to finish:

| How it runs | Time |
|---|---:|
| Fresh Claude Code run for each task | 15.3 s |
| Warm Claude Code session | **8.2 s** |
| Replay of saved steps (no model call) | **1.5 s** |

**Live waits:** `wait page change` woke when the page changed, with no measurable delay on a 1,000 ms test.

These exclude real-site variability and come from one PC, so they are not a general speed ratio. Re-run them yourself with the scripts in [`benchmarks/`](benchmarks/) and the `stats` command.

## <img src="assets/icons/layers.svg" width="24" align="top"> Live mode

Most of an agent's time goes into model turns, not clicks. Quicker cuts the number of turns:

- **See and act in one turn:** screenshots (`shot`, `zoom`, `marks`, `wshot`) come back inside the MCP reply as images, so the model doesn't spend a turn opening a file.
- **Event-driven waits:** `wait page change`, `wait page "<text>"`, `wait value <css> >= 10`, `wait screen change [x y w h]` return the moment something changes.
- **Reflexes:** the model writes a small Python policy once (`reflex <name> <<END def tick(state): ... END`), and `reflex run <name> [seconds] [rate <n>]` runs it locally with a time limit, an actions-per-second cap and Stop at any time. Good for typing games, puzzles and repetitive steps.
- **Drawing:** `wdraw <css> x y x y / ...` draws on a web canvas through DevTools, even while the window is covered; `drag x y x y ...` drags on the desktop.
- **Real keystrokes:** `type` sends real key presses for keyboard characters, so web apps that check keys (typing tests, games) see normal typing.
- **Timing:** every command's time is logged; `stats` shows p50/p95 per command.

## <img src="assets/icons/terminal.svg" width="24" align="top"> Commands

| Area | Commands |
|---|---|
| Shell and files | `ps` `sh` `cd` `ls` `read` `write` `find` |
| Windows | `open` `wins` `focus` `target` |
| Desktop UI | `see` `click` `fill` `type` `paste` `key` `scroll` `press` `set` `reveal` |
| Seeing | `ocr` `boxes` `shot` `zoom` `marks` `watch` |
| Guide overlays | `answer` `note` `circle` `point` `highlight` `clear` `colors` |
| Speed | `speed deliberate\|balanced\|fast` `pointer instant\|smooth\|slow` |
| Web and Electron | `web` `page` `text` `js` `attach` `wshot` `wdraw` |
| Drawing | `drag` `wdraw` |
| App APIs | `apis` `members` `py` (Code Mode) |
| Flow | `wait` `def` `run` `more` `reflex` `stats` |

Run `python q.py help` for the full sheet. Details: [Desktop guide](docs/DESKTOP.md), [Browser waits](docs/BROWSER-LAB.md).

## <img src="assets/icons/shield.svg" width="24" align="top"> Safety and privacy

- **Stop anytime:** the Stop button or Esc twice within one second cancels the current batch. Quicker checks between commands, during waits and before input.
- **You win:** physical mouse or keyboard activity pauses Quicker's input until you have been still for 0.55 s.
- **Review:** before sending, deleting, overwriting, running code and other sensitive steps, Quicker asks first. Approval unlocks after 3 seconds; no answer in 90 seconds cancels.
- **Limited runs:** panel tasks run Claude Code with only Quicker loaded and allowed.
- **Bypass mode:** choose **Allow always** on a review card to stop the prompts. Turn them back on in the panel under **Settings → Review**. Only you can switch this; the AI has no command for it.
- **Local only:** the service listens on `127.0.0.1` with a token. Watch mode keeps a local cache and does not stream video anywhere.
- **Action log:** `~/.quicker/actions.jsonl` records command names, outcomes and timings.

The review step uses rules of thumb. It cannot catch every sensitive action or stop prompt injection from on-screen content, so watch what your AI does. `py` runs Python with your account's permissions. Windows dictation may send speech to Microsoft.

## <img src="assets/icons/alert.svg" width="24" align="top"> Limits

- Windows only for now.
- No live video feed to the model, unlike Skydive. Watch mode, live waits and reflexes are the closest.
- A model turn still takes about a second, so pure look-think-act loops can't match Skydive's reaction time; reflexes cover the fast parts.
- Stop ends panel tasks and Quicker's actions. For a chat in another AI app, stop the AI in its own window too.
- Quicker runs one batch at a time; other clients wait up to 30 s, then get "busy".
- Admin windows need Quicker to run as admin.
- `paste` and some panel destinations replace your clipboard.

## <img src="assets/icons/git.svg" width="24" align="top"> Contributing

- Issues and pull requests are welcome.

<div align="center">

**If Quicker gives your Windows PC a Skydive-style upgrade, please give it a ⭐ star.**

</div>
