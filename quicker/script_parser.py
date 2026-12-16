import re
from dataclasses import dataclass

COMMAND_SEPARATORS = (";", "\n")
QUOTE_CHARACTERS = ('"', "'")
BLOCK_PLACEHOLDER = "\x00"
TEXT_BLOCK_PATTERN = re.compile(r"<<(\w+)\r?\n(.*?)\r?\n\1\b", re.DOTALL)
BLOCK_REFERENCE_PATTERN = re.compile(BLOCK_PLACEHOLDER + r"(\d+)" + BLOCK_PLACEHOLDER)
BRACKET_DEPTH_CHANGE ={"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}


@dataclass(frozen=True)
class Command:
    verb: str
    arguments: tuple[str, ...]
    raw_text: str

    def rest_after_verb(self) -> str:
        return self.raw_text[len(self.verb):].strip()

    def literal_text(self) -> str:
        """Text after the verb with its spacing kept; quotes are removed only when they wrap all of it."""
        text = self.raw_text[len(self.verb):].lstrip()
        quoted = text.strip()
        if len(quoted) >= 2 and quoted[0] in QUOTE_CHARACTERS and quoted.find(quoted[0], 1) == len(quoted) - 1:
            return quoted[1:-1]
        return text


class ScriptSyntaxError(ValueError):
    pass


def parse_script(script: str) -> list[Command]:
    script, blocks = extract_text_blocks(script)
    commands = [command for command in map(parse_command, split_commands(script)) if command]
    return [restore_text_blocks(command, blocks) for command in commands]


def extract_text_blocks(script: str) -> tuple[str, list[str]]:
    blocks: list[str] = []

    def replace_with_placeholder(match: re.Match) -> str:
        blocks.append(match.group(2))
        return f"{BLOCK_PLACEHOLDER}{len(blocks) - 1}{BLOCK_PLACEHOLDER}"

    return TEXT_BLOCK_PATTERN.sub(replace_with_placeholder, script), blocks


def restore_text_blocks(command: Command, blocks: list[str]) -> Command:
    if not blocks:
        return command

    def restore(text: str) -> str:
        return BLOCK_REFERENCE_PATTERN.sub(lambda match: blocks[int(match.group(1))], text)

    return Command(command.verb, tuple(map(restore, command.arguments)), restore(command.raw_text))


def split_commands(script: str) -> list[str]:
    pieces: list[str] = []
    current: list[str] = []
    open_quote = ""
    bracket_depth = 0
    for character in script:
        open_quote = track_quote(open_quote, character)
        if not open_quote:
            bracket_depth = max(0, bracket_depth + BRACKET_DEPTH_CHANGE.get(character, 0))
        if character in COMMAND_SEPARATORS and not open_quote and bracket_depth == 0:
            pieces.append("".join(current))
            current = []
            continue
        current.append(character)
    if open_quote:
        raise ScriptSyntaxError(f"unclosed quote {open_quote}")
    pieces.append("".join(current))
    # Keep trailing spaces: type and paste send them (type "hello " and type hello ; both end in a space).
    return [piece.lstrip().rstrip("\r\n") for piece in pieces if piece.strip()]


def track_quote(open_quote: str, character: str) -> str:
    if character not in QUOTE_CHARACTERS:
        return open_quote
    if not open_quote:
        return character
    return "" if character == open_quote else open_quote


def parse_command(text: str) -> Command | None:
    words = split_words(text)
    if not words:
        return None
    verb = words[0].lower()
    raw_text = verb + text[len(text.split(None, 1)[0]):]
    return Command(verb=verb, arguments=tuple(words[1:]), raw_text=raw_text)


def split_words(text: str) -> list[str]:
    words: list[str] = []
    current: list[str] = []
    open_quote = ""
    has_word = False
    for character in text:
        if character in QUOTE_CHARACTERS and (not open_quote or character == open_quote):
            open_quote = "" if open_quote else character
            has_word = True
            continue
        if character.isspace() and not open_quote:
            if has_word:
                words.append("".join(current))
            current, has_word = [], False
            continue
        current.append(character)
        has_word = True
    if has_word:
        words.append("".join(current))
    return words
