#!/usr/bin/env python3
"""Read-only background log watcher and cross-platform startup task CLI."""

import argparse
import ctypes
import datetime
import gzip
import hashlib
import json
import os
import plistlib
import re
import signal
import sqlite3
import subprocess
import sys
import time
import zlib
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr is not None and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
import sb_ledger  # noqa: E402

ROOT = TOOLS_DIR.parent
PID_PATH: Path = ROOT / "data" / "watcher.pid"
LOG_PATH: Path = ROOT / "data" / "watcher.log"
TASK_NAME = "SkyblockAgentWatcher"
LAUNCHD_LABEL = "com.skyblockagent.watcher"
SYSTEMD_UNIT_NAME = "skyblock-agent-watcher.service"
MAX_LOG_BYTES = 256 * 1024

_GZ_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-|\.)")
_LOG_TIME_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\]")

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


def _safe_print(text: str) -> None:
    if sys.stdout is not None:
        print(text)


def write_watcher_log(
    message: str,
    log_path: Path = LOG_PATH,
    max_bytes: int = MAX_LOG_BYTES,
) -> None:
    """Append a UTC-timestamped line to watcher.log, rotating to .log.old at max_bytes."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        try:
            if log_path.stat().st_size >= max_bytes:
                old_path = log_path.with_name(f"{log_path.name}.old")
                os.replace(log_path, old_path)
        except OSError:
            pass
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(log_path, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"[{ts}] {message}\n")


def is_pid_running(pid: int) -> bool:
    """Return True if a process with the given PID is currently active."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel32.GetExitCodeProcess.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
        try:
            exit_code = ctypes.c_uint32()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == _STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid_file(pid_path: Path = PID_PATH) -> int | None:
    """Read integer PID from pid_path, returning None if missing or invalid."""
    pid_path = Path(pid_path)
    if not pid_path.is_file():
        return None
    try:
        raw = pid_path.read_text(encoding="utf-8", errors="replace").strip()
        return int(raw) if raw else None
    except (OSError, ValueError):
        return None


def acquire_pid_lock(pid_path: Path = PID_PATH) -> int:
    """Acquire single-instance PID lock, reclaiming stale lockfiles from dead PIDs."""
    pid_path = Path(pid_path)
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    current_pid = os.getpid()
    existing_pid = read_pid_file(pid_path)
    if existing_pid is not None and existing_pid != current_pid and is_pid_running(existing_pid):
        raise RuntimeError(f"Watcher already running (PID {existing_pid})")
    pid_path.write_text(str(current_pid), encoding="utf-8")
    return current_pid


def release_pid_lock(pid_path: Path = PID_PATH) -> None:
    """Remove pid_path only if it is owned by the current process."""
    pid_path = Path(pid_path)
    if read_pid_file(pid_path) == os.getpid():
        try:
            pid_path.unlink()
        except OSError:
            pass


def _hash_first_line(first_line_bytes: bytes) -> str:
    stripped = first_line_bytes.rstrip(b"\r\n")
    if not stripped:
        return ""
    return hashlib.sha256(stripped).hexdigest()


def _advance_time_cursor(
    lines: list[str],
    cur_date: datetime.date,
    prev_secs: int | None,
) -> tuple[datetime.date, int | None]:
    for raw_line in lines:
        tm = _LOG_TIME_RE.match(raw_line.rstrip("\r\n"))
        if not tm:
            continue
        hh, mm, ss = int(tm.group(1)), int(tm.group(2)), int(tm.group(3))
        if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
            continue
        cur_secs = hh * 3600 + mm * 60 + ss
        if prev_secs is not None and cur_secs + 3600 < prev_secs:
            cur_date += datetime.timedelta(days=1)
        prev_secs = cur_secs
    return cur_date, prev_secs


