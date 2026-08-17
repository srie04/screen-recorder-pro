"""WASAPI loopback capture via Windows COM (ctypes). FFmpeg has no WASAPI indev."""

from __future__ import annotations

import ctypes
import struct
import threading
import time
import wave
from ctypes import POINTER, byref, c_byte, c_uint32, c_void_p
from ctypes import wintypes
from pathlib import Path

ole32 = ctypes.windll.ole32
ole32.CoTaskMemFree.argtypes = [c_void_p]
ole32.CoInitializeEx.argtypes = [c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = wintypes.LONG
ole32.CoUninitialize.restype = None
ole32.CoCreateInstance.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    POINTER(c_void_p),
]
ole32.CoCreateInstance.restype = wintypes.LONG

CLSCTX_ALL = 23
COINIT_MULTITHREADED = 0
DEVICE_STATE_ACTIVE = 1
STGM_READ = 0
eRender = 0
eCapture = 1
eConsole = 0
eCommunications = 2
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM = 0x80000000
AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY = 0x08000000
AUDCLNT_BUFFERFLAGS_SILENT = 1
REFTIMES_PER_SEC = 10_000_000
WAVE_FORMAT_IEEE_FLOAT = 3
WAVE_FORMAT_EXTENSIBLE = 0xFFFE
VT_LPWSTR = 31


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", c_byte * 8),
    ]


def _guid(d1: int, d2: int, d3: int, d4: tuple[int, ...]) -> GUID:
    g = GUID()
    g.Data1 = d1
    g.Data2 = d2
    g.Data3 = d3
    for i, b in enumerate(d4):
        g.Data4[i] = b
    return g


CLSID_MMDeviceEnumerator = _guid(
    0xBCDE0395, 0xE52F, 0x467C, (0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E)
)
IID_IMMDeviceEnumerator = _guid(
    0xA95664D2, 0x9614, 0x4F35, (0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6)
)
IID_IAudioClient = _guid(
    0x1CB9AD4C, 0xDBFA, 0x4C32, (0xB1, 0x78, 0xC2, 0xF5, 0x68, 0xA7, 0x03, 0xB2)
)
IID_IAudioCaptureClient = _guid(
    0xC8ADBD64, 0xE71E, 0x48A0, (0xA4, 0xDE, 0x18, 0x5C, 0x39, 0x5C, 0xD3, 0x17)
)
IID_IPropertyStore = _guid(
    0x886D8EEB, 0x8CF2, 0x4446, (0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99)
)
PKEY_Device_FriendlyName = (
    _guid(0xA45C254E, 0xDF1C, 0x4EFD, (0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0)),
    14,
)
KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = _guid(
    0x00000003, 0x0000, 0x0010, (0x80, 0x00, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71)
)


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
        ("wReserved2", wintypes.WORD),
        ("wReserved3", wintypes.WORD),
        ("data", ctypes.c_void_p),
    ]


def _check(hr: int, what: str) -> None:
    hr = ctypes.c_int32(hr).value
    if hr < 0:
        raise LoopbackError(f"{what} failed HRESULT=0x{hr & 0xFFFFFFFF:08X}")


def _vtbl(obj: c_void_p, index: int, restype, *argtypes):
    this = ctypes.cast(obj, POINTER(c_void_p))
    vtbl = ctypes.cast(this[0], POINTER(c_void_p))
    func = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)(vtbl[index])
    return lambda *args: func(obj, *args)


def _release(obj: c_void_p | None) -> None:
    if not obj:
        return
    _vtbl(obj, 2, wintypes.ULONG)()


class LoopbackError(RuntimeError):
    pass


def _enumerator() -> c_void_p:
    enum = c_void_p()
    hr = ole32.CoCreateInstance(
        byref(CLSID_MMDeviceEnumerator),
        None,
        CLSCTX_ALL,
        byref(IID_IMMDeviceEnumerator),
        byref(enum),
    )
    _check(hr, "CoCreateInstance(MMDeviceEnumerator)")
    return enum


def _friendly_name(device: c_void_p) -> str:
    store = c_void_p()
    open_store = _vtbl(device, 4, wintypes.LONG, wintypes.DWORD, POINTER(c_void_p))
    hr = open_store(STGM_READ, byref(store))
    if hr < 0 or not store:
        return ""
    try:
        key = PROPERTYKEY()
        key.fmtid = PKEY_Device_FriendlyName[0]
        key.pid = PKEY_Device_FriendlyName[1]
        prop = PROPVARIANT()
        get_value = _vtbl(store, 5, wintypes.LONG, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))
        hr = get_value(byref(key), byref(prop))
        if hr < 0 or prop.vt != VT_LPWSTR or not prop.data:
            return ""
        return ctypes.wstring_at(prop.data)
    finally:
        _release(store)


