"""macOS 전용: 개발 모드(python으로 실행)에서 Dock·메뉴 막대에 "Python" 대신 앱 이름이 보이게 한다.

macOS는 실행 중인 번들(Python.app)의 Info.plist에서 이름을 가져온다. QApplication을 만들기 전에
메인 번들의 정보 사전에서 이름을 바꿔 두면 그 이름이 쓰인다. 패키징된 .app은 자체 Info.plist가 있어 필요 없다.
추가 패키지 없이 ctypes로 Objective-C 런타임을 부른다. 실패해도 조용히 넘어간다 (이름만 "Python"으로 남음).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import sys


def _runtime():
    lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    lib.objc_getClass.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = [ctypes.c_char_p]
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.sel_registerName.argtypes = [ctypes.c_char_p]
    addr = ctypes.cast(lib.objc_msgSend, ctypes.c_void_p).value
    # arm64에서는 objc_msgSend를 호출마다 정확한 시그니처로 불러야 한다
    p = ctypes.c_void_p
    send = ctypes.CFUNCTYPE(p, p, p)(addr)
    send_str = ctypes.CFUNCTYPE(p, p, p, ctypes.c_char_p)(addr)
    send_obj = ctypes.CFUNCTYPE(p, p, p, p)(addr)
    send_bool = ctypes.CFUNCTYPE(ctypes.c_bool, p, p, p)(addr)
    send_set = ctypes.CFUNCTYPE(None, p, p, p, p)(addr)
    return lib.objc_getClass, lib.sel_registerName, send, send_str, send_obj, send_bool, send_set


def _info_dict():
    cls, sel, send, send_str, send_obj, send_bool, send_set = _runtime()
    bundle = send(cls(b"NSBundle"), sel(b"mainBundle"))
    info = send(bundle, sel(b"infoDictionary")) if bundle else None

    def ns(text: str):
        return send_str(cls(b"NSString"), sel(b"stringWithUTF8String:"), text.encode("utf-8"))

    return info, ns, cls, sel, send, send_obj, send_bool, send_set


def set_app_name(name: str) -> bool:
    """QApplication을 만들기 전에 부를 것. 바꿨으면 True."""
    if sys.platform != "darwin" or getattr(sys, "frozen", False):
        return False
    try:
        info, ns, cls, sel, _send, _send_obj, send_bool, send_set = _info_dict()
        if not info:
            return False
        # 수정 가능한 사전일 때만 (아니면 setObject:forKey:가 예외로 프로세스를 죽인다)
        if not send_bool(info, sel(b"isKindOfClass:"), cls(b"NSMutableDictionary")):
            return False
        for key in ("CFBundleName", "CFBundleDisplayName"):
            send_set(info, sel(b"setObject:forKey:"), ns(name), ns(key))
        return True
    except (OSError, AttributeError, TypeError, ValueError):
        return False


def current_app_name() -> str | None:
    """확인용: 메인 번들 정보 사전의 CFBundleName."""
    if sys.platform != "darwin":
        return None
    info, ns, _cls, sel, send, send_obj, _b, _s = _info_dict()
    if not info:
        return None
    value = send_obj(info, sel(b"objectForKey:"), ns("CFBundleName"))
    if not value:
        return None
    utf8 = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p)(
        ctypes.cast(ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc")).objc_msgSend, ctypes.c_void_p).value)
    raw = utf8(value, sel(b"UTF8String"))
    return raw.decode("utf-8") if raw else None
