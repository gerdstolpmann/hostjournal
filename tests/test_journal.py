import json
import os
import subprocess
import tempfile
import unittest

JOURNAL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "journal")


class JournalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.root = os.path.join(self.tmp, "journal")
        self.env = dict(os.environ, HOSTJOURNAL_DIR=self.root)
        self.env.pop("VISUAL", None)
        self.env.pop("JOURNAL_PROJECT", None)
        self.journal("init")

    def journal(self, *args, code=0, **env):
        res = subprocess.run([JOURNAL, *args], env=dict(self.env, **env), text=True,
                             stdin=subprocess.DEVNULL, cwd=self.tmp,
                             capture_output=True)
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        return res.stdout + res.stderr

    def write(self, name, text, mode=0o644):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, mode)
        return path

    def entries(self):
        with open(os.path.join(self.root, "journal.jsonl")) as f:
            return [json.loads(line) for line in f]

    def copy(self, path):
        with open(self.root + "/files" + path) as f:
            return f.read()

    def assert_clean(self):
        self.assertEqual(self.journal("git", "status", "--porcelain"), "")

    def test_add_and_sync(self):
        path = self.write("a.conf", "1\n")
        self.journal("add", "-m", "first", path)
        self.assertIn("no changes", self.journal("sync"))
        self.write("a.conf", "2\n")
        self.assertIn("changed", self.journal("list"))
        self.journal("sync")
        self.assertEqual(self.copy(path), "2\n")
        os.chmod(path, 0o755)
        self.journal("sync")
        os.unlink(path)
        self.journal("sync")
        self.assertIn("no changes", self.journal("sync"))
        self.write("a.conf", "3\n")
        self.journal("sync")
        self.assertEqual([e["action"] for e in self.entries()],
                         ["added", "changed", "metadata", "deleted", "created"])
        self.assertEqual(self.entries()[0]["why"], "first")
        self.assertEqual([e["id"] for e in self.entries()], [1, 2, 3, 4, 5])
        self.assert_clean()

    def test_add_twice_and_directory(self):
        path = self.write("a", "")
        self.journal("add", path)
        self.journal("add", path, code=1)
        self.journal("add", self.tmp, code=1)
        self.journal("add", self.root + "/meta.json", code=1)
        self.assertEqual(len(self.entries()), 1)

    def test_private_file(self):
        path = self.write("key", "secret", 0o600)
        self.assertIn("--force", self.journal("add", path, code=1))
        self.assertFalse(os.path.exists(self.root + "/files" + path))
        self.journal("add", "--force", path)
        self.assertEqual(self.copy(path), "secret")

    def test_symlink(self):
        link = os.path.join(self.tmp, "link")
        os.symlink("one", link)
        self.journal("add", link)
        os.unlink(link)
        os.symlink("two", link)
        self.journal("sync")
        self.assertEqual(os.readlink(self.root + "/files" + link), "two")

    def test_gitignore_does_not_hide_files(self):
        self.journal("add", self.write(".gitignore", "*\n"), self.write("b", "x"))
        self.assertIn("/b", self.journal("git", "ls-files"))

    def test_edit(self):
        editor = self.write("ed", '#!/bin/sh\necho new >> "$1"\n', 0o755)
        path = os.path.join(self.tmp, "new.conf")
        self.journal("edit", path, EDITOR=editor)
        self.write("new.conf", "manual\n")
        self.journal("edit", "-m", "because", path, EDITOR=editor)
        self.assertEqual([(e["action"], e["why"]) for e in self.entries()],
                         [("added", None), ("changed", None), ("changed", "because")])
        self.assertEqual(self.copy(path), "manual\nnew\n")
        self.assertIn("no changes", self.journal("edit", path, EDITOR="true"))

    def test_run(self):
        self.journal("run", "-m", "x", "--", "sh", "-c", "exit 3", code=3)
        self.journal("run", "touch", "made")
        self.journal("run", "-c", "echo a | grep b", code=1)
        self.journal("run", "--", "/does/not/exist", code=127)
        self.journal("run", code=1)
        e = self.entries()
        self.assertEqual([x["exit"] for x in e], [3, 0, 1, 127])
        self.assertEqual(e[0]["command"], "sh -c 'exit 3'")
        self.assertEqual(e[0]["why"], "x")
        self.assertEqual(e[0]["cwd"], self.tmp)
        self.assertEqual(e[2]["command"], "echo a | grep b")
        mode = os.stat(os.path.join(self.tmp, "made")).st_mode & 0o777
        umask = os.umask(0)
        os.umask(umask)
        self.assertEqual(mode, 0o666 & ~umask)
        self.assert_clean()

    def test_nested_run(self):
        self.journal("run", "--", JOURNAL, "run", "--", "true")
        self.assertEqual([e["exit"] for e in self.entries()], [0, 0])

    def test_why_and_open(self):
        self.journal("run", "true")
        self.assertIn("#1", self.journal("open"))
        self.journal("why", "1", "reason")
        self.assertEqual(self.journal("open"), "")
        self.assertIn("reason", self.journal("log"))
        self.journal("why", "9", "reason", code=1)

    def projects(self):
        return [e["project"] for e in self.entries()]

    def test_project(self):
        self.journal("run", "-p", "net", "--", "true")
        self.journal("run", "true", JOURNAL_PROJECT="docker")
        self.journal("run", "-p", "net", "true", JOURNAL_PROJECT="docker")
        self.journal("run", "-p", "-", "true", JOURNAL_PROJECT="docker")
        self.journal("add", self.write("a", ""), JOURNAL_PROJECT="docker")
        self.journal("run", "true", JOURNAL_PROJECT="")
        self.assertEqual(self.projects(),
                         ["net", "docker", "net", None, "docker", None])
        self.assertEqual(self.journal("log", "-p", "net").count("[net]"), 2)
        self.assertEqual(self.journal("log", "-p", "-").count("$ true"), 2)
        self.assertEqual(self.journal("open", "-p", "docker").count("#"), 2)
        self.journal("run", "-p", "a b", "true", code=1)
        self.assertEqual(len(self.entries()), 6)

    def test_file_keeps_project(self):
        a, b = self.write("a", "0"), self.write("b", "0")
        self.journal("add", "-p", "net", a)
        self.journal("add", b)
        self.write("a", "1")
        self.write("b", "1")
        self.journal("sync")
        self.assertEqual(self.projects(), ["net", None, "net", None])
        self.journal("project", "web", "3")
        self.write("a", "2")
        self.journal("sync")
        self.write("a", "3")
        self.journal("sync", JOURNAL_PROJECT="docker")
        self.write("a", "4")
        self.journal("sync", "-p", "-")
        self.write("a", "5")
        self.journal("sync")
        self.journal("run", "true")
        self.assertEqual(self.projects()[4:], ["web", "docker", None, None, None])

    def test_reassign_project(self):
        for _ in range(5):
            self.journal("run", "-p", "x", "true")
        self.journal("project", "net", "1", "#3-4")
        self.journal("project", "-", "5")
        self.assertEqual(self.projects(), ["net", "x", "net", "net", None])
        for bad in (["y", "1", "9"], ["y"], ["y", "4-3"], ["1", "y"], ["1", "2"]):
            self.journal("project", *bad, code=1)
        self.assertEqual(self.projects(), ["net", "x", "net", "net", None])
        self.assertEqual(self.journal("project").split(),
                         ["1", "-", "3", "net", "1", "x"])
        self.assert_clean()

    def test_entries_without_project_field(self):
        self.journal("run", "true")
        path = os.path.join(self.root, "journal.jsonl")
        entry = self.entries()[0]
        del entry["project"]
        with open(path, "w") as f:
            f.write(json.dumps(entry) + "\n")
        self.assertIn("#1", self.journal("log", "-p", "-"))
        self.journal("project", "net", "1")
        self.assertEqual(self.projects(), ["net"])

    def test_forget(self):
        path = self.write("a", "x")
        self.journal("add", path)
        self.journal("forget", path)
        self.assertEqual(self.journal("list"), "")
        self.assertFalse(os.path.exists(self.root + "/files" + path))
        self.assert_clean()

    def test_last(self):
        self.assertIn("shell-init", self.journal("last", code=1))
        env = dict(self.env, PATH=os.path.dirname(JOURNAL) + ":" + os.environ["PATH"],
                   HISTFILE="/dev/null")
        script = 'eval "$(journal shell-init)"\nexport JOURNAL_PROJECT=net\n(echo "a  b"; exit 4)\njournal last -m why\n'
        subprocess.run(["bash", "--norc", "-i"], input=script, env=env, text=True,
                       capture_output=True, cwd=self.tmp)
        e = self.entries()
        self.assertEqual(len(e), 1)
        self.assertEqual((e[0]["command"], e[0]["exit"], e[0]["why"],
                          e[0]["project"]),
                         ('(echo "a  b"; exit 4)', 4, "why", "net"))

    def test_parallel(self):
        procs = [subprocess.Popen([JOURNAL, "run", "true"], env=self.env,
                                  stderr=subprocess.DEVNULL) for _ in range(8)]
        self.assertEqual([p.wait() for p in procs], [0] * 8)
        self.assertEqual([e["id"] for e in self.entries()], list(range(1, 9)))


if __name__ == "__main__":
    unittest.main()
