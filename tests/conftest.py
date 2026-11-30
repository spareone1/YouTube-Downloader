import os

# GUI 테스트는 창을 띄우지 않고 실행한다 (CI·Linux 서버에서도 동작)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_runtest_logreport(report):
    """GitHub Actions에서 실패한 테스트를 주석(annotation)으로 남긴다 — 로그인 없이 API로 볼 수 있다."""
    if os.environ.get("GITHUB_ACTIONS") and report.failed:
        msg = str(report.longrepr).strip().splitlines()
        tail = " / ".join(line.strip() for line in msg[-6:] if line.strip())[:900]
        print(f"\n::error title={report.nodeid}::{tail}", flush=True)
