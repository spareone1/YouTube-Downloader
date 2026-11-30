"""진입점: GUI 실행. `--selftest`는 빌드 확인용 자체 점검."""
import sys


def main() -> int:
    args = sys.argv[1:]
    if "--selftest" in args:
        from ytd.selftest import main as selftest_main
        return selftest_main(args)
    from ytd.gui.app import run
    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
