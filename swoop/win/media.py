"""Volume, brightness and whatever is playing, told to Windows directly. No buttons, no focus, no guessing."""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import time
from dataclasses import dataclass

from .. import win  # noqa: F401 - decides how COM starts

log = logging.getLogger(__name__)


# -- volume ----------------------------------------------------------------------


def _speaker():
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    from ctypes import POINTER, c_float, c_int, c_uint, c_ulong, c_void_p

    global _Volume
    if _Volume is None:
        class Volume(IUnknown):
            _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            _methods_ = [
                COMMETHOD([], HRESULT, "_a"), COMMETHOD([], HRESULT, "_b"), COMMETHOD([], HRESULT, "_c"), COMMETHOD([], HRESULT, "_d"),
                COMMETHOD([], HRESULT, "SetLevel", (["in"], c_float, "level"), (["in"], c_void_p, "why")),
                COMMETHOD([], HRESULT, "_e"),
                COMMETHOD([], HRESULT, "GetLevel", (["out"], POINTER(c_float), "level")),
                COMMETHOD([], HRESULT, "_f"), COMMETHOD([], HRESULT, "_g"), COMMETHOD([], HRESULT, "_h"), COMMETHOD([], HRESULT, "_i"),
                COMMETHOD([], HRESULT, "SetMute", (["in"], c_int, "mute"), (["in"], c_void_p, "why")),
                COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int), "mute"))]

        class Device(IUnknown):
            _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
            _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_ulong, "context"), (["in"], c_void_p, "with_"),
                                   (["out"], POINTER(POINTER(IUnknown)), "out"))]

        class Devices(IUnknown):
            _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            _methods_ = [COMMETHOD([], HRESULT, "_a"), COMMETHOD([], HRESULT, "Default", (["in"], c_uint, "flow"), (["in"], c_uint, "role"),
                                                                (["out"], POINTER(POINTER(Device)), "device"))]
        _Volume = Volume, Devices
    volume, devices = _Volume
    comtypes.CoInitializeEx(0)
    found = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), devices, 1)
    return found.Default(0, 1).Activate(volume._iid_, 1, None).QueryInterface(volume)


_Volume = None


def volume(to: int | None = None) -> int:
    """The volume in percent, after setting it if asked."""
    speaker = _speaker()
    if to is not None:
        to = max(0, min(100, to))
        speaker.SetLevel(to / 100, None)
        if to:
            speaker.SetMute(0, None)
    return round(speaker.GetLevel() * 100)


def mute(on: bool) -> None:
    _speaker().SetMute(int(on), None)


# -- brightness --------------------------------------------------------------------


def brightness(to: int | None = None, by: int = 0) -> int | None:
    """In percent, or None for a screen that can't be told."""
    goal = f"[Math]::Max(0,[Math]::Min(100,{int(to)}))" if to is not None else f"[Math]::Max(5,[Math]::Min(100,$now+({int(by)})))"
    script = ("$ErrorActionPreference='Stop'; $now=(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness; "
              f"$to={goal}; Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1 | "
              "Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=[uint32]0;Brightness=[byte]$to} | Out-Null; $to")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=12,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        return int(done.stdout.strip()) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# -- what is playing ---------------------------------------------------------------


@dataclass
class Playing:
    app: str
    title: str
    artist: str
    playing: bool
    at: float  # seconds
    length: float
    can_next: bool
    can_previous: bool
    can_seek: bool


PLAYING = 4


class Player:
    """The media session Windows shows in its own volume flyout: YouTube in any browser, Spotify, VLC and so on."""

    def __init__(self, front: str = "", playing: bool = True, title: str = "") -> None:
        """playing: about what can be heard, wherever it is. Otherwise about the app in front first."""
        self.front, self.playing, self.chosen = front.casefold().removeprefix("ms"), playing, ""
        self.site = "youtube" if re.fullmatch(r"YouTube(?: Music)?", title) else ""  # an installed site is an app of its own, run by the browser

    def _run(self, work):
        async def bounded():
            return await asyncio.wait_for(work(), 3)
        try:
            return asyncio.run(bounded())
        except Exception as e:
            log.info("media session: %r", e)
            return None

    async def _session(self):
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

        manager = await Manager.request_async()
        sessions = list(manager.get_sessions())
        if not sessions:
            return None
        current = manager.get_current_session()
        return self.choose(sessions, current.source_app_user_model_id if current else "")

    def owns(self, player: str) -> bool:
        """Whether this player belongs to the window in front."""
        player = player.casefold()
        return self.site in player if self.site else bool(self.front) and self.front in player

    def choose(self, sessions: list, current: str):
        """The one that is meant. Once chosen it stays, or a check after "pause" would look at another player."""
        for s in sessions:
            if s.source_app_user_model_id == self.chosen:
                return s

        def worth(s) -> tuple:
            here = self.owns(s.source_app_user_model_id)
            on = s.get_playback_info().playback_status == PLAYING
            return (on, here) if self.playing else (here, not on), s.source_app_user_model_id == current
        best = max(sessions, key=worth)
        self.chosen = best.source_app_user_model_id
        return best

    def now(self) -> Playing | None:
        async def work():
            s = await self._session()
            if not s:
                return None
            info, line, what = s.get_playback_info(), s.get_timeline_properties(), await s.try_get_media_properties_async()
            at = line.position.total_seconds()
            if info.playback_status == PLAYING:  # the position is from the last report
                from datetime import datetime, timezone
                at += max(0.0, (datetime.now(timezone.utc) - line.last_updated_time).total_seconds()) if line.last_updated_time.year > 2000 else 0
            c = info.controls
            return Playing(s.source_app_user_model_id, what.title, what.artist, info.playback_status == PLAYING, at, line.end_time.total_seconds(),
                           c.is_next_enabled, c.is_previous_enabled, c.is_playback_position_enabled)
        return self._run(work)

    def tell(self, what: str, seconds: float = 0) -> bool:
        async def work():
            s = await self._session()
            if not s:
                return False
            if what == "seek":
                return await s.try_change_playback_position_async(int(seconds * 10_000_000))
            return await {"play": s.try_play_async, "pause": s.try_pause_async, "next": s.try_skip_next_async, "previous": s.try_skip_previous_async}[what]()
        return bool(self._run(work))

    def become(self, playing: bool, longest: float = 1.5) -> bool:
        """Did it really start, or stop?"""
        end = time.monotonic() + longest
        while time.monotonic() < end:
            now = self.now()
            if now and now.playing == playing:
                return True
            time.sleep(0.08)
        return False
