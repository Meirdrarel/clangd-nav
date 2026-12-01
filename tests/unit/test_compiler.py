import json

import pytest

from clangd_nav import project
from clangd_nav.compiler import BuildCompiler, build_compiler, database_compiler, sibling_clangds


def database(ccdir, *entries):
    ccdir.mkdir(parents=True, exist_ok=True)
    (ccdir / "compile_commands.json").write_text(json.dumps(list(entries)))
    return ccdir


def entry(args=None, command=None, directory="/src"):
    e = {"directory": directory, "file": "a.cpp"}
    if args is not None:
        e["arguments"] = args
    if command is not None:
        e["command"] = command
    return e


def cmake_record(ccdir, ident, version, lang="CXX"):
    f = ccdir / "CMakeFiles/3.31.0" / f"CMake{lang}Compiler.cmake"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        f'set(CMAKE_{lang}_COMPILER "/x")\n'
        f'set(CMAKE_{lang}_COMPILER_ID "{ident}")\n'
        f'set(CMAKE_{lang}_COMPILER_VERSION "{version}")\n'
    )


def executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


# database_compiler


def test_compiler_from_arguments(tmp_path):
    ccdir = database(tmp_path, entry(args=["/opt/llvm/bin/clang++", "-c", "a.cpp"]))
    assert database_compiler(ccdir) == "/opt/llvm/bin/clang++"


def test_compiler_from_command_past_wrapper(tmp_path):
    ccdir = database(tmp_path, entry(command="/usr/bin/ccache /usr/bin/clang++-22 -c a.cpp"))
    assert database_compiler(ccdir) == "/usr/bin/clang++-22"


def test_relative_compiler_is_relative_to_entry_directory(tmp_path):
    ccdir = database(tmp_path, entry(args=["tools/clang++", "-c", "a.cpp"], directory="/src"))
    assert database_compiler(ccdir) == "/src/tools/clang++"


@pytest.mark.parametrize("content", ["", "{}", "[]", "not json"])
def test_no_usable_database(tmp_path, content):
    (tmp_path / "compile_commands.json").write_text(content)
    assert database_compiler(tmp_path) is None


# build_compiler


def test_versioned_clang_name(tmp_path):
    ccdir = database(tmp_path, entry(args=["/usr/bin/clang++-21", "-c", "a.cpp"]))
    assert build_compiler(ccdir) == BuildCompiler("/usr/bin/clang++-21", True, "21")


def test_clang_major_from_cmake(tmp_path):
    ccdir = database(tmp_path, entry(args=["/opt/llvm@22/bin/clang++", "-c", "a.cpp"]))
    cmake_record(ccdir, "Clang", "22.1.8")
    assert build_compiler(ccdir) == BuildCompiler("/opt/llvm@22/bin/clang++", True, "22")


def test_generic_name_identified_by_cmake(tmp_path):
    ccdir = database(tmp_path, entry(args=["/usr/bin/c++", "-c", "a.cpp"]))
    cmake_record(ccdir, "Clang", "20.1.0", lang="C")
    assert build_compiler(ccdir) == BuildCompiler("/usr/bin/c++", True, "20")


def test_apple_clang_has_no_llvm_major(tmp_path):
    ccdir = database(tmp_path, entry(args=["/usr/bin/c++", "-c", "a.cpp"]))
    cmake_record(ccdir, "AppleClang", "17.0.0")
    assert build_compiler(ccdir) == BuildCompiler("/usr/bin/c++", True, None)


def test_gcc_is_not_clang(tmp_path):
    ccdir = database(tmp_path, entry(args=["/usr/bin/g++-14", "-c", "a.cpp"]))
    cmake_record(ccdir, "GNU", "14.2.0")
    assert build_compiler(ccdir) == BuildCompiler("/usr/bin/g++-14", False, None)


def test_symlinked_compiler_name_resolved(tmp_path):
    real = executable(tmp_path / "llvm-22/bin/clang-22")
    link = tmp_path / "bin/cc"
    link.parent.mkdir()
    link.symlink_to(real)
    ccdir = database(tmp_path / "build", entry(args=[str(link), "-c", "a.c"]))
    assert build_compiler(ccdir) == BuildCompiler(str(link), True, "22")


# sibling_clangds


def test_siblings_named_and_resolved(tmp_path):
    real = executable(tmp_path / "Cellar/llvm/bin/clang")
    link = tmp_path / "opt/llvm/bin/clang++"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)
    siblings = sibling_clangds(BuildCompiler(str(link), True, None))
    assert siblings == [str(link.parent / "clangd"), str(real.parent.resolve() / "clangd")]


def test_no_siblings_for_gcc():
    assert sibling_clangds(BuildCompiler("/usr/bin/g++", False, None)) == []


# clangd choice with a build tree


@pytest.fixture
def no_system_clangd(monkeypatch):
    monkeypatch.setattr(project.shutil, "which", lambda name: None)


def test_clangd_next_to_build_clang(tmp_path, no_system_clangd):
    compiler = executable(tmp_path / "llvm/bin/clang++")
    clangd = executable(tmp_path / "llvm/bin/clangd")
    ccdir = database(tmp_path / "build", entry(args=[str(compiler), "-c", "a.cpp"]))
    assert project.find_clangd({}, {}, ccdir) == str(clangd)


def test_pin_before_build(tmp_path, no_system_clangd):
    ccdir = database(tmp_path / "build", entry(args=["/x/bin/clang++-21", "-c", "a.cpp"]))
    candidates = project.clangd_candidates({}, {"clang_version": 22}, ccdir)
    assert candidates.index("/usr/lib/llvm-22/bin/clangd") < candidates.index("/x/bin/clangd")
    assert candidates.index("/x/bin/clangd") < candidates.index("/usr/lib/llvm-21/bin/clangd")


def test_build_major_before_any_clangd(tmp_path, no_system_clangd):
    ccdir = database(tmp_path / "build", entry(args=["/x/bin/clang++-21", "-c", "a.cpp"]))
    candidates = project.clangd_candidates({}, {}, ccdir)
    assert candidates[-1] == "/opt/homebrew/opt/llvm/bin/clangd"
    assert "/opt/homebrew/opt/llvm@21/bin/clangd" in candidates


def test_gcc_build_falls_back_to_any_clangd(tmp_path, no_system_clangd):
    ccdir = database(tmp_path / "build", entry(args=["/usr/bin/g++", "-c", "a.cpp"]))
    assert project.clangd_candidates({}, {}, ccdir) == ["/opt/homebrew/opt/llvm/bin/clangd"]


def test_not_found_names_build_major(tmp_path, monkeypatch, no_system_clangd):
    monkeypatch.setattr(project, "major_candidates", lambda m: [])
    monkeypatch.setattr(project, "sibling_clangds", lambda c: [])
    monkeypatch.setattr(project.os, "access", lambda p, m: False)
    ccdir = database(tmp_path / "build", entry(args=["/x/bin/clang++-21", "-c", "a.cpp"]))
    with pytest.raises(project.ClangdNotFound, match=r"llvm@21"):
        project.find_clangd({}, {}, ccdir)
