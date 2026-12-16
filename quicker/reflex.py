"""Reflexes: a model-written Python policy that Quicker runs in a local loop, so the model is not in the inner loop.

The code runs in the daemon with your permissions, like py. This is not a sandbox: Python can import anything.
What the runner adds is a hard time limit, an actions-per-second cap, Stop/double-Esc between any two lines and
inside every wait, a deny list for q(), the normal review card for sensitive actions, and a summary at the end.
"""

import contextlib
import io
import sys
import time

from quicker import control, review
from quicker.script_parser import ScriptSyntaxError, parse_script

REFLEX_CODE_NAME = "<reflex>"
DEFAULT_SECONDS = 120
MAX_SECONDS = 1800
DEFAULT_RATE = 10
MAX_RATE = 30
MIN_TICK_SECONDS = 0.005
STOP_CHECK_SECONDS = 0.02
MAX_CONSECUTIVE_ERRORS = 5
KEPT_OUTPUT_LINES = 20
# Input verbs count against the rate cap. Verbs a reflex may never run through q(): code, files, apps, macros.
ACTION_VERBS = review.INPUT | {"wdraw", "back", "iclick", "type!", "key!", "paste!"}
DENIED_VERBS = {"py", "ps", "sh", "js", "reflex", "write", "open", "filepick", "attach", "def", "run", "answer"}
USAGE = ("reflex <name> <<END ...python with def tick(state)... END | reflex run <name> [seconds] [rate <n>] | "
         "reflex list | reflex stop")


class Halt(BaseException):
    """Ends a reflex. BaseException, so a policy's `except Exception` cannot swallow Stop or the time limit."""


class Done(Halt):
    pass


def handle(runner, session, command) -> str:
    arguments = command.arguments
    if not arguments:
        raise ValueError(USAGE)
    action = arguments[0]
    if action == "list":
        return "\n".join(f"{name}: {len(code.splitlines())} lines" for name, code in reflexes(session).items()) or "(none)"
    if action == "stop":
        # A running reflex holds the daemon, so this only arrives when none runs. q.py and the panel send Stop.
        return "no reflex running (to stop one, send stop or press Esc twice)"
    if action == "run":
        if len(arguments) < 2:
            raise ValueError(USAGE)
        seconds, rate = run_limits(arguments[2:])
        return Reflex(runner, arguments[1], code_of(session, arguments[1]), seconds, rate).run()
    if len(arguments) != 2 or "def tick" not in arguments[1]:
        raise ValueError(USAGE)
    compile(arguments[1], REFLEX_CODE_NAME, "exec")  # report syntax errors now, not at run time
    reflexes(session)[action] = arguments[1]
    return f"reflex {action} saved; run it with: reflex run {action} [seconds] [rate <n>]"


def reflexes(session) -> dict:
    if not isinstance(getattr(session, "reflexes", None), dict):
        session.reflexes = {}
    return session.reflexes


def code_of(session, name: str) -> str:
    code = reflexes(session).get(name)
    if code is None:
        raise KeyError(f"no reflex {name}; define it with reflex {name} <<END ... END")
    return code


def run_limits(options) -> tuple[float, float]:
    """[seconds] [rate <n>[/s]] -> clamped to the hard caps."""
    seconds, rate, options = DEFAULT_SECONDS, DEFAULT_RATE, list(options)
    while options:
        word = options.pop(0)
        if word == "rate" and options:
            rate = float(options.pop(0).removesuffix("/s"))
        elif word == "for" and options:
            seconds = float(options.pop(0))
        else:
            seconds = float(word)
    if seconds <= 0 or rate <= 0:
        raise ValueError("seconds and rate must be positive")
    return min(seconds, MAX_SECONDS), min(rate, MAX_RATE)


def review_details(session, command) -> str:
    """What the review card shows for reflex run: the limits and the full code."""
    arguments = command.arguments
    if len(arguments) >= 2 and arguments[0] == "run":
        code = reflexes(session).get(arguments[1], "(not defined)")
        seconds, rate = run_limits(arguments[2:])
        return f"{command.raw_text}\nlimit {seconds:g}s, at most {rate:g} actions/s\n\n{code}"
    return command.raw_text


def count_actions(script: str) -> tuple[int, set]:
    try:
        commands = parse_script(script)
    except ScriptSyntaxError:
        return 0, set()
    verbs = {command.verb for command in commands}
    return sum(command.verb in ACTION_VERBS for command in commands), verbs & DENIED_VERBS


