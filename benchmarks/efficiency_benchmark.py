import sys
import time
from pathlib import Path

import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from q import send_with_autostart

ENCODING = tiktoken.get_encoding("cl100k_base")
FULL_WINDOW_SCREENSHOT_TOKENS = 1196


def count_tokens(text: str) -> int:
    return len(ENCODING.encode(text))


def timed(script: str) -> tuple[str, float]:
    started = time.perf_counter()
    reply = send_with_autostart(script)
    return reply, time.perf_counter() - started


def compare_round_trips() -> None:
    send_with_autostart("focus calculator; see!")
    old_actions, old_action_seconds = timed("click Clear; wait 1; click Nine; wait 1; click Multiply by; wait 1; click Six; wait 1; click Equals; wait 1; done")
    old_look, old_look_seconds = timed("see")
    new_reply, new_seconds = timed("click Clear; click Nine; click Multiply by; click Six; click Equals")
    print(f"calculator 9x6   old: 2 calls, {old_action_seconds + old_look_seconds:.2f}s, {count_tokens(old_actions) + count_tokens(old_look)} tok"
          f"   new: 1 call, {new_seconds:.2f}s, {count_tokens(new_reply)} tok")


def compare_code_mode() -> None:
    names = {"1": "One", "0": "Zero", "2": "Two", "4": "Four"}
    calls = ["click Clear; done"] + [f"click {names[digit]}; done" for digit in "1024"] + ["click Divide by; click Two; click Equals; done", "see"]
    started = time.perf_counter()
    old_tokens = sum(count_tokens(send_with_autostart(call)) for call in calls)
    old_seconds = time.perf_counter() - started
    program = ("py <<END\nnames = {'1': 'One', '0': 'Zero', '2': 'Two', '4': 'Four'}\nq('click Clear; done')\n"
               "for digit in '1024':\n    q(f'click {names[digit]}; done')\nq('click Divide by; click Two; click Equals; done')\n"
               "print([l for l in q('see!').splitlines() if 'Display is' in l][0].split('is ')[1])\nEND")
    reply, new_seconds = timed(program)
    print(f"1024/2 workflow  old: {len(calls)} calls, {old_seconds:.2f}s, {old_tokens} tok"
          f"   new (py): 1 call, {new_seconds:.2f}s, {count_tokens(reply)} tok -> {reply!r}")


def compare_reading_and_icons() -> None:
    send_with_autostart("focus Icon toolbar test; see!")
    value_reply = send_with_autostart('value "Draft"')
    icon_lines = [line for line in send_with_autostart("see!").splitlines() if "[icon]" in line]
    print(f"read editor text  old: screenshot ~{FULL_WINDOW_SCREENSHOT_TOKENS} tok   new: value {count_tokens(value_reply)} tok")
    print(f"find icon button  old: screenshot ~{FULL_WINDOW_SCREENSHOT_TOKENS} tok   new: see line {count_tokens(icon_lines[0])} tok ({icon_lines[0]!r})")


if __name__ == "__main__":
    compare_round_trips()
    compare_code_mode()
    compare_reading_and_icons()
