"""Tests for repo-get. Run with: uvx pytest test_repo_get.py"""

import importlib.machinery
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("repo-get")
loader = importlib.machinery.SourceFileLoader("repo_get", str(SCRIPT))
spec = importlib.util.spec_from_loader("repo_get", loader)
rget = importlib.util.module_from_spec(spec)
loader.exec_module(rget)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """Bare repos standing in for github.com, reached through url.insteadOf."""
    gitconfig = tmp_path / "gitconfig"
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")  # keep host hooks and signing out
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    base = tmp_path / "remote" / "github.com"
    gitconfig.write_text(
        "[user]\n\tname = T\n\temail = t@example.com\n"
        "[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n"
        f'[url "file://{base}/"]\n\tinsteadOf = git@github.com:\n')
    for slug in ("Org/proj", "me/proj-renamed", "conda-forge/thing-feedstock"):
        src = tmp_path / "src" / slug
        src.mkdir(parents=True)
        git(src, "init", "-q")
        (src / "README").write_text(slug + "\n")
        git(src, "add", ".")
        git(src, "commit", "-qm", "init")
        bare = base / f"{slug}.git"
        bare.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--bare", str(src), str(bare)], check=True)
    root = tmp_path / "code"
    git(tmp_path, "config", "--global", "ghq.root", str(root))
    return root


def test_clone_prints_only_the_path(ws, capsys):
    assert rget.get(["Org/proj"]) == 0
    dest = ws / "github.com/Org/proj"
    assert (dest / "README").is_file()
    assert git(dest, "remote") == "origin"
    assert capsys.readouterr().out == f"{dest}\n"

    assert rget.get(["Org/proj"]) == 0  # already there: no clone, same path
    out = capsys.readouterr()
    assert out.out == f"{dest}\n" and "already exists" in out.err


def test_root_defaults_to_ghq_home(ws, tmp_path, monkeypatch):
    git(tmp_path, "config", "--global", "--unset", "ghq.root")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert rget.get_root() == tmp_path / "home" / "ghq"


def test_hooks(ws, tmp_path):
    cfg = ["git", "config", "--global", "--add"]
    subprocess.run([*cfg, "repo-get.github.com/conda-forge/*-feedstock.run",
                    "git config test.where '{org}/{repo} here'"], check=True)
    subprocess.run([*cfg, "repo-get.github.com/conda-forge/*-feedstock.run",
                    "git config test.second {host}"], check=True)
    subprocess.run([*cfg, "repo-get.github.com/Org/*.run", "git config test.where wrong"],
                   check=True)
    assert rget.get(["conda-forge/thing-feedstock"]) == 0
    dest = ws / "github.com/conda-forge/thing-feedstock"
    assert git(dest, "config", "test.where") == "conda-forge/thing-feedstock here"
    assert git(dest, "config", "test.second") == "github.com"


def test_fork(ws, monkeypatch):
    calls = []

    def fake_gh(host, *args):
        calls.append(args[:2])
        if args[:2] == ("repo", "list"):
            return json.dumps([
                {"nameWithOwner": "me/other", "parent": {"name": "x", "owner": {"login": "y"}}},
                {"nameWithOwner": "me/proj-renamed",
                 "parent": {"name": "proj", "owner": {"login": "org"}}},
            ])
        return ""

    monkeypatch.setattr(rget, "gh", fake_gh)
    assert rget.get(["Org/proj", "-f"]) == 0
    dest = ws / "github.com/Org/proj"
    assert sorted(git(dest, "remote").split()) == ["origin", "upstream"]
    assert git(dest, "config", "remote.origin.url") == "git@github.com:me/proj-renamed.git"
    assert "origin/main" in git(dest, "branch", "-r")  # fork fetched
    assert ("repo", "fork") in calls


@pytest.mark.parametrize("url, parsed", [
    ("git@github.com:wshanks/pudb.git", ("github.com", "wshanks", "pudb")),
    ("https://GitHub.com/Org/repo", ("github.com", "Org", "repo")),
    ("ssh://git@host.example:2222/a/b.git", ("host.example", "a", "b")),
    ("https://example.com/too/many/parts", None),
])
def test_parse_remote(url, parsed):
    assert rget.parse_remote(url) == parsed


def test_errors(ws):
    with pytest.raises(rget.GetError, match="not a repo URL"):
        rget.get(["https://example.com/too/many/parts"])
    with pytest.raises(SystemExit):
        rget.get([])


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_shell_init_cds(ws, tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "repo-get").symlink_to(SCRIPT)
    script = f'''PATH={bindir}:$PATH
eval "$(repo-get --shell-init)"
cd {tmp_path}
repo-get Org/proj 2>/dev/null && pwd
repo-get https://example.com/bad/x/y 2>/dev/null || echo "failed in $PWD"'''
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
    dest = ws / "github.com/Org/proj"
    assert out.stdout.splitlines() == [str(dest), f"failed in {dest}"]