class Reflex:
    def __init__(self, runner, name: str, code: str, seconds: float, rate: float) -> None:
        self.runner, self.name, self.code = runner, name, code
        self.seconds, self.rate = seconds, rate
        self.iterations = self.actions = self.skipped = self.errors = 0
        self.next_slot = 0.0
        self.started = self.deadline = 0.0
        self.why = ""

    # Helpers the policy sees -------------------------------------------------------------------------------
    def q(self, script: str) -> str:
        actions, denied = count_actions(script)
        if denied:
            raise PermissionError(f"not allowed in a reflex: {' '.join(sorted(denied))}")
        self.throttle(actions)
        return self.send(script, actions)

    def look(self, script: str) -> str:
        actions, denied = count_actions(script)
        if actions or denied:
            raise PermissionError("look() only observes; use act() or q() for input")
        return self.send(script, 0)

    def act(self, script: str, pre=None):
        """Run an action, but first re-check fresh state with pre() right before sending. Skipped -> None."""
        actions, denied = count_actions(script)
        if denied:
            raise PermissionError(f"not allowed in a reflex: {' '.join(sorted(denied))}")
        self.throttle(actions)
        if pre is not None and not pre():
            self.skipped += 1
            return None
        return self.send(script, actions)

    def done(self, why: str = "done") -> None:
        raise Done(why)

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    # Runner ------------------------------------------------------------------------------------------------
    def throttle(self, actions: int) -> None:
        """Hold actions to the rate cap. Waiting goes through control.sleep, so Stop still ends it."""
        if not actions:
            return
        now = time.monotonic()
        start = max(now, self.next_slot)
        if start > now:
            control.sleep(start - now)
        self.next_slot = start + actions / self.rate

    def send(self, script: str, actions: int) -> str:
        output = self.runner.run_nested(script)
        self.actions += actions
        # A wait that times out is normal in a loop that waits for events; it is not a failure.
        failed = (output.startswith("!") or "\n!" in output) and "TimeoutError:" not in output
        if "review declined" in output:
            raise Done("review declined")
        self.errors = self.errors + 1 if failed else 0
        if self.errors >= MAX_CONSECUTIVE_ERRORS:
            raise Done(f"{MAX_CONSECUTIVE_ERRORS} failed commands in a row: {output.strip()[-160:]}")
        return output

    def run(self) -> str:
        printed = io.StringIO()
        state: dict = {}
        namespace = {"q": self.q, "look": self.look, "act": self.act, "done": self.done, "sleep": control.sleep,
                     "elapsed": self.elapsed, "state": state, "__name__": "reflex"}
        self.started = time.monotonic()
        self.deadline = self.started + self.seconds
        previous_trace, previous_deadline = sys.gettrace(), getattr(control.local, "deadline", None)
        previous_name = getattr(control.local, "reflex", None)
        control.local.deadline, control.local.reflex = self.deadline, self.name
        try:
            with contextlib.redirect_stdout(printed):
                sys.settrace(self.tracer())
                try:
                    exec(compile(self.code, REFLEX_CODE_NAME, "exec"), namespace)
                    tick = namespace.get("tick")
                    if not callable(tick):
                        raise ValueError("define tick(state); it runs in a loop until done(), the limit or Stop")
                    if callable(namespace.get("setup")):
                        namespace["setup"](state)
                    while True:
                        self.halt_if_needed()
                        self.iterations += 1
                        if tick(state) == "done":
                            raise Done("done")
                        control.sleep(MIN_TICK_SECONDS)
                finally:
                    sys.settrace(previous_trace)
        except Done as finished:
            self.why = str(finished) or "done"
        except Halt as halted:
            self.why = str(halted)
        except InterruptedError:
            self.why = "stopped by user"
        except control.TimeLimit:
            self.why = "time limit"
        except Exception as error:
            self.why = f"error line {reflex_line(error)}: {type(error).__name__}: {error}"
        finally:
            control.local.deadline, control.local.reflex = previous_deadline, previous_name
        interrupted = self.why == "stopped by user"
        summary = (f"reflex {self.name}: {self.why}; {self.iterations} ticks, {self.actions} actions"
                   f"{f', {self.skipped} skipped by pre-check' if self.skipped else ''}, {self.elapsed():.1f}s")
        lines = printed.getvalue().rstrip().splitlines()[-KEPT_OUTPUT_LINES:]
        if interrupted:
            raise InterruptedError("stopped by user; " + summary)
        return "\n".join([*lines, summary])

    def halt_if_needed(self) -> None:
        if hasattr(control.local, "generation") and control.local.generation != control.generation():
            raise Halt("stopped by user")
        if time.monotonic() > self.deadline:
            raise Halt("time limit")

    def tracer(self):
        """Check Stop and the time limit between the policy's own lines, so loops without q() still end."""
        last = time.monotonic()

        def line(frame, event, _):
            nonlocal last
            if event == "line" and time.monotonic() - last >= STOP_CHECK_SECONDS:
                last = time.monotonic()
                self.halt_if_needed()
            return line

        return lambda frame, event, _: line if frame.f_code.co_filename == REFLEX_CODE_NAME else None


def reflex_line(error: Exception) -> int:
    import traceback

    frames = [frame for frame in traceback.extract_tb(error.__traceback__) if frame.filename == REFLEX_CODE_NAME]
    return frames[-1].lineno if frames else 0
