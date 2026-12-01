import os
import subprocess

import pytest

from clangd_nav import project
from clangd_nav.project import (
    ClangdNotFound,
    ConfigError,
    compile_commands_dir,
    find_clangd,
    load_config,
    pinned_major,
    project_root,
)


def touch(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


# project_root


def test_root_is_cwd_when_it_holds_clangd(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    sub = tmp_path / "sub"
    touch(sub / ".clangd")
    assert project_root(sub) == sub


def test_root_is_git_toplevel(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    assert project_root(sub).resolve() == tmp_path.resolve()


def test_root_is_cwd_outside_git(tmp_path):
    assert project_root(tmp_path) == tmp_path


# load_config


def test_no_config(tmp_path):
    assert load_config(tmp_path) == {}


def test_config_read(tmp_path):
    touch(
        tmp_path / ".clangd-nav.toml",
        'clang_version = 22\nbuild_dir = "out"\nclangd_args = ["--log=error"]\n',
    )
    assert load_config(tmp_path) == {
        "clang_version": 22,
        "build_dir": "out",
        "clangd_args": ["--log=error"],
    }


@pytest.mark.parametrize(
    "text, match",
    [
        ("build_dir = [", "clangd-nav.toml"),
        ("colour = 1", "unknown key 'colour'"),
        ("build_dir = 3", "'build_dir' has the wrong type"),
        ("clangd_args = [1]", "list of strings"),
    ],
)
def test_bad_config(tmp_path, text, match):
    touch(tmp_path / ".clangd-nav.toml", text)
    with pytest.raises(ConfigError, match=match):
        load_config(tmp_path)


# pinned_major


def test_pin_env_wins():
    assert pinned_major({"CLANG_VERSION": "19"}, {"clang_version": 21}) == "19"


def test_pin_from_config():
    assert pinned_major({}, {"clang_version": 21}) == "21"


def test_no_pin():
    assert pinned_major({}, {}) is None


# find_clangd


def test_clangd_env_wins():
    assert find_clangd({"CLANGD": "/x/clangd"}, {}) == "/x/clangd"


def test_first_executable_candidate(tmp_path, monkeypatch):
    missing = tmp_path / "missing"
    found = touch(tmp_path / "clangd")
    found.chmod(0o755)
    monkeypatch.setattr(project, "clangd_candidates", lambda e, c, d: [str(missing), str(found)])
    assert find_clangd({}, {}) == str(found)


def test_no_clangd_names_pinned_llvm(monkeypatch):
    monkeypatch.setattr(project, "clangd_candidates", lambda e, c, d: [])
    with pytest.raises(ClangdNotFound, match=r"llvm@22"):
        find_clangd({}, {"clang_version": 22})


def test_pinned_candidates_come_first(monkeypatch):
    monkeypatch.setattr(project.shutil, "which", lambda name: f"/bin/{name}")
    c = project.clangd_candidates({"CLANG_VERSION": "22"}, {})
    assert c[:3] == [
        "/opt/homebrew/opt/llvm@22/bin/clangd",
        "/usr/lib/llvm-22/bin/clangd",
        "/bin/clangd-22",
    ]
    assert c[-1] == "/bin/clangd"


# compile_commands_dir


def test_build_dir_env_before_config(tmp_path):
    config = {"build_dir": "b"}
    assert compile_commands_dir(tmp_path, {}, config) == (tmp_path / "b").resolve()
    env = {"CLANGD_NAV_BUILD_DIR": "a"}
    assert compile_commands_dir(tmp_path, env, config) == (tmp_path / "a").resolve()


def test_build_before_other_trees(tmp_path):
    touch(tmp_path / "cmake-build-debug/compile_commands.json")
    touch(tmp_path / "build/compile_commands.json")
    assert compile_commands_dir(tmp_path, {}, {}) == tmp_path / "build"


def test_newest_tree(tmp_path):
    old = touch(tmp_path / "cmake-build-debug/compile_commands.json")
    new = touch(tmp_path / "build-release/compile_commands.json")
    os.utime(old, (1, 1))
    os.utime(new, (2, 2))
    assert compile_commands_dir(tmp_path, {}, {}) == new.parent


def test_no_database(tmp_path):
    assert compile_commands_dir(tmp_path, {}, {}) is None
