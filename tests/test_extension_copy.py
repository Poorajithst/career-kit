"""Pins the copy of the Mira extension that lives in extension/: licence and credit, the prebuilt dist/, the build
stamp, no builder paths, no nested git or hooks, portable scripts, and a contract fixture that is a valid profile.
Reads files only; no Node, no network."""
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402  (engine/ on sys.path)
import autofill  # noqa: E402

ROOT = _root.ROOT

EXT = ROOT / "extension"
SKIP_TOP = {"node_modules", ".wxt", ".output"}   # git-ignored, never shipped
STAMP_TREES = ("src", "public")
STAMP_FILES = ("wxt.config.ts", "package.json", "pnpm-lock.yaml", "scripts/postbuild.cjs")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _source_stamp() -> tuple[str, int]:
    """The rule in extension/scripts/stamp.cjs, re-implemented here."""
    found = []
    for tree in STAMP_TREES:
        found += [p for p in (EXT / tree).rglob("*") if p.is_file() and not p.is_symlink()]
    found += [EXT / rel for rel in STAMP_FILES]
    files = {}
    for p in found:
        rel = p.relative_to(EXT).as_posix()
        parts = rel.split("/")
        if "__tests__" in parts or rel.startswith("src/test/") or any(s.startswith(".") for s in parts):
            continue
        files[rel] = p
    digest = hashlib.sha256()
    for rel in sorted(files, key=lambda r: r.encode("utf-8")):
        digest.update(rel.encode("utf-8") + b"\0" + files[rel].read_bytes() + b"\0")
    return digest.hexdigest(), len(files)


class ExtensionCopyTest(unittest.TestCase):
    def test_licence_and_credit(self):
        lic = _read(EXT / "LICENSE")
        for needle in ("MIT License", "Copyright (c) 2026 Hyunwoo Kim", "career-kit contributors"):
            self.assertIn(needle, lic)
        for path in (EXT / "README.md", ROOT / "README.md", EXT / "src/components/settings-modal.tsx"):
            with self.subTest(path=path.name):
                self.assertIn("github.com/hyunwoo312/mira", _read(path))

    def test_prebuilt_manifest(self):
        m = json.loads(_read(EXT / "dist/manifest.json"))
        self.assertEqual(m["manifest_version"], 3)
        self.assertIn("http://127.0.0.1:5057/*", m["host_permissions"])
        self.assertIn("connect-src 'self' http://127.0.0.1:5057", m["content_security_policy"]["extension_pages"])
        self.assertTrue(m["version_name"].endswith("-kit"))

    def test_build_stamp_matches_source(self):
        stamp = json.loads(_read(EXT / "dist/kit-build.json"))
        digest, count = _source_stamp()
        self.assertEqual(stamp["source_sha256"], digest)
        self.assertEqual(stamp["files"], count)

    def test_no_builder_paths(self):
        needles = [str(ROOT).encode(), str(Path.home()).encode()]
        for p in EXT.rglob("*"):
            if not p.is_file() or p.is_symlink() or SKIP_TOP & set(p.relative_to(EXT).parts):
                continue
            data = p.read_bytes()
            for n in needles:
                with self.subTest(path=p.relative_to(EXT).as_posix()):
                    self.assertNotIn(n, data)

    def test_no_nested_git_or_hooks(self):
        self.assertFalse((EXT / ".git").exists())
        self.assertFalse((EXT / ".husky").exists())
        pkg = json.loads(_read(EXT / "package.json"))
        self.assertNotIn("prepare", pkg.get("scripts", {}))
        self.assertNotIn("lint-staged", pkg)
        self.assertNotIn("husky", pkg)
        for block in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            for name in pkg.get(block, {}):
                self.assertNotIn(name, ("husky", "lint-staged"))

    def test_scripts_are_portable(self):
        bad = [r"^[A-Z_]+=", r" [A-Z_]+=\S+ ", r"&&\s*[A-Z_]+=", r"\bcat\b", r"\brm -", r"\|"]
        scripts = json.loads(_read(EXT / "package.json"))["scripts"]
        for name, cmd in scripts.items():
            for pattern in bad:
                with self.subTest(script=name, pattern=pattern):
                    self.assertIsNone(re.search(pattern, cmd))

    def test_contract_fixture_is_a_valid_profile(self):
        fixtures = EXT / "src/lib/tracker/__tests__/fixtures"
        profile = json.loads(_read(fixtures / "profile.json"))
        profile.update(version=1, approved=True)
        autofill.validate_profile(profile)
        for path in fixtures.rglob("*.json"):
            text = _read(path)
            for email in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text):
                with self.subTest(path=path.name, email=email):
                    self.assertRegex(email, r"@example\.(com|org)$")

    def test_gitignore_keeps_dist(self):
        kit = _read(ROOT / ".gitignore").splitlines()
        ext = _read(EXT / ".gitignore").splitlines()
        for lines in (kit, ext):
            self.assertFalse([l for l in lines if re.fullmatch(r"/?(extension/)?dist/?\*?", l.strip())])
        for entry in ("node_modules/", "extension/.wxt/", "extension/.output/"):
            self.assertIn(entry, [l.strip() for l in kit])


if __name__ == "__main__":
    unittest.main()
