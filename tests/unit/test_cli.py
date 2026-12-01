from clangd_nav.cli import clangd_command


def test_command_order(tmp_path):
    (tmp_path / ".clangd").write_text("")
    (tmp_path / ".clangd-nav.toml").write_text(
        'build_dir = "out"\nclangd_args = ["--from-config"]\n'
    )
    cmd = clangd_command(tmp_path, {"CLANGD": "/x/clangd"}, ["--from-argv"])
    assert cmd == [
        "/x/clangd",
        "--clang-tidy=false",
        "--background-index",
        f"--compile-commands-dir={(tmp_path / 'out').resolve()}",
        "--from-argv",
        "--from-config",
    ]
