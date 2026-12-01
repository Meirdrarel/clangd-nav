"""Where the project is, which clangd to run, which compile database to give it."""

from __future__ import annotations

import os
import shutil
import subprocess
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .compiler import build_compiler, sibling_clangds

CONFIG_FILE = ".clangd-nav.toml"

# Key -> accepted types, for the configuration file.
CONFIG_KEYS: dict[str, tuple[type, ...]] = {
    "clang_version": (int, str),
    "build_dir": (str,),
    "clangd_args": (list,),
}

Config = dict[str, Any]


class ClangdNotFound(Exception):
    """No executable clangd among the candidates."""


class ConfigError(Exception):
    """The configuration file cannot be read or holds an invalid value."""


def load_config(root: Path) -> Config:
    """The project's .clangd-nav.toml, or {} when there is none."""
    path = root / CONFIG_FILE
    try:
        with path.open("rb") as f:
            config = tomllib.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from e
    for key, value in config.items():
        if key not in CONFIG_KEYS:
            raise ConfigError(f"{path}: unknown key {key!r}")
        if not isinstance(value, CONFIG_KEYS[key]):
            raise ConfigError(f"{path}: {key!r} has the wrong type")
    if not all(isinstance(a, str) for a in config.get("clangd_args", [])):
        raise ConfigError(f"{path}: 'clangd_args' must be a list of strings")
    return config


def project_root(cwd: Path) -> Path:
    """The launch directory if it holds a .clangd, else its git repository, else itself."""
    if (cwd / ".clangd").is_file():
        return cwd
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return cwd
    return Path(top) if top else cwd


def pinned_major(env: Mapping[str, str], config: Config) -> str | None:
    """The clang major the project pins: $CLANG_VERSION, else the configuration file."""
    if env.get("CLANG_VERSION"):
        return env["CLANG_VERSION"]
    version = config.get("clang_version")
    return str(version) if version is not None else None


def major_candidates(major: str) -> list[str]:
    """Where clangd of one LLVM major is installed: Homebrew, apt.llvm.org, PATH."""
    found = shutil.which(f"clangd-{major}")
    return [
        f"/opt/homebrew/opt/llvm@{major}/bin/clangd",
        f"/usr/lib/llvm-{major}/bin/clangd",
        *([found] if found else []),
    ]


def wanted_major(env: Mapping[str, str], config: Config, ccdir: Path | None) -> str | None:
    """The pinned major, else the major of the build's clang."""
    pinned = pinned_major(env, config)
    if pinned:
        return pinned
    compiler = build_compiler(ccdir) if ccdir else None
    return compiler.major if compiler else None


def clangd_candidates(
    env: Mapping[str, str], config: Config, ccdir: Path | None = None
) -> list[str]:
    """Paths to try, in order:

    1. the pinned major ($CLANG_VERSION, clang_version);
    2. the build's own clang: the clangd next to it, then its major's usual places;
    3. any clangd: for navigation a recent major will do, so it comes last, not never.
    """
    candidates: list[str] = []
    pinned = pinned_major(env, config)
    if pinned:
        candidates += major_candidates(pinned)
    compiler = build_compiler(ccdir) if ccdir else None
    if compiler:
        candidates += sibling_clangds(compiler)
        if compiler.major:
            candidates += major_candidates(compiler.major)
    found = shutil.which("clangd")
    candidates += ["/opt/homebrew/opt/llvm/bin/clangd", *([found] if found else [])]
    return list(dict.fromkeys(candidates))


def find_clangd(env: Mapping[str, str], config: Config, ccdir: Path | None = None) -> str:
    if env.get("CLANGD"):
        return env["CLANGD"]
    for c in clangd_candidates(env, config, ccdir):
        if os.access(c, os.X_OK) and not os.path.isdir(c):
            return c
    major = wanted_major(env, config, ccdir)
    raise ClangdNotFound(
        "no clangd found (set CLANGD, or install llvm" + (f"@{major}" if major else "") + ")"
    )


def compile_commands_dir(root: Path, env: Mapping[str, str], config: Config) -> Path | None:
    """The directory holding the compile database clangd should use.

    $CLANGD_NAV_BUILD_DIR, else the configuration file's build_dir, both relative to the
    project; else build/; else the most recently configured build-*/ or cmake-build-*/
    (another preset's or an IDE's tree).
    """
    build_dir = env.get("CLANGD_NAV_BUILD_DIR") or config.get("build_dir")
    if build_dir:
        return (root / build_dir).resolve()
    if (root / "build/compile_commands.json").is_file():
        return root / "build"
    trees = sorted(
        [
            *root.glob("build-*/compile_commands.json"),
            *root.glob("cmake-build-*/compile_commands.json"),
        ],
        key=lambda p: p.stat().st_mtime,
    )
    return trees[-1].parent if trees else None
