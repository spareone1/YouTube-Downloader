import os

# GUI 테스트는 창을 띄우지 않고 실행한다 (CI·Linux 서버에서도 동작)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
