import unittest

from quicker.script_parser import ScriptSyntaxError, parse_script


class ScriptParserTest(unittest.TestCase):
    def test_splits_on_semicolons_and_newlines(self) -> None:
        verbs = [command.verb for command in parse_script("see; click 3\nkey enter")]
        self.assertEqual(verbs, ["see", "click", "key"])

    def test_keeps_quoted_separators(self) -> None:
        command = parse_script('fill w2 "a; b"')[0]
        self.assertEqual(command.arguments, ("w2", "a; b"))

    def test_keeps_separators_inside_brackets(self) -> None:
        commands = parse_script("js (() => { let a = 1; return a })(); page")
        self.assertEqual([command.verb for command in commands], ["js", "page"])
        self.assertEqual(commands[0].rest_after_verb(), "(() => { let a = 1; return a })()")

    def test_text_block_keeps_raw_content(self) -> None:
        code = "<p class=\"x\">it's; {done}</p>\nconsole.log('\\n')"
        commands = parse_script(f"write index.html <<END\n{code}\nEND\n; open index.html")
        self.assertEqual(commands[0].arguments, ("index.html", code))
        self.assertEqual(commands[1].verb, "open")

    def test_unclosed_quote_is_an_error(self) -> None:
        with self.assertRaises(ScriptSyntaxError):
            parse_script('type "oops')


if __name__ == "__main__":
    unittest.main()
