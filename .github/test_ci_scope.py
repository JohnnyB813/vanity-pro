"""Exercise events and real Git diffs that decide whether expensive checks run."""

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("ci_scope", Path(__file__).with_name("ci_scope.py"))
scope = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope)


class ScopeTests(unittest.TestCase):
    def test_events(self):
        cases = [
            (["README.md", "docs/guide.md"], "pull_request", "", (False, False)),
            (["docs/guide.md"], "push", "refs/heads/main", (False, False)),
            (["src/core.rs"], "pull_request", "", (True, False)),
            (["README.md", "src/core.rs"], "pull_request", "", (True, False)),
            (["src/core.rs"], "push", "refs/heads/main", (True, True)),
            (["native/worker.c"], "pull_request", "", (True, True)),
            (["scripts/build.ps1"], "pull_request", "", (True, True)),
            ([".github/policy.md"], "pull_request", "", (True, False)),
            ([], "workflow_dispatch", "refs/heads/main", (True, True)),
            ([], "push", "refs/tags/v1.0.0", (True, True)),
            (None, "pull_request", "", (True, True)),
            ([], "pull_request", "", (False, False)),
        ]
        for paths, event, ref, expected in cases:
            with self.subTest(paths=paths, event=event, ref=ref):
                self.assertEqual(scope.select_work(paths, event, ref), expected)

    def test_git_diff_and_missing_history(self):
        with tempfile.TemporaryDirectory() as folder:
            def git(*args):
                return subprocess.check_output(["git", "-C", folder, *args], stderr=subprocess.DEVNULL).decode().strip()
            git("init", "-q")
            git("config", "user.name", "CI scope fixture")
            git("config", "user.email", "ci-scope@example.invalid")
            Path(folder, "README.md").write_text("first\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "fixture base")
            base = git("rev-parse", "HEAD")
            Path(folder, "README.md").write_text("docs update\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "documentation update")
            head = git("rev-parse", "HEAD")
            previous = os.getcwd()
            try:
                os.chdir(folder)
                self.assertEqual(scope.changed_paths(base, head), ["README.md"])
                self.assertIsNone(scope.changed_paths("0" * 40, head))
                self.assertIsNone(scope.changed_paths("f" * 40, head))
                Path(folder, "worker.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
                git("add", ".")
                git("commit", "-qm", "code update")
                self.assertEqual(scope.select_work(scope.changed_paths(head, git("rev-parse", "HEAD")), "pull_request"), (True, False))
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