def _scan_new_gz_logs(
    conn: sqlite3.Connection,
    logs_dir: Path,
    default_profile: str,
    local_tz: datetime.tzinfo | None,
    log_path: Path = LOG_PATH,
) -> int:
    added = 0
    gz_files = sorted(
        (p for p in logs_dir.iterdir() if p.is_file() and p.name.endswith(".log.gz")),
        key=lambda p: p.name,
    )
    for gz_path in gz_files:
        try:
            st = gz_path.stat()
        except OSError as exc:
            write_watcher_log(f"stat failed for {gz_path.name}: {exc}", log_path=log_path)
            continue

        if sb_ledger.is_file_ingested(conn, gz_path.name, st.st_size, st.st_mtime):
            continue

        dm = _GZ_DATE_RE.match(gz_path.name)
        if dm:
            try:
                base_date = datetime.date.fromisoformat(dm.group(1))
            except ValueError:
                base_date = datetime.datetime.fromtimestamp(st.st_mtime, tz=local_tz).date()
        else:
            base_date = datetime.datetime.fromtimestamp(st.st_mtime, tz=local_tz).date()

        try:
            with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except (OSError, EOFError, gzip.BadGzipFile, zlib.error) as exc:
            write_watcher_log(f"gzip read skipped for {gz_path.name}: {exc}", log_path=log_path)
            continue

        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=base_date,
            source_file=gz_path.name,
            default_profile=default_profile,
            local_tz=local_tz,
        )
        added += sb_ledger.insert_events(conn, events)
        sb_ledger.mark_file_ingested(conn, gz_path.name, st.st_size, st.st_mtime)
    return added


def _hydrate_state_from_db(conn: sqlite3.Connection, state: dict, default_profile: str) -> None:
    if "offset" in state:
        return
    saved_offset = sb_ledger.get_state(conn, "latest_log_offset")
    if saved_offset is None:
        return
    try:
        state["offset"] = int(saved_offset)
        state["size"] = int(sb_ledger.get_state(conn, "latest_log_size", "0") or 0)
    except ValueError:
        return
    state["first_line_hash"] = sb_ledger.get_state(conn, "latest_log_first_line_hash")
    saved_date = sb_ledger.get_state(conn, "latest_log_cur_date")
    if saved_date:
        try:
            state["cur_date"] = datetime.date.fromisoformat(saved_date)
        except ValueError:
            state["cur_date"] = None
    saved_secs = sb_ledger.get_state(conn, "latest_log_prev_secs")
    if saved_secs:
        try:
            state["prev_secs"] = int(saved_secs)
        except ValueError:
            state["prev_secs"] = None
    state["active_profile"] = sb_ledger.get_state(conn, "latest_log_active_profile", default_profile) or default_profile


def _persist_latest_state(conn: sqlite3.Connection, state: dict) -> None:
    sb_ledger.set_state(conn, "latest_log_offset", str(state.get("offset", 0)))
    sb_ledger.set_state(conn, "latest_log_size", str(state.get("size", 0)))
    sb_ledger.set_state(conn, "latest_log_first_line_hash", str(state.get("first_line_hash") or ""))
    cur_date = state.get("cur_date")
    sb_ledger.set_state(conn, "latest_log_cur_date", cur_date.isoformat() if isinstance(cur_date, datetime.date) else "")
    prev_secs = state.get("prev_secs")
    sb_ledger.set_state(conn, "latest_log_prev_secs", "" if prev_secs is None else str(prev_secs))
    sb_ledger.set_state(conn, "latest_log_active_profile", str(state.get("active_profile") or ""))


