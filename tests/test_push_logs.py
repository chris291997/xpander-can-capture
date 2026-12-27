"""Push to GitHub button: real git against a local bare repo standing in for GitHub."""
import os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import label_ui  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=True).stdout


def clone(remote, path):
    subprocess.run(["git", "clone", "-q", remote, path], check=True, capture_output=True)
    git(path, "config", "user.email", "test@example.invalid")
    git(path, "config", "user.name", "test")


class PushLogs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.remote = os.path.join(t, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        self.pi = os.path.join(t, "pi")
        clone(self.remote, self.pi)
        open(os.path.join(self.pi, "old.log"), "w").write("x")
        git(self.pi, "add", "-A"); git(self.pi, "commit", "-qm", "init"); git(self.pi, "push", "-q", "origin", "HEAD:main")
        git(self.pi, "branch", "-q", "--set-upstream-to=origin/main")

    def tearDown(self):
        self.tmp.cleanup()

    def remote_files(self):
        return sorted(git(self.remote, "ls-tree", "--name-only", "main").split())

    def test_new_and_deleted_logs_pushed_running_one_left_out(self):
        open(os.path.join(self.pi, "capture-1.log.gz"), "w").write("a")
        running = os.path.join(self.pi, "capture-2.log.gz")
        open(running, "w").write("b")
        os.remove(os.path.join(self.pi, "old.log"))
        r = label_ui.push_logs(self.pi, running)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["added"], r["deleted"]), (1, 1))
        self.assertEqual(self.remote_files(), ["capture-1.log.gz"])

    def test_pc_pushed_meanwhile_is_pulled_first(self):
        pc = os.path.join(self.tmp.name, "pc")
        clone(self.remote, pc)
        open(os.path.join(pc, "FINDINGS.md"), "w").write("notes")
        git(pc, "add", "-A"); git(pc, "commit", "-qm", "findings"); git(pc, "push", "-q")
        open(os.path.join(self.pi, "capture-3.log.gz"), "w").write("c")
        r = label_ui.push_logs(self.pi)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.remote_files(), ["FINDINGS.md", "capture-3.log.gz", "old.log"])

    def test_nothing_new_is_fine(self):
        r = label_ui.push_logs(self.pi)
        self.assertTrue(r["ok"], r)
        self.assertIn("No log changes", r["message"])

    def test_not_a_repo(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(label_ui.push_logs(d)["ok"])


if __name__ == "__main__":
    unittest.main()
