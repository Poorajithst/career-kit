"""The /setup command (.claude/commands/setup.md), the kit's CLAUDE.md and the README's setup section: every setup
section is covered, they name only real commands, engine files and setup_write.py flags, they hold no person or
field value, and they keep the password rule."""
import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import yaml  # noqa: E402

import paths  # noqa: E402
import setup_write  # noqa: E402
from _docs import commands_in, ct_commands, engine_paths_in, shape_problems  # noqa: E402
from kitsetup.answers import SECTION_ORDER  # noqa: E402

SETUP = paths.ROOT / ".claude" / "commands" / "setup.md"
CLAUDE = paths.ROOT / "CLAUDE.md"
README = paths.ROOT / "README.md"
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
SETUP_WRITE_CALL = re.compile(r"setup_write\.py[^\n`]*")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z-]*")


def read(path):
    return path.read_text(encoding="utf-8")


def flat(text: str) -> str:
    """The text with every run of whitespace (line breaks included) as one space, so a phrase may wrap."""
    return " ".join(text.split())


def section(text: str, start: str, end: str) -> str:
    """The part of `text` from the heading `start` up to the heading `end`."""
    return text.split(start, 1)[1].split(end, 1)[0]


def docs():
    return [SETUP, CLAUDE, README]


def setup_write_flags(text: str) -> set[str]:
    """Every --flag written after `setup_write.py` on the same line (up to the end of a code span)."""
    return {f for call in SETUP_WRITE_CALL.findall(text) for f in FLAG.findall(call)}


def parser_accepts(flag: str) -> bool:
    """True when setup_write's own argument parser takes `flag` (given one value, in case it needs one)."""
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            setup_write._args([flag, "x"])
        except SystemExit:
            return False
    return True


