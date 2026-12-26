"""Read the current libwayland-client registry without binding any globals."""
import ctypes as C
import sys


def globals_snapshot():
    """Return globals by registry name; None means the roundtrip failed."""
    lib = C.CDLL('libwayland-client.so.0')
    lib.wl_display_connect.argtypes = [C.c_char_p]
    lib.wl_display_connect.restype = C.c_void_p
    lib.wl_display_disconnect.argtypes = [C.c_void_p]
    lib.wl_display_roundtrip.argtypes = [C.c_void_p]
    lib.wl_display_roundtrip.restype = C.c_int
    lib.wl_proxy_get_version.argtypes = [C.c_void_p]
    lib.wl_proxy_get_version.restype = C.c_uint32
    lib.wl_proxy_marshal_flags.argtypes = [C.c_void_p, C.c_uint32, C.c_void_p, C.c_uint32, C.c_uint32]
    lib.wl_proxy_marshal_flags.restype = C.c_void_p
    lib.wl_proxy_add_listener.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
    lib.wl_proxy_add_listener.restype = C.c_int
    lib.wl_proxy_destroy.argtypes = [C.c_void_p]
    global_fn = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32, C.c_char_p, C.c_uint32)
    remove_fn = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32)

    class Listener(C.Structure):
        _fields_ = [('global_event', global_fn), ('remove_event', remove_fn)]

    globals_ = {}

    @global_fn
    def on_global(_data, _registry, name, interface, version):
        globals_[name] = (interface, version)

    @remove_fn
    def on_remove(_data, _registry, name):
        globals_.pop(name, None)

    listener = Listener(on_global, on_remove)
    display = lib.wl_display_connect(None)
    if not display:
        return None
    registry = None
    try:
        # wl_display.get_registry is opcode 1, wl_registry is a constructor.
        interface = C.addressof(C.c_byte.in_dll(lib, 'wl_registry_interface'))
        registry = lib.wl_proxy_marshal_flags(display, 1, interface,
            lib.wl_proxy_get_version(display), 0, C.c_void_p())
        if not registry or lib.wl_proxy_add_listener(registry, C.byref(listener), None) != 0:
            return None
        return globals_ if lib.wl_display_roundtrip(display) >= 0 else None
    finally:
        if registry:
            lib.wl_proxy_destroy(registry)
        lib.wl_display_disconnect(display)


def advertises(interface, version=1):
    """Whether the compositor offers this interface, at this version or newer."""
    globals_ = globals_snapshot()
    return globals_ is not None and any(
        name == interface and offered >= version for name, offered in globals_.values())


def exit_status(supported, missing):
    """Run one check for a caller that only reads the exit status, and say why it failed."""
    try:
        ok = supported()
    except (OSError, AttributeError) as error:
        print(str(error), file=sys.stderr)
        ok = False
    if not ok:
        print(missing, file=sys.stderr)
    return 0 if ok else 1
