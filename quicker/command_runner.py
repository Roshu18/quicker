import contextlib
import io
import traceback

from quicker.action_followup import Surface, look_after, settle, surface_acted_on
from quicker.script_parser import Command, ScriptSyntaxError, parse_script
from quicker.session import Session
from quicker.adapters.com_objects import create_object, list_members
from quicker.verbs import browser_verbs, screen_verbs, software_verbs, system_verbs, vision_verbs

MAX_MACRO_DEPTH = 5
AGENT_CODE_NAME = "<agent>"
SUCCESS_REPLY = "ok"

CHEAT_SHEET = """quicker: one call = many cmds split by ; (stops at first error). Silent cmds = success.
SHELL ps <powershell> | sh <cmd.exe> | cd <dir> | pwd | ls [dir] | find <glob> [dir]
FILE  read <path> [from] [count] | write <path> "<text>"  (multi-line: write a.py <<END ... END; also paste)
APPS  open <app|file|url> | wins (*=active) | focus <title|id> | target <title|id> (pin, no focus)
DESK  see (UI of active window, delta) | see! (full) -> lines "<ref> <role> <name> [=value]"
      click <ref>|<text>|<x y> | rclick | dclick | fill <ref> <text> | type <text> | paste <text> | key ctrl+s enter ...
      scroll [-5] [x y]
SEE   ocr (screen text as clickable o<ref> lines, delta) | ocr! | click "<text>" also uses OCR
      boxes (vision: controls an app hides or draws itself, as clickable v<ref>) | boxes!
      elastic (screenshot with empty space cut out, native-res text; often 2-5x fewer tokens) | iclick <x y> on it
      shot (image of target window: 1st full, then only changed regions, = if none) | shot! | shot screen
      zoom <x y w h> (sharp crop) | marks (image with ref labels) | add <x y w h> to shot/ocr for a region
APP   attach <window> [restart] (DOM of an Electron app or Chrome: page/click w<ref> then work on it) | detach
WEB   web <url> (own Chrome) | page (delta) | page! | text | js <expr> | back
      click w<ref> | fill w<ref> <text> | wtype <text> | wkey enter|tab|esc|down
WAIT  wait win|page|see <text> (polls up to 10s) | wait still | wait <sec> (rarely needed)
MORE  more <n> (rest of cut output) | def <name> "<script with $1 $2>" | run <name> [args] | macros
APIS  apis <words> [com|url|app|cli] (search 2k+ app APIs on this PC) | members <ProgID> [filter]
      reveal "<text>" (find an item scrolled out of a long list, realize it, scroll it into view)
      press <ref|text> (invoke button/toggle/select, no mouse, works behind other windows) | set <ref> <text>
CODE  py <<END ...python... END  runs locally; q("<cmds>") returns their output; only print() comes back
      in py: com("Excel.Application") calls an app's own API directly; members(obj, "filter") lists it
AUTO  every action waits until the screen/DOM settles (no sleeps needed); a batch ending in an action
      returns "after:" = what changed. End a batch with done to skip it. value <ref> reads a field's text.
Delta lines: +new/changed, -removed refs, = unchanged. Icon buttons read "btn [icon] left of <name>"."""


class CommandRunner:
    def __init__(self) -> None:
        self.session = Session()
        self.verbs = {**system_verbs.VERBS, **screen_verbs.VERBS, **browser_verbs.VERBS, **vision_verbs.VERBS, **software_verbs.VERBS,
                      "help": self.show_help, "more": self.show_more, "def": self.define_macro,
                      "run": self.run_macro, "macros": self.list_macros, "py": self.run_python,
                      "done": self.finish_quietly}
        self.macro_depth = 0

    def run_script(self, script: str) -> str:
        try:
            commands = parse_script(script)
        except ScriptSyntaxError as error:
            return f"!syntax: {error}"
        outputs: list[str] = []
        last_surface = Surface.NONE
        for index, command in enumerate(commands, start=1):
            try:
                output = self.run_command(command)
                last_surface = surface_acted_on(command)
                settle(self.session, last_surface)
            except Exception as error:
                outputs.append(f"!{index} {command.verb}: {type(error).__name__}: {error}")
                return "\n".join(outputs)
            if output:
                outputs.append(self.session.budget.fit(output))
        if last_surface is not Surface.NONE:
            outputs.append(self.session.budget.fit(look_after(self.session, last_surface)))
        return "\n".join(outputs) if outputs else SUCCESS_REPLY

    def run_python(self, session: Session, command: Command) -> str:
        printed = io.StringIO()
        namespace = {"q": self.run_script, "session": session, "com": create_object, "members": list_members}
        try:
            with contextlib.redirect_stdout(printed):
                exec(compile(command.rest_after_verb(), AGENT_CODE_NAME, "exec"), namespace)
        except Exception as error:
            raise RuntimeError(f"line {agent_code_line(error)}: {type(error).__name__}: {error}\n{printed.getvalue()}".rstrip()) from error
        return printed.getvalue().rstrip()

    def finish_quietly(self, _: Session, __: Command) -> str:
        return ""

    def run_command(self, command: Command) -> str:
        if command.verb not in self.verbs:
            raise KeyError("unknown verb; try help")
        return self.verbs[command.verb](self.session, command)

    def show_help(self, _: Session, __: Command) -> str:
        return CHEAT_SHEET

    def show_more(self, session: Session, command: Command) -> str:
        return session.budget.take_overflow(int(command.arguments[0]))

    def define_macro(self, session: Session, command: Command) -> str:
        session.save_macro(command.arguments[0], " ".join(command.arguments[1:]))
        return ""

    def list_macros(self, session: Session, _: Command) -> str:
        return "\n".join(f"{name}: {script}" for name, script in session.macros.items()) or "(none)"

    def run_macro(self, session: Session, command: Command) -> str:
        script = session.macros.get(command.arguments[0])
        if script is None:
            raise KeyError(f"no macro {command.arguments[0]}")
        if self.macro_depth >= MAX_MACRO_DEPTH:
            raise RecursionError("macros nested too deep")
        for position, value in enumerate(command.arguments[1:], start=1):
            script = script.replace(f"${position}", value)
        self.macro_depth += 1
        try:
            output = self.run_script(script)
        finally:
            self.macro_depth -= 1
        if output.startswith("!") or "\n!" in output:
            raise RuntimeError(output)
        return "" if output == SUCCESS_REPLY else output


def agent_code_line(error: Exception) -> int:
    frames = [frame for frame in traceback.extract_tb(error.__traceback__) if frame.filename == AGENT_CODE_NAME]
    return frames[-1].lineno if frames else 0