def _enum_endpoints(data_flow: int) -> list[tuple[str, c_void_p]]:
    enum = _enumerator()
    try:
        coll = c_void_p()
        enum_ep = _vtbl(
            enum, 3, wintypes.LONG, wintypes.DWORD, wintypes.DWORD, POINTER(c_void_p)
        )
        _check(enum_ep(data_flow, DEVICE_STATE_ACTIVE, byref(coll)), "EnumAudioEndpoints")
        try:
            count = c_uint32()
            get_count = _vtbl(coll, 3, wintypes.LONG, POINTER(c_uint32))
            _check(get_count(byref(count)), "GetCount")
            item = _vtbl(coll, 4, wintypes.LONG, wintypes.UINT, POINTER(c_void_p))
            out: list[tuple[str, c_void_p]] = []
            label = "Output" if data_flow == eRender else "Input"
            for i in range(count.value):
                dev = c_void_p()
                _check(item(i, byref(dev)), "Item")
                name = _friendly_name(dev) or f"{label} {i}"
                out.append((name, dev))
            return out
        finally:
            _release(coll)
    finally:
        _release(enum)


def _enum_render_devices() -> list[tuple[str, c_void_p]]:
    return _enum_endpoints(eRender)


def _list_endpoint_names(data_flow: int) -> list[str]:
    ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    devices: list[c_void_p] = []
    try:
        pairs = _enum_endpoints(data_flow)
        names = [p[0] for p in pairs]
        devices = [p[1] for p in pairs]
        return names
    except Exception:
        return []
    finally:
        for dev in devices:
            _release(dev)
        ole32.CoUninitialize()


def list_output_devices() -> list[str]:
    return _list_endpoint_names(eRender)


def list_input_devices() -> list[str]:
    return _list_endpoint_names(eCapture)


def _default_endpoint_name(data_flow: int, role: int) -> str | None:
    ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    enum = None
    dev = None
    name: str | None = None
    try:
        enum = _enumerator()
        dev = c_void_p()
        get_def = _vtbl(
            enum, 4, wintypes.LONG, wintypes.DWORD, wintypes.DWORD, POINTER(c_void_p)
        )
        _check(get_def(data_flow, role, byref(dev)), "GetDefaultAudioEndpoint")
        name = _friendly_name(dev) or None
    except Exception:
        name = None
    finally:
        _release(dev)
        _release(enum)
        ole32.CoUninitialize()
    return name


def default_output_name() -> str | None:
    name = _default_endpoint_name(eRender, eConsole)
    if name:
        return name
    names = list_output_devices()
    return names[0] if names else None


def default_input_name() -> str | None:
    name = _default_endpoint_name(eCapture, eCommunications)
    if name:
        return name
    name = _default_endpoint_name(eCapture, eConsole)
    if name:
        return name
    names = list_input_devices()
    return names[0] if names else None


def _device_by_name(name: str, data_flow: int) -> c_void_p:
    pairs = _enum_endpoints(data_flow)
    match = None
    leftover: list[c_void_p] = []
    wanted = name.casefold()
    for friendly, dev in pairs:
        if match is None and friendly.casefold() == wanted:
            match = dev
        else:
            leftover.append(dev)
    for dev in leftover:
        _release(dev)
    kind = "Output" if data_flow == eRender else "Input"
    if match is None:
        raise LoopbackError(f"{kind} device not found: {name}")
    return match


def _float_to_int16(raw: bytes, channels: int) -> bytes:
    count = len(raw) // 4
    floats = struct.unpack("<" + "f" * count, raw)
    samples = []
    for val in floats:
        clamped = max(-1.0, min(1.0, val))
        samples.append(int(clamped * 32767))
    return struct.pack("<" + "h" * len(samples), *samples)


