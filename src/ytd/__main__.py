"""진입점. 인자 없이 실행하면 GUI, `ytd video|audio|info ...` 처럼 실행하면 CLI."""
import importlib.util
import sys

_CLI_COMMANDS = {"video", "audio", "info", "--version", "-h", "--help"}


def main() -> int:
    args = sys.argv[1:]
    if "--selftest" in args:
        from ytd.selftest import main as selftest_main
        return selftest_main(args)
    if (args and args[0] in _CLI_COMMANDS) or importlib.util.find_spec("PySide6") is None:
        from ytd.cli import main as cli_main
        return cli_main(args or ["--help"])
    from ytd.gui.app import run
    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