def poll_once(
    conn: sqlite3.Connection,
    instance_dir: Path,
    default_profile: str,
    state: dict,
    local_tz: datetime.tzinfo | None = None,
    now_utc: datetime.datetime | None = None,
    log_path: Path = LOG_PATH,
) -> dict:
    """Run one deterministic read-only poll cycle over latest.log and new .log.gz archives."""
    now = now_utc.astimezone(datetime.timezone.utc) if now_utc is not None else datetime.datetime.now(datetime.timezone.utc)
    tz = local_tz if local_tz is not None else (datetime.datetime.now().astimezone().tzinfo or datetime.timezone.utc)

    new_events = 0
    rotated = False
    logs_dir = Path(instance_dir) / "logs"

    if logs_dir.is_dir():
        new_events += _scan_new_gz_logs(conn, logs_dir, default_profile, tz, log_path=log_path)

        latest_path = logs_dir / "latest.log"
        if latest_path.is_file():
            _hydrate_state_from_db(conn, state, default_profile)
            try:
                with open(latest_path, "rb") as f:
                    st = os.fstat(f.fileno())
                    file_size = st.st_size
                    mtime = st.st_mtime
                    first_hash = _hash_first_line(f.readline())

                    prev_hash = state.get("first_line_hash")
                    prev_size = int(state.get("size", 0))
                    has_prev = prev_hash is not None

                    if has_prev and (
                        file_size < prev_size
                        or (file_size > 0 and first_hash != prev_hash)
                        or (file_size == 0 and prev_size > 0)
                    ):
                        rotated = True
                        state["offset"] = 0
                        state["cur_date"] = None
                        state["prev_secs"] = None
                        state["active_profile"] = default_profile

                    offset = int(state.get("offset", 0))
                    if file_size > offset:
                        f.seek(offset)
                        chunk = f.read()
                        last_nl = chunk.rfind(b"\n")
                        if last_nl == -1:
                            if rotated:
                                state["offset"] = 0
                                state["size"] = 0
                                state["first_line_hash"] = ""
                                _persist_latest_state(conn, state)
                        else:
                            chunk = chunk[: last_nl + 1]
                            new_offset = offset + len(chunk)
                            new_lines = chunk.decode("utf-8", errors="replace").splitlines()

                            if offset == 0:
                                base_date = mc_local.anchor_latest_log_date(new_lines, mtime, local_tz=tz)
                                events, ending_profile = mc_local.parse_chat_lines(
                                    new_lines,
                                    base_local_date=base_date,
                                    source_file="latest.log",
                                    default_profile=default_profile,
                                    local_tz=tz,
                                )
                                cur_date, prev_secs = _advance_time_cursor(new_lines, base_date, None)
                            else:
                                cur_date = state.get("cur_date")
                                if not isinstance(cur_date, datetime.date):
                                    cur_date = datetime.datetime.fromtimestamp(mtime, tz=tz).date()
                                prev_secs = state.get("prev_secs")
                                active_profile = str(state.get("active_profile") or default_profile)
                                if prev_secs is not None:
                                    hh, rem = divmod(int(prev_secs), 3600)
                                    mm, ss = divmod(rem, 60)
                                    parse_lines = [f"[{hh:02d}:{mm:02d}:{ss:02d}] [Watcher/INFO]: anchor", *new_lines]
                                else:
                                    parse_lines = new_lines
                                events, ending_profile = mc_local.parse_chat_lines(
                                    parse_lines,
                                    base_local_date=cur_date,
                                    source_file="latest.log",
                                    default_profile=active_profile,
                                    local_tz=tz,
                                )
                                cur_date, prev_secs = _advance_time_cursor(new_lines, cur_date, prev_secs)

                            new_events += sb_ledger.insert_events(conn, events)
                            state["offset"] = new_offset
                            state["size"] = file_size
                            state["first_line_hash"] = first_hash
                            state["cur_date"] = cur_date
                            state["prev_secs"] = prev_secs
                            state["active_profile"] = ending_profile
                            _persist_latest_state(conn, state)
                    elif rotated or not has_prev:
                        state["offset"] = 0
                        state["size"] = file_size
                        state["first_line_hash"] = first_hash
                        state["cur_date"] = state.get("cur_date")
                        state["prev_secs"] = state.get("prev_secs")
                        state["active_profile"] = state.get("active_profile", default_profile)
                        _persist_latest_state(conn, state)
            except OSError as exc:
                write_watcher_log(f"latest.log read error: {exc}", log_path=log_path)

    sb_ledger.set_state(conn, "last_heartbeat_utc", now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return {"new_events": new_events, "rotated": rotated}


def _load_profile_config() -> tuple[Path | None, str]:
    cfg_path = ROOT / "profile" / "config.json"
    default_profile = "Banana"
    if not cfg_path.is_file():
        return None, default_profile
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None, default_profile
    if not isinstance(cfg, dict):
        return None, default_profile
    profile_name = str(cfg.get("profile_name") or default_profile).strip() or default_profile
    return mc_local.get_mc_instance_dir(cfg), profile_name


def resolve_pythonw(python_exe: Path | None = None) -> Path:
    """Resolve pythonw.exe adjacent to sys.executable, falling back to python_exe."""
    exe = Path(python_exe) if python_exe is not None else Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if pyw.exists() else exe


def build_install_task_cmd(
    python_exe: Path | None = None,
    script_path: Path | None = None,
    task_name: str = TASK_NAME,
) -> list[str]:
    """Build schtasks /Create command for non-elevated ONLOGON watcher startup."""
    pyw = resolve_pythonw(python_exe)
    script = Path(script_path) if script_path is not None else Path(__file__).resolve()
    tr = f'"{pyw}" "{script}" run'
    return ["schtasks", "/Create", "/TN", task_name, "/SC", "ONLOGON", "/TR", tr, "/F"]


def build_uninstall_task_cmd(task_name: str = TASK_NAME) -> list[str]:
    """Build schtasks /Delete command for removing the watcher task."""
    return ["schtasks", "/Delete", "/TN", task_name, "/F"]


def build_launchd_plist(
    python_exe: Path | None = None,
    script_path: Path | None = None,
    label: str = LAUNCHD_LABEL,
    log_path: Path = LOG_PATH,
) -> bytes:
    """Generate a macOS launchd user agent plist for running the watcher at login."""
    exe = str(python_exe) if python_exe is not None else sys.executable
    script = str(script_path) if script_path is not None else str(Path(__file__).resolve())
    lp = Path(log_path)
    out_log = lp.with_name("watcher.launchd.out.log")
    err_log = lp.with_name("watcher.launchd.err.log")
    payload = {
        "Label": label,
        "ProgramArguments": [exe, script, "run"],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(out_log),
        "StandardErrorPath": str(err_log),
    }
    return plistlib.dumps(payload)


def _systemd_quote(value: str) -> str:
    """Quote an argument for systemd ExecStart= double-quoted syntax."""
    escaped = (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("%", "%%")
        .replace("$", "$$")
    )
    return f'"{escaped}"'


def build_systemd_unit(
    python_exe: Path | None = None,
    script_path: Path | None = None,
    description: str = "Skyblock Agent Log Watcher",
) -> str:
    """Generate a Linux systemd --user service unit for the watcher."""
    exe = str(python_exe) if python_exe is not None else sys.executable
    script = str(script_path) if script_path is not None else str(Path(__file__).resolve())
    working_dir = str(ROOT).replace("%", "%%")
    lines = [
        "[Unit]",
        f"Description={description}",
        "After=network.target",
        "",
        "[Service]",
        "Type=simple",
        f"WorkingDirectory={working_dir}",
        f"ExecStart={_systemd_quote(str(exe))} {_systemd_quote(str(script))} run",
        "Restart=on-failure",
        "RestartSec=5",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def _run_task_cmd(runner, cmd: list[str]) -> tuple[int, str]:
    if runner is None:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    else:
        try:
            proc = runner(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        except TypeError:
            proc = runner(cmd)
    rc = int(getattr(proc, "returncode", 0) or 0) if proc is not None else 0
    parts = []
    for attr in ("stdout", "stderr"):
        val = getattr(proc, attr, "") if proc is not None else ""
        if val:
            text = val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val)
            if text.strip():
                parts.append(text.strip())
    return rc, "\n".join(parts)


def install_task(
    platform: str | None = None,
    runner=None,
    home_dir: Path | None = None,
    python_exe: Path | None = None,
    script_path: Path | None = None,
    task_name: str = TASK_NAME,
    label: str = LAUNCHD_LABEL,
) -> tuple[int, str]:
    """Install OS-native user logon task (Windows Task Scheduler / macOS launchd / Linux systemd)."""
    plat = (platform or sys.platform).lower()
    home = Path(home_dir) if home_dir is not None else Path.home()

    if plat == "win32":
        cmd = build_install_task_cmd(python_exe=python_exe, script_path=script_path, task_name=task_name)
        rc, msg = _run_task_cmd(runner, cmd)
        if rc == 0:
            return 0, msg or f"Registered Windows Task Scheduler task '{task_name}'."
        return rc, msg or f"Failed to register Windows Task Scheduler task '{task_name}'."

    if plat == "darwin":
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        plist_dir = home / "Library" / "LaunchAgents"
        plist_dir.mkdir(parents=True, exist_ok=True)
        plist_path = plist_dir / f"{label}.plist"
        plist_bytes = build_launchd_plist(python_exe=python_exe, script_path=script_path, label=label)
        plist_path.write_bytes(plist_bytes)
        uid = getattr(os, "getuid", lambda: 0)()
        rc, msg = _run_task_cmd(runner, ["launchctl", "bootstrap", f"gui/{uid}", str(plist_path)])
        if rc != 0:
            rc2, msg2 = _run_task_cmd(runner, ["launchctl", "load", "-w", str(plist_path)])
            combined = "\n".join(p for p in (msg, msg2) if p)
            if rc2 == 0:
                return 0, msg2 or f"Installed launchd agent: {plist_path}"
            return rc2, combined or f"Failed to load launchd agent: {plist_path}"
        return 0, msg or f"Installed launchd agent: {plist_path}"

    if plat.startswith("linux"):
        unit_dir = home / ".config" / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        unit_path = unit_dir / SYSTEMD_UNIT_NAME
        unit_path.write_text(
            build_systemd_unit(python_exe=python_exe, script_path=script_path),
            encoding="utf-8",
        )
        rc1, msg1 = _run_task_cmd(runner, ["systemctl", "--user", "daemon-reload"])
        if rc1 != 0:
            return rc1, msg1 or "systemctl --user daemon-reload failed."
        rc2, msg2 = _run_task_cmd(runner, ["systemctl", "--user", "enable", "--now", SYSTEMD_UNIT_NAME])
        combined = "\n".join(p for p in (msg1, msg2) if p)
        if rc2 != 0:
            return rc2, combined or f"Failed to enable {SYSTEMD_UNIT_NAME}."
        return 0, combined or f"Installed systemd user service: {unit_path}"

    return 1, f"Unsupported platform: {plat}"


def uninstall_task(
    platform: str | None = None,
    runner=None,
    home_dir: Path | None = None,
    task_name: str = TASK_NAME,
    label: str = LAUNCHD_LABEL,
) -> tuple[int, str]:
    """Uninstall OS-native user logon task (Windows Task Scheduler / macOS launchd / Linux systemd)."""
    plat = (platform or sys.platform).lower()
    home = Path(home_dir) if home_dir is not None else Path.home()

    if plat == "win32":
        cmd = build_uninstall_task_cmd(task_name=task_name)
        rc, msg = _run_task_cmd(runner, cmd)
        if rc == 0:
            return 0, msg or f"Removed Windows Task Scheduler task '{task_name}'."
        return rc, msg or f"Failed to remove Windows Task Scheduler task '{task_name}'."

    if plat == "darwin":
        plist_path = home / "Library" / "LaunchAgents" / f"{label}.plist"
        uid = getattr(os, "getuid", lambda: 0)()
        rc, msg = _run_task_cmd(runner, ["launchctl", "bootout", f"gui/{uid}", str(plist_path)])
        if rc != 0:
            rc2, msg2 = _run_task_cmd(runner, ["launchctl", "unload", str(plist_path)])
            msg = "\n".join(p for p in (msg, msg2) if p)
            rc = rc2
        if plist_path.exists():
            try:
                plist_path.unlink()
            except OSError:
                pass
        return rc, msg or f"Removed launchd agent: {plist_path}"

    if plat.startswith("linux"):
        unit_path = home / ".config" / "systemd" / "user" / SYSTEMD_UNIT_NAME
        rc1, msg1 = _run_task_cmd(runner, ["systemctl", "--user", "disable", "--now", SYSTEMD_UNIT_NAME])
        if unit_path.exists():
            try:
                unit_path.unlink()
            except OSError:
                pass
        rc2, msg2 = _run_task_cmd(runner, ["systemctl", "--user", "daemon-reload"])
        combined = "\n".join(p for p in (msg1, msg2) if p)
        final_rc = rc1 if rc1 != 0 else rc2
        return final_rc, combined or f"Removed systemd user service: {unit_path}"

    return 1, f"Unsupported platform: {plat}"


def format_status(
    conn: sqlite3.Connection,
    profile_name: str,
    pid_path: Path = PID_PATH,
    now_utc: datetime.datetime | None = None,
) -> str:
    """Format watcher liveness, heartbeat, total events, and today's UTC daily summary."""
    pid = read_pid_file(pid_path)
    if pid is not None and is_pid_running(pid):
        proc_line = f"Watcher: Running (PID {pid})"
    elif pid is not None:
        proc_line = f"Watcher: Stopped (stale PID {pid})"
    else:
        proc_line = "Watcher: Stopped"

    heartbeat = sb_ledger.get_state(conn, "last_heartbeat_utc") or "never"
    total_events = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
    summary = sb_ledger.get_daily_summary(conn, profile_name, now_utc=now_utc)

    free_rift = int(summary.get("rift_free_charges", 0) or 0)
    free_rift_part = f" ({free_rift} free)" if free_rift > 0 else ""
    et_day = summary.get("et_day")
    et_reset = summary.get("et_reset_in_str")
    et_part = f" | ET {et_day}, reset in {et_reset}" if (et_day and et_reset) else ""
    lines = [
        proc_line,
        f"Last heartbeat (UTC): {heartbeat}",
        f"Total ledger events: {total_events}",
        (
            f"Today (UTC {summary['utc_day']}, reset in {summary['reset_in_str']}{et_part}): "
            f"HOTM Comms {summary['hotm_commissions']}/4 (ET) | "
            f"HOTF Starlyn {summary['hotf_starlyn_daily']}/3 | "
            f"Experiments (24h) {summary['experiments_superpairs']}/1 | "
            f"Rift Infusions {summary['rift_infusions']} used{free_rift_part}"
        ),
    ]
    return "\n".join(lines)


def stop_watcher(pid_path: Path = PID_PATH, grace_seconds: float = 3.0) -> tuple[bool, str]:
    """Stop a running watcher process cleanly via stop sentinel, then SIGTERM fallback."""
    pid_path = Path(pid_path)
    stop_path = pid_path.with_name("watcher.stop")
    pid = read_pid_file(pid_path)
    if pid is None or not is_pid_running(pid):
        for p in (pid_path, stop_path):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
        return False, "Watcher is not running."

    stop_path.parent.mkdir(parents=True, exist_ok=True)
    stop_path.write_text(str(pid), encoding="utf-8")

    deadline = time.monotonic() + max(0.0, grace_seconds)
    while time.monotonic() < deadline:
        if not is_pid_running(pid):
            break
        time.sleep(0.1)

    if is_pid_running(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            return False, f"Failed to terminate PID {pid}: {exc}"
        kill_deadline = time.monotonic() + 1.0
        while time.monotonic() < kill_deadline and is_pid_running(pid):
            time.sleep(0.05)

    for p in (pid_path, stop_path):
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    return True, f"Stopped watcher (PID {pid})."


def run_watcher(
    interval: float = 2.0,
    pid_path: Path = PID_PATH,
    log_path: Path = LOG_PATH,
    db_path: Path = sb_ledger.DEFAULT_DB_PATH,
) -> int:
    """Acquire PID lock, run startup backfill, and poll latest.log until stopped."""
    interval = max(0.25, float(interval))
    stop_path = Path(pid_path).with_name("watcher.stop")

    try:
        pid = acquire_pid_lock(pid_path)
    except RuntimeError as exc:
        _safe_print(str(exc))
        write_watcher_log(str(exc), log_path=log_path)
        return 1

    if stop_path.exists():
        try:
            stop_path.unlink()
        except OSError:
            pass

    stop_requested = False

    def _handle_sig(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_sig)
            except (OSError, ValueError):
                pass

    conn = sb_ledger.init_db(db_path)
    try:
        instance_dir, profile_name = _load_profile_config()
        write_watcher_log(f"Watcher started (PID {pid}, profile={profile_name}, interval={interval}s)", log_path=log_path)
        if instance_dir is not None and instance_dir.is_dir():
            bf = mc_local.backfill_logs(conn, instance_dir, default_profile=profile_name)
            for err in bf.get("errors", []):
                write_watcher_log(f"startup backfill: {err}", log_path=log_path)
        else:
            write_watcher_log("mc_instance_dir missing or unavailable; waiting in poll loop", log_path=log_path)

        state: dict = {}
        while not stop_requested and not stop_path.exists():
            try:
                if instance_dir is None or not instance_dir.is_dir():
                    instance_dir, profile_name = _load_profile_config()
                if instance_dir is not None:
                    poll_once(conn, instance_dir, profile_name, state, log_path=log_path)
                else:
                    sb_ledger.set_state(
                        conn,
                        "last_heartbeat_utc",
                        datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    )
            except Exception as exc:
                write_watcher_log(f"poll error: {exc}", log_path=log_path)

            slept = 0.0
            while slept < interval and not stop_requested and not stop_path.exists():
                step = min(0.25, interval - slept)
                time.sleep(step)
                slept += step
    except KeyboardInterrupt:
        pass
    finally:
        if stop_path.exists():
            try:
                stop_path.unlink()
            except OSError:
                pass
        release_pid_lock(pid_path)
        conn.close()
        write_watcher_log(f"Watcher stopped (PID {pid})", log_path=log_path)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Skyblock Agent background log watcher")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run the log watcher loop")
    p_run.add_argument("--interval", type=float, default=2.0, help="Poll interval in seconds (default: 2.0)")

    sub.add_parser("status", help="Print watcher status, heartbeat, and today's UTC daily summary")
    sub.add_parser("stop", help="Stop the running watcher process")
    sub.add_parser("install-task", help="Register user logon task (Windows Task Scheduler / macOS launchd / Linux systemd)")
    sub.add_parser("uninstall-task", help="Remove user logon task (Windows Task Scheduler / macOS launchd / Linux systemd)")

    args = parser.parse_args(argv)

    if args.command == "run":
        return run_watcher(interval=args.interval)

    if args.command == "status":
        _, profile_name = _load_profile_config()
        conn = sb_ledger.init_db()
        try:
            _safe_print(format_status(conn, profile_name))
        finally:
            conn.close()
        return 0

    if args.command == "stop":
        _, msg = stop_watcher()
        _safe_print(msg)
        return 0

    if args.command == "install-task":
        rc, msg = install_task()
        if msg:
            _safe_print(msg)
        return rc

    if args.command == "uninstall-task":
        rc, msg = uninstall_task()
        if msg:
            _safe_print(msg)
        return rc

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
