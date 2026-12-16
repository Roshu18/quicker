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

Balanced is the default. Fast shortens visual waits and sends up to 512 characters per input batch. For slow apps, use explicit wait win, wait see or wait still, or the event waits below. Pointer options are instant, smooth and slow. Open checks for a new or retitled matching window, then verifies focus. Where Windows reuses an unchanged window or blocks activation, inspect wins and use focus with the window ID. Use target off to release a pin.

Watching starts only on request. It refreshes a foreground UI cache locally up to about three times per second. The cache expires after 550 ms. Use see! to force a fresh read. The changes option adds a rolling queue of 12 bounding rectangles sampled on the primary display. Read drains the queue and returns zoom coordinates. It does not stream video to the model. Use watch off when finished.

## Live tasks: event waits and reflexes

Over MCP, an image command (shot, elastic, marks, zoom, wshot) returns the picture inline in the same reply, so the AI sees it without a second call to read the file. The file path stays in the text for q.py users. Inline copies above about 200 KB are re-encoded as JPEG, and scaled only if that is not enough; the reply then says how the coordinates changed.

Event waits block until something changes, instead of the AI polling:

~~~text
wait page change 20
wait page "Your turn" 30
wait value #score >= 10
wait screen change 100 200 400 300 15
~~~

Page waits use a MutationObserver in the page plus input events, so they wake within one page event. Screen waits compare coarse 64-pixel tiles, like watch changes, about every 15 ms plus capture time, and reply with the changed box as zoom coordinates. A wait for the next change starts after the batch's own actions settle. Every wait ends at its timeout (10 s for text, 30 s for changes, at most 120 s) and at Stop or double Esc. While a wait or reflex runs, the daemon serves no other batch.

A reflex is a small Python policy that Quicker runs locally in a loop, so the AI is not consulted for every step:

~~~text
reflex clicker <<END
def tick(state):
    if "Ready" in look("text"):
        act("click w3", pre=lambda: "Ready" in look("text"))
    else:
        look("wait page change 5")
END
reflex run clicker 60 rate 5
~~~

The AI defines tick(state) and optionally setup(state). Inside, look() runs observation commands, act() runs input commands and first calls pre() to re-check fresh state right before sending (a false result skips the action), q() runs any allowed commands, sleep() waits and done("reason") ends the run. Like any batch, an act() that ends in an action settles and reads what changed; end its script with ; done when the reflex does not need that reply. Run limits default to 120 seconds and 10 actions per second; the hard caps are 30 minutes and 30 actions per second, and excess actions wait for their turn. A reflex cannot run py, ps, sh, js, write, open, filepick, attach, answer, def, run or another reflex through q(). The run ends with one line: why it stopped, ticks, actions, skipped actions and seconds, after the last 20 printed lines.

Starting a reflex asks for review and the card shows its full code and limits. Sensitive actions inside it still ask for review; declining ends the reflex. Stop or double Esc ends it between any two lines of its code and inside every wait, within about 0.1 s. Physical input still pauses reflex input until 550 ms of quiet. Like py, reflex code runs with your account permissions and is not sandboxed: Python can import other modules or call Windows directly, and a blocking call such as time.sleep or a long network read delays Stop until it returns. Use the provided sleep. Reflex actions are logged with the reflex name.

stats prints p50 and p95 milliseconds per verb, and per batch as (batch), from the local log.

## Control and privacy

Stop or double Esc within one second cancels the active Quicker batch. Double Esc is ignored while editing the panel draft. The daemon checks between commands, during waits and before input. Physical keyboard or mouse activity delays further input until 550 ms of quiet. Stop does not reverse work, interrupt arbitrary code or end Claude's turn. Stop the AI in its own window to prevent new calls.

Review asks before flagged controls, coordinates, Enter, deletion keys, overwrites, code execution and other sensitive commands. Three seconds must pass before approval. A refusal or 90-second timeout aborts the batch. These are heuristics. They cannot reliably recognize every sensitive action or prevent prompt injection. Quicker executes approved code with your account permissions.

The panel counts Quicker script calls across clients from handoff to an answer, Stop or 30 minutes. One batch counts once. The default review interval is 12 calls. This counter measures neither model calls nor plan usage. Reopen the panel to see elapsed time and call count.

Preferences live in ~/.quicker/preferences.json. Reset preferences clears saved settings and the in-memory draft. Edit instructions opens ~/.quicker/instructions.md, which an MCP client can read with rules. The local actions.jsonl log records command verbs, outcome, elapsed milliseconds and timestamps, one total per batch and the reflex name for reflex actions. It rotates at about 2 MB. Existing macros, instructions, logs and chat history are independent of preference reset.

## Validation

Run python -m pytest -q and python -m benchmarks.desktop_speed from the Quicker folder. The benchmark compares grayscale outputs across every RGB triple and times synthetic 1080p frames. It excludes application, display capture, network and model time.
