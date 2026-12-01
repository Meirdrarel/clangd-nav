"""The compiler a build tree was configured with, read from the tree itself.

The compile database names the compiler of each entry; CMake also records the compiler's
identity and version under CMakeFiles/<cmake version>/. From these, a clangd that matches
the project's clang can be found without any per-project configuration.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path

# Launchers that prefix the real compiler in a compile command.
WRAPPERS = frozenset({"ccache", "sccache", "distcc", "icecc", "buildcache"})

# clang, clang++, clang-cl, clang-cpp, optionally with a -N major suffix.
CLANG_NAME = re.compile(r"^clang(?:\+\+|-cl|-cpp)?(?:-(\d+))?$")

CMAKE_ID = re.compile(r'^set\(CMAKE_(?:CXX|C)_COMPILER_ID "([^"]*)"\)', re.M)
CMAKE_VERSION = re.compile(r'^set\(CMAKE_(?:CXX|C)_COMPILER_VERSION "(\d+)[^"]*"\)', re.M)


@dataclass(frozen=True)
class BuildCompiler:
    path: str
    is_clang: bool
    major: str | None
    """The LLVM major, when known. None for Apple clang, whose versions are not LLVM's."""


def database_compiler(ccdir: Path) -> str | None:
    """The compiler of the first entry of ccdir/compile_commands.json, past any wrapper."""
    try:
        entries = json.loads((ccdir / "compile_commands.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        args = entry.get("arguments") or shlex.split(entry.get("command", ""))
        while args and Path(args[0]).name in WRAPPERS:
            args = args[1:]
        if not args:
            continue
        exe = args[0]
        if os.sep in exe:
            return str(Path(entry.get("directory", "")) / exe)
        return shutil.which(exe) or exe
    return None


def cmake_compiler_id(ccdir: Path) -> tuple[str | None, str | None]:
    """(compiler id, major) as CMake recorded them in the build tree, C++ before C."""
    files = [
        *sorted(ccdir.glob("CMakeFiles/*/CMakeCXXCompiler.cmake")),
        *sorted(ccdir.glob("CMakeFiles/*/CMakeCCompiler.cmake")),
    ]
    for f in files:
        try:
            text = f.read_text()
        except OSError:
            continue
        ident = CMAKE_ID.search(text)
        if ident:
            version = CMAKE_VERSION.search(text)
            return ident[1], version[1] if version else None
    return None, None


def build_compiler(ccdir: Path) -> BuildCompiler | None:
    path = database_compiler(ccdir)
    if path is None:
        return None
    names = {Path(path).name, Path(path).resolve().name}
    name_majors = [m[1] for n in names if (m := CLANG_NAME.match(n)) and m[1]]
    cmake_id, cmake_major = cmake_compiler_id(ccdir)
    is_clang = any(CLANG_NAME.match(n) for n in names) or cmake_id in ("Clang", "AppleClang")
    if name_majors:
        major = name_majors[0]
    elif cmake_id == "Clang":
        major = cmake_major
    else:
        major = None
    return BuildCompiler(path, is_clang, major)


def sibling_clangds(compiler: BuildCompiler) -> list[str]:
    """clangd next to a clang compiler, as named and with symlinks resolved."""
    if not compiler.is_clang:
        return []
    named = Path(compiler.path).parent / "clangd"
    resolved = Path(compiler.path).resolve().parent / "clangd"
    return list(dict.fromkeys([str(named), str(resolved)]))
