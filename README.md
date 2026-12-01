# clangd-nav

clangd for **navigation only**, for coding agents such as Claude Code and opencode:
definition, references, hover, symbols, implementations, call hierarchy. No diagnostics.

**Status: alpha.** The proxy and the clangd and compile database lookup work. `--doctor`,
`--self-test` and `install` are planned, see the [roadmap](#roadmap).

MIT licensed, see [LICENSE](LICENSE).

## Why

- **Diagnostics are often owned elsewhere.** Many C and C++ projects run clang-format and
  clang-tidy through their own scripts and enforce them in a commit hook or CI. Another stream of
  the same findings after every edit is noise to an agent, and the two can disagree.
- **clangd has no switch to turn diagnostics off.** `--clang-tidy=false` stops clang-tidy, but
  compiler errors are still pushed. So `clangd-nav` is a proxy on stdio between the client and
  clangd that removes diagnostics and passes everything else through unchanged.
- **Claude Code can drop diagnostics by itself, opencode cannot.** A Claude Code plugin's
  `lspServers` entry accepts `"diagnostics": false`. opencode has no such switch per server.
  `clangd-nav` filters for every client; in a Claude plugin, set the flag as well.
- **Finding the right clangd and compile database.** An agent launches one fixed command. For a
  CMake project, that command has to pick the clangd the project pins and the build tree that
  holds `compile_commands.json`, or navigation silently stops at the first project header.
- **The IDE is unaffected.** An IDE starts its own clangd, with the project's `.clangd`, at full
  features.

## Install

Requires Python 3.11 or later, and clangd.

```
uv tool install git+https://github.com/Meirdrarel/clangd-nav
```

This puts `clangd-nav` in `~/.local/bin`, with its own Python. `pipx install` works too.

### Claude Code

In a plugin's `.claude-plugin/plugin.json` (or its marketplace entry):

```json
"lspServers": {
  "clangd-nav": {
    "command": "clangd-nav",
    "extensionToLanguage": {
      ".c": "c", ".h": "cpp", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hxx": "cpp"
    },
    "diagnostics": false
  }
}
```

Disable any other clangd plugin, such as the official `clangd-lsp`.

### opencode

In `~/.config/opencode/opencode.json`:

```json
"lsp": {
  "clangd": { "disabled": true },
  "clangd-nav": {
    "command": ["clangd-nav"],
    "extensions": [".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hxx"]
  }
}
```

## How it works

### Project root

The launch directory if it holds a `.clangd`, else its git repository (`git rev-parse
--show-toplevel`), else the launch directory. It is fixed at startup: a session that moves to
another repository keeps navigating the first one.

### Which clangd

1. `$CLANGD`.
2. If the project pins a clang major N (`$CLANG_VERSION`, else `clang_version` in
   `.clangd-nav.toml`): `/opt/homebrew/opt/llvm@N/bin/clangd`, `/usr/lib/llvm-N/bin/clangd`,
   then `clangd-N` on `PATH`.
3. If the build was configured with clang (read from the compile database below, skipping
   `ccache`-style launchers): the `clangd` next to that compiler, then the same places as in 2
   for its major. The major comes from the compiler's name (`clang++-22`) or from CMake's
   record in `CMakeFiles/<version>/CMake<LANG>Compiler.cmake`. No configuration is needed.
4. `/opt/homebrew/opt/llvm/bin/clangd`, then `clangd` on `PATH`. For navigation any recent
   major will do, so GCC builds land here.

If none is found, it exits with a message saying what to install.

### Which compile database

It is passed to clangd as `--compile-commands-dir`, which overrides `.clangd`'s
`CompilationDatabase`. The first that applies:

1. `$CLANGD_NAV_BUILD_DIR`, else `build_dir` in `.clangd-nav.toml`, relative to the project.
2. `build/`, if it holds `compile_commands.json`.
3. The most recently configured `build-*/` or `cmake-build-*/` holding one.

Without one, clangd guesses flags and finds no project header. CMake writes the database only
with `CMAKE_EXPORT_COMPILE_COMMANDS=ON`.

### clangd arguments

`--clang-tidy=false --background-index --compile-commands-dir=DIR`, then the arguments given to
`clangd-nav`, then `clangd_args` from `.clangd-nav.toml`.

### What is filtered

From clangd to the client:

- `textDocument/publishDiagnostics` notifications are dropped.
- `diagnosticProvider` is removed from the `initialize` result.

From the client to clangd:

- `textDocument/diagnostic` and `workspace/diagnostic` requests are answered with an empty
  report and never forwarded.

Everything else passes byte for byte. The exit status is clangd's.

## Configuration

Environment variables win over the file.

| Variable | Effect |
|---|---|
| `CLANGD` | clangd executable |
| `CLANG_VERSION` | pinned clang major, only needed to override the build's own clang |
| `CLANGD_NAV_BUILD_DIR` | compile database directory, relative to the project |

Optional `.clangd-nav.toml` at the project root. Unknown keys are an error.

```toml
clang_version = 22
build_dir = "cmake-build-debug"
clangd_args = ["--header-insertion=never"]
```

## Known limits

- **One build configuration at a time.** clangd uses one compile command per file. Code in the
  inactive branch of an `#if` is not indexed, for example a platform-specific path on another
  platform. Choose the configuration with `build_dir`; for the other branch, use text search or
  an IDE on that platform.
- **Generated headers need a build.** Navigation through moc, uic or `configure_file` output
  works only once the build tree has produced them.
- **Switching configuration needs a restart** of the LSP server.
- **One project per server.**

## Roadmap

1. **Done.** Package the proxy: console script, `uv tool install`, configuration file.
2. **Project override:** if the project ships its own `scripts/clangd-nav`, exec it instead.
3. **`clangd-nav --doctor`:** explain what serve would do and what is wrong:
   - the project root, the clangd chosen with its version, and whether it came from a pin,
     the build's compiler or the fallback;
   - the compile database chosen and which rule chose it;
   - the database older than any `CMakeLists.txt` or `cmake/*.cmake`;
   - `CMAKE_EXPORT_COMPILE_COMMANDS` not set, so only an IDE's build tree has a database;
   - project headers present in no include directory: generated headers that need a build;
   - `.cache/` (clangd's background index) not ignored by git;
   - competing clangd servers still enabled in Claude Code or opencode.
4. **Robustness:**
   - buffered message reading, and headers other than `Content-Length`;
   - stop clangd when the client's input ends, and pass SIGTERM and SIGINT on;
   - answer `workspace/diagnostic/refresh` locally;
   - with `CLANGD_NAV_DEBUG=1`, log each dropped message on stderr.
5. **CMake presets and `--query-driver`:**
   - `preset = "debug"` or `$CLANGD_NAV_PRESET` selects a preset's `binaryDir`;
   - pass the database's compiler as `--query-driver`, so standard-library headers resolve
     with `-stdlib=libstdc++` on Linux.
6. **`clangd-nav --self-test`**, and a fixture CMake project:
   - open a translation unit in memory with an error appended;
   - ask for a definition through the proxy, and check that no diagnostics come through;
   - `--raw` runs the same against plain clangd, which must report the error: that control is
     what makes a pass mean something.
7. **`clangd-nav install` / `uninstall [--claude] [--opencode]`:** write the Claude plugin entry
   and the opencode configuration, and disable competing servers. The Claude plugin will ship in
   this repository.
8. **CI:** macOS and Linux, clangd 20 to 22.

## Related projects

Checked in December 2026. None combines the diagnostics filter with clangd and CMake discovery.

| Project | What it does |
|---|---|
| Claude Code `lspServers.*.diagnostics: false` | Built in: no diagnostics pushed after edits. Claude Code only. |
| [stay-fresh-lsp-proxy](https://github.com/iloom-ai/stay-fresh-lsp-proxy) (MIT, TypeScript) | Drops or severity-filters `publishDiagnostics` for any server; Claude Code plugins for TypeScript, Python, Rust. No clangd or CMake logic. |
| [clangd-lsp-proxy](https://github.com/barbedo/clangd-lsp-proxy) (MIT, Python) | Switches clangd binary and compile database at runtime through an MCP control channel. No filtering. |
| [lsp-filter](https://github.com/jacobdufault/lsp-filter) (Apache-2.0, Go, inactive) | Rewrites a server's `initialize` capabilities. |
| [clangd-mcp-server](https://github.com/felipeerias/clangd-mcp-server) and similar | Navigation as MCP tools rather than through LSP. |

## Development

Python standard library only at runtime. `uv` for the environment, pytest and ruff for
development.

```
uv sync                          # creates .venv, usable as the IDE's interpreter
uv run pytest
uv run ruff check && uv run ruff format --check
uv tool install --editable .     # clangd-nav on PATH runs the working copy
```

Layout:

```
src/clangd_nav/
  cli.py        entry point, builds the clangd command
  project.py    project root, configuration file, clangd and compile database lookup
  lsp.py        message framing
  proxy.py      the filter
tests/unit/     a fake LSP server for the filter, temporary directories for the lookups
```