class SetupCommandTest(unittest.TestCase):
    def test_files_exist_with_frontmatter(self):
        for path in docs():
            self.assertTrue(path.is_file(), f"{path.name} missing")
        m = FRONTMATTER.match(read(SETUP))
        self.assertIsNotNone(m, "setup.md needs frontmatter")
        meta = yaml.safe_load(m.group(1))
        self.assertTrue(str(meta.get("description") or "").strip())
        self.assertIn("$ARGUMENTS", read(SETUP))

    def test_every_section_covered(self):
        text = read(SETUP)
        for name in (*SECTION_ORDER, "data"):
            self.assertRegex(text, rf"\*\*{name}\*\*|`/setup {name}`|^#+ .*\b{name}\b",
                             f"setup.md has no step for {name}")
            self.assertIn(name, text)
        self.assertIn("me/setup/answers.yaml", text)
        for key in ("answers_version", *SECTION_ORDER):
            self.assertRegex(text, rf"(?m)^{key}:", f"answers shape in setup.md lacks {key}")

    def test_answers_shape_matches_the_writer(self):
        """The YAML shape setup.md repeats parses, and each section uses only keys its writer accepts."""
        from kitsetup import about, mirastep, profile, settings
        block = re.search(r"```yaml\n(.*?)```", read(SETUP), re.S)
        self.assertIsNotNone(block, "setup.md has no yaml block for the answers file")
        shape = yaml.safe_load(block.group(1))
        self.assertEqual(list(shape), ["answers_version", *SECTION_ORDER])
        accepted = {"about": about.FIELDS, "contact": profile.CONTACT_KEYS, "links": profile.LINK_KEYS,
                    "visa": settings.VISA_KEYS, "targets": settings.TARGET_KEYS, "pack": ("file", "rare_ack"),
                    "forms": profile.FORMS_KEYS, "mira": mirastep.KEYS}
        for name, keys in accepted.items():
            self.assertLessEqual(set(shape[name]), set(keys), f"setup.md's {name} names a key the writer refuses")

    def test_commands_exist(self):
        text = "\n".join(read(p) for p in docs())
        self.assertLessEqual(commands_in(text), ct_commands(), "a doc names a command ct.py lacks")
        for p in engine_paths_in(text):
            self.assertTrue((paths.ROOT / p).exists(), f"{p} does not exist")
        flags = setup_write_flags(text)
        self.assertLessEqual({"--status", "--section", "--dry-run"}, flags)
        for flag in flags:
            self.assertTrue(parser_accepts(flag), f"setup_write.py does not accept {flag}")

    def test_flag_checker_is_not_blind(self):
        self.assertEqual(setup_write_flags("run `python3 engine/setup_write.py --section about --dry-run` now"),
                         {"--section", "--dry-run"})
        self.assertFalse(parser_accepts("--bogus"))
        self.assertTrue(parser_accepts("--status"))

    def test_shape_and_rules(self):
        for path in (SETUP, CLAUDE):
            text = read(path)
            self.assertEqual(shape_problems(text), [], path.name)
            self.assertIn("password", text)
        claude = read(CLAUDE)
        self.assertIn("setup_write.py --status", claude)
        self.assertIn("me/", claude)
        self.assertIn(".claude/commands/setup.md", claude)
        for text in (read(SETUP), claude):
            for phrase in ("claims row", "CAPTCHA", "Submit", "H-1B filings", "human pace", "hash", "Easy Apply"):
                self.assertIn(phrase, text)
            self.assertIn("`py`", text)

    def test_resume_skips_done_sections_and_data_can_wait(self):
        """A user part-way through is not re-interviewed or blocked: only missing sections run, done ones are
        skipped, data can be put off, and the first run happens once."""
        start = flat(section(read(SETUP), "## 1. Start", "## Fixed rules"))
        self.assertIn("run only the sections `--status` shows as `missing`", start)
        self.assertIn("Skip every section that is `done`", start)
        self.assertIn("there is no built resume in `me/out/pdf/`", start)
        self.assertNotIn("starting from the first one", start)
        data = flat(section(read(SETUP), "### data", "### forms"))
        self.assertIn("come back with `/setup data`", data)
        self.assertIn("go on to **forms**", data)
        self.assertIn("run `python3 engine/ct.py init` on its own", start)
        self.assertIn("first ask whether they want to revisit that decision", start)
        self.assertNotIn("handled by the first run's `init`", start)

    def test_claude_md_never_blocks_after_setup_started(self):
        """The interview runs by itself only before setup has started; after that, a missing row is named and
        offered, and the user's request goes ahead."""
        before = flat(section(read(CLAUDE), "## Before anything else", "## Job-search work"))
        self.assertIn("**Setup has not started** (there is no `me/` folder, or the `about` row is `missing`)", before)
        self.assertIn("run the setup interview in `.claude/commands/setup.md` before anything else", before)
        self.assertIn("**Setup has started** and `--status` exits non-zero", before)
        for phrase in ("name the missing rows in one line", "offer `/setup <section>` for each",
                       "carry on with what the user asked", "Never block their request"):
            self.assertIn(phrase, before)
        self.assertNotIn("the only rows still missing", before)
        self.assertNotIn("for the missing sections first", before)

    def test_written_answers_are_ones_the_writer_takes(self):
        """Links must be https (the profile refuses http); languages are a contact key, not a forms key."""
        from kitsetup import profile
        text = read(SETUP)
        self.assertNotIn("http(s)", text)
        self.assertIn("Each link must start with `https://`", flat(section(text, "### links", "### visa")))
        self.assertNotIn("languages", profile.FORMS_KEYS)
        self.assertIn("languages", profile.CONTACT_KEYS)
        forms = flat(section(text, "### forms", "## 5. First build"))
        self.assertNotIn("languages (from", forms)
        self.assertIn("write the contact section again", forms)

    def test_fixed_rules_shown_on_a_fresh_setup_and_first_build_named_apart(self):
        text = read(SETUP)
        start = flat(section(text, "## 1. Start", "## Fixed rules"))
        self.assertIn("On a fresh setup (nothing done yet), before the first question, show the fixed rules once",
                      start)
        self.assertNotIn("On a first run", flat(text))
        self.assertNotIn("first run", flat(text))
        self.assertIn("## 5. First build", text)
        self.assertIn("do the first build, once", start)
        self.assertIn("tell the user it was skipped because there is no pack", start)

    def test_visa_question_counts_six_years(self):
        visa = flat(section(read(SETUP), "### visa", "### targets"))
        self.assertIn("counted against the H-1B cap in the last six years (for example a cap-subject H-1B approved "
                      "in that time); a cap-exempt H-1B (university or affiliated employer) does not count", visa)
        self.assertNotIn("hold or ever held", visa)
        self.assertNotIn("hold or held", flat(read(SETUP)))

    def test_pack_step_asks_for_the_wage_source(self):
        pack = flat(section(read(SETUP), "### pack", "### data"))
        for phrase in ("`cap_subject` or `both`", "`wage_source`", "recommend `alc` unless they will apply mostly "
                       "to cap-exempt employers", "ALC", "ACWIA"):
            self.assertIn(phrase, pack)

    def test_forms_ask_for_the_visa_type(self):
        import autofill
        text = read(SETUP)
        self.assertIn("visaType", autofill.STANDARD_KEYS)
        self.assertIn("`visaType`", flat(section(text, "### forms", "## 5. First build")))
        block = yaml.safe_load(re.search(r"```yaml\n(.*?)```", text, re.S).group(1))
        self.assertIn("visaType", block["forms"]["standard"])

    def test_claude_md_lists_the_key_commands(self):
        commands = read(CLAUDE).split("## Commands", 1)[1].split("\n## ", 1)[0]
        for cmd in ("setup_write.py --status", "ct.py doctor", "ct.py data check", "engine/web.py",
                    "engine/build/build.py"):
            self.assertIn(cmd, commands)

    def test_readme_requirements_and_forms_row(self):
        text = read(README)
        self.assertIn("openpyxl", section(text, "## Requirements", "## Get it"))
        forms_row = next(line for line in text.splitlines() if line.startswith("| forms |"))
        self.assertNotIn("languages", forms_row)
        contact_row = next(line for line in text.splitlines() if line.startswith("| contact |"))
        self.assertIn("languages", contact_row)

    def test_readme_setup_section(self):
        text = read(README)
        self.assertNotIn("Coming in Plan 3", text)
        self.assertIn("/setup", text)
        self.assertIn("ct.py doctor", text)
        self.assertIn("`py`", text)

    def test_mira_section(self):
        mira = flat(section(read(SETUP), "### mira", "## 5. First build"))
        for phrase in ("chrome://extensions", "edge://extensions", "Developer mode", "Load unpacked",
                       "extension/dist", "autofill-token --show", "in their own terminal window", "Test connection",
                       "ct.py mira check", "ct.py doctor", "Do you want to customize Mira?", "--code", "pnpm build",
                       "pnpm install --frozen-lockfile", "install: false", "/setup mira", "switch lines",
                       "autofill-token --rotate", "Claude does not click"):
            self.assertIn(phrase, mira)
        for phrase in ("cat ", "paste the token here", "paste it into the chat"):
            self.assertNotIn(phrase, mira)

    def test_mira_section_written_on_every_path(self):
        mira = flat(section(read(SETUP), "### mira", "## 5. First build"))
        for phrase in ("install: false", "install: true", "customize: no", "customize: settings",
                       "customize: code", "browser", "chrome | edge", "setup_write.py --section mira",
                       "dry-run", "confirm", "write", "run `python3 engine/ct.py init` first"):
            self.assertIn(phrase, mira)
        self.assertIn("`extension`, `web` and `profile` rows", mira)

    def test_mira_in_order_and_arguments(self):
        text = read(SETUP)
        meta = yaml.safe_load(FRONTMATTER.match(text).group(1))
        self.assertIn("mira", meta["argument-hint"])
        self.assertIn("mira", meta["description"])
        start = flat(section(text, "## 1. Start", "## Fixed rules"))
        order = start.split("Interview order:", 1)[1]
        self.assertLess(order.index("**forms**"), order.index("**mira**"))
        self.assertIn("`mira`", start)
        self.assertLess(order.index("**mira**"), order.index("**automation**"))
        self.assertIn("automation", meta["argument-hint"])
        self.assertNotIn("## Not in this version yet", text)

    def test_token_files_are_never_read(self):
        """Claude never reads the token files; the user copies the token in their own terminal."""
        rule = "Never read, open or print `me/.autofill_token` or `me/.api_token`"
        self.assertIn(rule, flat(read(CLAUDE)))
        self.assertIn(rule, flat(section(read(SETUP), "### mira", "## 5. First build")))
        settings = json.loads((paths.ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        deny = settings["permissions"]["deny"]
        for name in (".autofill_token", ".api_token"):
            self.assertIn(f"Read(./me/{name})", deny)

    def test_mira_in_claude_md_readme_and_campaign(self):
        self.assertIn("ct.py mira check", read(CLAUDE).split("## Commands", 1)[1])
        readme = read(README)
        self.assertIn("## Autofill (Mira)", readme)
        auto = flat(section(readme, "## Autofill (Mira)", "\n## "))
        for phrase in ("extension/dist", "/setup mira", "ct.py mira check", "pnpm", "github.com/hyunwoo312/mira"):
            self.assertIn(phrase, auto)
        self.assertNotIn("Not in this version yet: installing", readme)
        campaign = paths.ROOT / ".claude" / "skills" / "career" / "references" / "campaign.md"
        self.assertIn("ct.py mira check", read(campaign))


if __name__ == "__main__":
    unittest.main()
