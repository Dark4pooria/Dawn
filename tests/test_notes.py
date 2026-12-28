import time
import unittest

from engine.notes import plain


class NotesTests(unittest.TestCase):
    def test_headings_points_and_paragraphs(self):
        self.assertEqual(plain("## What's Changed ##\r\n\r\n\r\n* One\r\n  - Below it\r\n+ Two\r\n\r\nThanks!\r\n"),
                         "# What's Changed\n\n- One\n  - Below it\n- Two\n\nThanks!")

    def test_points_that_all_stand_further_in_are_not_below_anything(self):
        self.assertEqual(plain("Changes\n  * One\n  * Two\n    * Below two"), "Changes\n- One\n- Two\n  - Below two")

    def test_marks_inside_a_line(self):
        for written, shown in {
            "**Bold**, *slanted*, _this too_ and ~~gone~~": "Bold, slanted, this too and gone",
            "Fixed `__init__` and my_file_name.txt": "Fixed __init__ and my_file_name.txt",
            "See [the guide](https://example.com/a) now": "See the guide now",
            "- [`4fc3a1b`](https://example.com/c/4fc3a1b) Faster": "- 4fc3a1b Faster",
            "![shot](https://example.com/a.png) Look": "Look",
            "Fix by @someone in https://github.com/a/b/pull/12": "Fix by @someone in #12",
            "- [x] Done": "- Done",
            "> Quoted": "Quoted",
            "3 &lt; 5 \\*really\\*": "3 < 5 *really*",
            "**Fixes:**": "# Fixes:",
            "> [!NOTE]": "# Note",
            "| Key | Does |": "Key · Does",
            "1. First": "1. First",
        }.items():
            self.assertEqual(plain(written), shown, written)

    def test_what_says_nothing_is_left_out(self):
        for written in ("", "\n\n", "---", "|---|:-:|", "<!-- hidden -->", "<!-- never closed", "![only a picture](https://example.com/a.png)",
                        "**Full Changelog**: https://github.com/a/b/compare/v1...v2"):
            self.assertEqual(plain(written), "", written)

    def test_web_code_becomes_plain_lines(self):
        self.assertEqual(plain('<h2 align="center">New</h2><ul><li>One</li><li>Two <b>bold</b></li></ul><img\nsrc="x.png"><br>End <config> stays'),
                         "# New\n\n- One\n\n- Two bold\n\nEnd <config> stays")
        self.assertEqual(plain("<script>alert(1)</script>"), "alert(1)")

    def test_code_blocks_stay_as_they_are(self):
        self.assertEqual(plain("```ini\nkey = *value*\n```\n*after*"), "key = *value*\nafter")

    def test_long_notes_are_cut_at_the_end_of_a_line(self):
        cut = plain("\n".join(f"- point {i}" for i in range(500)), room=100)
        self.assertLessEqual(len(cut), 102)
        self.assertTrue(cut.endswith("\n…"))
        self.assertRegex(cut.split("\n")[-2], r"^- point \d+$")
        self.assertTrue(plain("word " * 100, room=50).endswith("…"))

    def test_odd_notes_do_not_keep_dawn_busy(self):
        for odd in ("[x](", "![", "<!--", "**", "*a ", "_a ", "<a ", "`", "[", "- ", "> ", "|", "#", " ", "\\", "https://github.com/a/b/pull/"):
            start = time.perf_counter()
            plain(odd * 60_000)
            self.assertLess(time.perf_counter() - start, 1, repr(odd))
