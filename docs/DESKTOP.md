# Quicker 1.3 for Windows

Open quicker_panel.pyw with Python 3.12. The panel can also be launched from Quicker Panel.lnk. Ctrl + Space hides or reveals the panel. If busy, Quicker tries Ctrl + Alt + Space. Use the tray icon to bring it back or quit. Rerunning the shortcut also reveals an existing panel. Drag the header or the sprout to reposition. Closing with × keeps your draft in memory.

## Using the compact bar

1. Click the field or start typing to expand the composer. Shift + Enter inserts a line break. Escape collapses a blank composer. The plus menu includes Restore last prompt, Clear drawings and Stop.
2. Choose Ask for a plain question, Guide for pointing or Act for desktop work. The latter two include instructions for a Quicker-enabled AI. To get a card in any connected chat, ask the AI to show its answer on screen with Quicker.
3. Choose a destination. Any AI copies your prompt. A web destination copies the prompt and opens its home page. Paste with Ctrl + V, review it and send in the chat. Copy replaces the clipboard. The optional Claude Desktop integration opens a prefilled chat through a link. Avoid secrets in links.
4. The microphone or Ctrl + D switches to Windows dictation after a consent prompt. Windows may send speech to Microsoft. Click the waveform to mute. Hiding the panel also stops listening. Partial phrases appear under the field and finished phrases enter the draft. The helper needs Windows speech, a compatible language and Windows SDK 10 metadata. Win + H in the field is a fallback.

## Giving an AI computer controls

Use Settings → Connect an AI and pick JSON, TOML or VS Code. Copy the entry into the existing configuration of a client that supports local stdio MCP, then reconnect the client. Keep other server entries intact. The command and argument point at the active Python interpreter and Quicker installation. No API key, network endpoint or particular AI vendor is required by Quicker.

The panel is a launcher. Opening a chat website does not give it desktop access. Your client chooses its model, authorizes tools and handles follow-ups. Modes are prompt instructions, not permission boundaries. Only an answer command from a connected tool produces a desktop reply.

## Quicker scripts

~~~text
answer "Press Ctrl + Shift + T to reopen a closed tab."
note 420 240 "Use the account menu"
circle 760 300
point 530 230
highlight 140 260 210 52
clear
colors #F6F3ED #202123
speed fast
pointer smooth
watch on
see
see!
watch changes
watch read
watch off
~~~

Coordinates use physical screen pixels. Point and circle also accept desktop refs or a quoted control name after see. Use × on any drawing to dismiss just that drawing. A new answer replaces the previous one. Cards have a draggable header. Use clear to remove everything.

Balanced is the default. Fast shortens visual waits and sends up to 512 characters per input batch. For slow apps, use explicit wait win, wait see or wait still. Pointer options are instant, smooth and slow. Open checks for a new or retitled matching window, then verifies focus. Where Windows reuses an unchanged window or blocks activation, inspect wins and use focus with the window ID. Use target off to release a pin.

Watching starts only on request. It refreshes a foreground UI cache locally up to about three times per second. The cache expires after 550 ms. Use see! to force a fresh read. The changes option adds a rolling queue of 12 bounding rectangles sampled on the primary display. Read drains the queue and returns zoom coordinates. It does not stream video to the model. Use watch off when finished.

## Control and privacy

Stop or double Esc within one second cancels the active Quicker batch. Double Esc is ignored while editing the panel draft. The daemon checks between commands, during waits and before input. Physical keyboard or mouse activity delays further input until 550 ms of quiet. Stop does not reverse work, interrupt arbitrary code or end Claude's turn. Stop the AI in its own window to prevent new calls.

Review asks before flagged controls, coordinates, Enter, deletion keys, overwrites, code execution and other sensitive commands. Three seconds must pass before approval. A refusal or 90-second timeout aborts the batch. These are heuristics. They cannot reliably recognize every sensitive action or prevent prompt injection. Quicker executes approved code with your account permissions.

The panel counts Quicker script calls across clients from handoff to an answer, Stop or 30 minutes. One batch counts once. The default review interval is 12 calls. This counter measures neither model calls nor plan usage. Reopen the panel to see elapsed time and call count.

Preferences live in ~/.quicker/preferences.json. Reset preferences clears saved settings and the in-memory draft. Edit instructions opens ~/.quicker/instructions.md, which an MCP client can read with rules. The local actions.jsonl log records command verbs, outcome, elapsed milliseconds and timestamps. It rotates at about 2 MB. Existing macros, instructions, logs and chat history are independent of preference reset.

## Validation

Run python -m pytest -q and python -m benchmarks.desktop_speed from the Quicker folder. The benchmark compares grayscale outputs across every RGB triple and times synthetic 1080p frames. It excludes application, display capture, network and model time.