def _capture_loop(
    wav_path: Path,
    device_name: str,
    stop: threading.Event,
    error: list[str],
    loopback: bool,
) -> None:
    ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    device = None
    client = None
    capture = None
    fmt_ptr = None
    wav: wave.Wave_write | None = None
    try:
        data_flow = eRender if loopback else eCapture
        device = _device_by_name(device_name, data_flow)
        client = c_void_p()
        activate = _vtbl(
            device,
            3,
            wintypes.LONG,
            POINTER(GUID),
            wintypes.DWORD,
            c_void_p,
            POINTER(c_void_p),
        )
        _check(activate(byref(IID_IAudioClient), CLSCTX_ALL, None, byref(client)), "Activate")

        fmt_ptr = c_void_p()
        get_mix = _vtbl(client, 8, wintypes.LONG, POINTER(c_void_p))
        _check(get_mix(byref(fmt_ptr)), "GetMixFormat")
        fmt = ctypes.cast(fmt_ptr, POINTER(WAVEFORMATEX)).contents
        channels = fmt.nChannels
        rate = fmt.nSamplesPerSec
        bits = fmt.wBitsPerSample
        tag = fmt.wFormatTag
        is_float = tag == WAVE_FORMAT_IEEE_FLOAT
        if tag == WAVE_FORMAT_EXTENSIBLE and bits == 32:
            is_float = True

        flags = AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY
        if loopback:
            flags |= AUDCLNT_STREAMFLAGS_LOOPBACK
        initialize = _vtbl(
            client,
            3,
            wintypes.LONG,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_int64,
            ctypes.c_int64,
            c_void_p,
            c_void_p,
        )
        _check(
            initialize(
                AUDCLNT_SHAREMODE_SHARED,
                flags,
                REFTIMES_PER_SEC,
                0,
                fmt_ptr,
                None,
            ),
            "IAudioClient.Initialize",
        )

        capture = c_void_p()
        get_service = _vtbl(client, 14, wintypes.LONG, POINTER(GUID), POINTER(c_void_p))
        _check(get_service(byref(IID_IAudioCaptureClient), byref(capture)), "GetService")

        start = _vtbl(client, 10, wintypes.LONG)
        _check(start(), "IAudioClient.Start")

        wav_path.parent.mkdir(parents=True, exist_ok=True)
        wav = wave.open(str(wav_path), "wb")
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)

        get_next = _vtbl(capture, 5, wintypes.LONG, POINTER(c_uint32))
        get_buf = _vtbl(
            capture,
            3,
            wintypes.LONG,
            POINTER(c_void_p),
            POINTER(c_uint32),
            POINTER(c_uint32),
            c_void_p,
            c_void_p,
        )
        release_buf = _vtbl(capture, 4, wintypes.LONG, wintypes.UINT)

        started = time.monotonic()
        frames_written = 0
        bytes_per_frame = channels * 2

        def pad_to_clock() -> None:
            nonlocal frames_written
            expected = int((time.monotonic() - started) * rate)
            missing = expected - frames_written
            if missing > 0:
                wav.writeframes(b"\x00" * missing * bytes_per_frame)
                frames_written += missing

        while not stop.is_set():
            packet = c_uint32()
            hr = get_next(byref(packet))
            if hr < 0:
                break
            if packet.value == 0:
                pad_to_clock()
                time.sleep(0.01)
                continue
            data = c_void_p()
            frames = c_uint32()
            flags_out = c_uint32()
            hr = get_buf(byref(data), byref(frames), byref(flags_out), None, None)
            if hr < 0:
                break
            nbytes = frames.value * fmt.nBlockAlign
            if flags_out.value & AUDCLNT_BUFFERFLAGS_SILENT:
                chunk = b"\x00" * (frames.value * bytes_per_frame)
            else:
                raw = ctypes.string_at(data, nbytes)
                if is_float:
                    chunk = _float_to_int16(raw, channels)
                elif bits == 16:
                    chunk = raw
                else:
                    chunk = raw
            wav.writeframes(chunk)
            frames_written += frames.value
            release_buf(frames.value)
        pad_to_clock()
    except Exception as exc:
        error.append(str(exc))
    finally:
        if client:
            try:
                _vtbl(client, 11, wintypes.LONG)()
            except Exception:
                pass
        if wav is not None:
            wav.close()
        if fmt_ptr:
            ole32.CoTaskMemFree(fmt_ptr)
        _release(capture)
        _release(client)
        _release(device)
        ole32.CoUninitialize()


class LoopbackRecorder:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._error: list[str] = []

    def start(self, wav_path: Path, device_name: str, *, loopback: bool = True) -> None:
        self.stop()
        self._stop = threading.Event()
        self._error = []
        self._thread = threading.Thread(
            target=_capture_loop,
            args=(wav_path, device_name, self._stop, self._error, loopback),
            daemon=True,
        )
        self._thread.start()
        time.sleep(0.35)
        if self._error:
            raise LoopbackError(self._error[0])
        if not self._thread.is_alive():
            kind = "Loopback" if loopback else "Microphone"
            raise LoopbackError(self._error[0] if self._error else f"{kind} thread died")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        if self._error:
            # capture already finished; surface next start if needed
            self._error = []
