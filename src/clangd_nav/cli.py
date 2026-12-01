"""clangd-nav: clangd for navigation only, for coding agents.

Arguments are passed on to clangd.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .project import (
    ClangdNotFound,
    ConfigError,
    compile_commands_dir,
    find_clangd,
    load_config,
    project_root,
)
from .proxy import serve


def clangd_command(cwd: Path, env: dict[str, str], extra: list[str]) -> list[str]:
    root = project_root(cwd)
    config = load_config(root)
    ccdir = compile_commands_dir(root, env, config)
    cmd = [find_clangd(env, config, ccdir), "--clang-tidy=false", "--background-index"]
    if ccdir:
        cmd.append(f"--compile-commands-dir={ccdir}")
    return cmd + extra + config.get("clangd_args", [])


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    try:
        cmd = clangd_command(Path.cwd(), dict(os.environ), args)
    except (ClangdNotFound, ConfigError) as e:
        sys.exit(f"clangd-nav: {e}")
    sys.exit(serve(cmd, sys.stdin.buffer, sys.stdout.buffer))
