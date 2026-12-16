"""Thor-U bench auto-recovery service (v5).

Rules:
- SSH up            -> idle, never touch the board.
- SSH down, console answers (login prompt or shell) -> login, restore.sh.
- SSH down, console silent                        -> power sequence, then above.
- fsck prompts get answered for as long as they appear; no budget.
- A watchdog thread exits the process if no phase completes within 4 minutes.
"""
import os
import re
import socket
import threading
import time
import traceback
from pathlib import Path

import serial

LOG = Path(__file__).with_name("auto_recover.log")
PIDFILE = Path(__file__).with_name("auto_recover.pid")

HEARTBEAT = {"at": time.time()}
WATCHDOG_LIMIT = 240.0


def beat() -> None:
    HEARTBEAT["at"] = time.time()


def watchdog() -> None:
    while True:
        time.sleep(20)
        if time.time() - HEARTBEAT["at"] > WATCHDOG_LIMIT:
            try:
                with open(LOG, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} watchdog exit: stuck\n")
            except OSError:
                pass
            os._exit(9)

def log(msg: str) -> None:
    beat()
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass

def find_ports():
    """Identify the CH342 pair by description; COM numbers change across re-enumeration."""
    import serial.tools.list_ports as list_ports
    mcu = soc = None
    for p in list_ports.comports():
        desc = (p.description or "").upper()
        if "SERIAL-B" in desc:
            mcu = p.device
        elif "SERIAL-A" in desc:
            soc = p.device
    return mcu, soc


def open_port(name: str):
    ser = serial.Serial()
    ser.port = name
    ser.baudrate = 115200
    ser.timeout = 0.1
    ser.write_timeout = 0.6
    ser.xonxoff = False
    ser.rtscts = False
    ser.dsrdtr = False
    ser.dtr = False
    ser.rts = False
    ser.open()
    ser.dtr = False
    ser.rts = False
    return ser

def ssh_up(host: str = "192.168.50.88") -> bool:
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect((host, 22))
        return True
    except OSError:
        return False
    finally:
        s.close()

def read_for(ser, seconds: float) -> bytes:
    end = time.time() + seconds
    buf = bytearray()
    while time.time() < end:
        chunk = ser.read(8192)
        beat()
        if chunk:
            buf.extend(chunk)
        else:
            time.sleep(0.03)
    return bytes(buf)

def answer_fsck(ser, data: bytes) -> None:
    if b"Fix?" in data[-400:]:
        ser.write(b"y\r")
        ser.flush()
        log("answered fsck prompt")

def console_answers(ser) -> bool:
    """A live console reacts to CR: getty reprints login:, shell echoes prompt."""
    ser.write(b"\r")
    ser.flush()
    resp = read_for(ser, 3)
    text = resp.decode("utf-8", "replace")
    return any(k in text for k in ("login:", "nvidia@tegra-ubuntu", "$", "#"))

RESTORE_CANDIDATES = (
    "/zeekr_data/thor-llm/persist/restore.sh",
    "/zeekr_data/llm/persist/restore.sh",
)


def login_and_restore(ser) -> bool:
    """Get a shell (login or reuse one) and run restore.sh."""
    ser.write(b"\r")
    ser.flush()
    text = read_for(ser, 2).decode("utf-8", "replace")
    if "login:" in text and "nvidia@" not in text:
        ser.write(b"nvidia\r")
        ser.flush()
        got = read_for(ser, 2)
        text += got.decode("utf-8", "replace")
        if b"assword" in got:
            for pw in (b"nvidia\r", b"Ws1234\r"):
                ser.write(pw)
                ser.flush()
                got = read_for(ser, 3)
                text += got.decode("utf-8", "replace")
                if "nvidia@tegra-ubuntu" in text:
                    break
                if "login:" in text:
                    ser.write(b"nvidia\r")
                    ser.flush()
                    got = read_for(ser, 1)
                    text += got.decode("utf-8", "replace")
    if "nvidia@tegra-ubuntu" not in text:
        log(f"login failed, console={text[-120:]}")
        return False
    log("shell ready, running restore.sh")
    script = RESTORE_CANDIDATES[0]
    ser.write(b"test -f " + RESTORE_CANDIDATES[0].encode() + b" || echo MISSING_THOR\n")
    ser.flush()
    probe = read_for(ser, 1.5)
    if b"MISSING_THOR" in probe:
        script = RESTORE_CANDIDATES[1]
    ser.write(f"sudo bash {script}\n".encode())
    ser.flush()
    out = bytearray()
    end = time.time() + 120
    while time.time() < end:
        chunk = ser.read(8192)
        if chunk:
            out.extend(chunk)
            if b"assword" in out[-180:]:
                ser.write(b"nvidia\r")
                ser.flush()
                out.extend(read_for(ser, 1))
            if b"RESTORE_DONE" in out:
                log("RESTORE_DONE")
                return True
        else:
            time.sleep(0.05)
    log(f"no RESTORE_DONE, console={out.decode('utf-8','replace')[-200:]}")
    return False

def mcu_ready(com3) -> bool:
    com3.reset_input_buffer()
    com3.write(b"showvoltages\n")
    com3.flush()
    return b"PG_SOC_VRS11" in read_for(com3, 2.2)


def wait_mcu(com3, timeout: float = 150.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if mcu_ready(com3):
            return True
        log("mcu not ready yet")
        time.sleep(5)
    return False


def vrs11(com3):
    com3.reset_input_buffer()
    com3.write(b"showvoltages\n")
    com3.flush()
    data = read_for(com3, 2.2)
    m = re.search(rb"PG_SOC_VRS11[^0-9]{0,40}([0-9]+\.[0-9]+)", data)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def boot_started(com4) -> bool:
    """Early boot ROM output already on COM4?"""
    return len(read_for(com4, 2)) > 0


def power_sequence(com3, com4) -> bool:
    """Wait for the MCU, raise the rail, then start the boot with a reset."""
    if not wait_mcu(com3):
        log("mcu never ready")
        return False
    latched = False
    for label, cmd, polls in (
        ("tegrapoweron", "tegrapoweron", 5),
        ("poweron", "poweron", 4),
    ):
        com3.write((cmd + "\n").encode())
        com3.flush()
        log(f"sent {label}")
        for _ in range(polls):
            time.sleep(3)
            v = vrs11(com3)
            if v is not None:
                log(f"rails after {label}: {v:.3f}V")
                if v > 2.0:
                    latched = True
                    break
        if latched:
            break
        log(f"rails after {label}: still down")
    if latched and boot_started(com4):
        log("boot already started")
        return True
    # The reset is the boot trigger; it also re-latches a dropped rail.
    for attempt in (1, 2, 3):
        com3.write(b"tegrareset\n")
        com3.flush()
        log(f"sent tegrareset (attempt {attempt})")
        for _ in range(5):
            time.sleep(3)
            v = vrs11(com3)
            if v is not None:
                log(f"rails after reset: {v:.3f}V")
                if v > 2.0:
                    log("rails latched")
                    return True
    log("power sequence exhausted")
    return False

def wait_boot(ser, seconds: float) -> bytes:
    """Collect console during boot; answer every fsck prompt seen."""
    end = time.time() + seconds
    buf = bytearray()
    while time.time() < end:
        chunk = ser.read(8192)
        if chunk:
            buf.extend(chunk)
            if len(buf) > 200000:
                del buf[:-80000]
            answer_fsck(ser, chunk)
            tail = buf.decode("utf-8", "replace")[-400:].lower()
            if "tegra-ubuntu login:" in tail or "nvidia@tegra-ubuntu" in tail:
                log("console up")
                return buf
        else:
            time.sleep(0.05)
    return buf

def pid_alive(pid: int) -> bool:
    import ctypes
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    return False


def main() -> None:
    try:
        old = int(PIDFILE.read_text().strip())
        if old != os.getpid() and pid_alive(old):
            log(f"another instance pid={old} is running, exit")
            return
    except (OSError, ValueError):
        pass
    try:
        PIDFILE.write_text(str(os.getpid()))
    except OSError:
        pass
    threading.Thread(target=watchdog, daemon=True).start()
    log("=== auto_recover v5 started ===")
    last_power = 0.0
    last_port_log = 0.0
    ssh_down_since = 0.0
    cycle_seen = False
    while True:
        beat()
        try:
            if not ssh_up():
                if not ssh_down_since:
                    ssh_down_since = time.time()
                mcu_name, soc_name = find_ports()
                if not mcu_name or not soc_name:
                    cycle_seen = True
                    if time.time() - last_port_log > 30:
                        last_port_log = time.time()
                        log(f"serial pair absent (mcu={mcu_name} soc={soc_name})")
                    com3 = com4 = None
                else:
                    try:
                        com4 = open_port(soc_name)
                        com3 = open_port(mcu_name)
                        if time.time() - last_port_log > 60:
                            last_port_log = time.time()
                            log(f"serial pair mcu={mcu_name} soc={soc_name}")
                    except Exception as exc:
                        log(f"serial open failed: {exc}")
                        com4 = com3 = None
                if com4 is not None:
                    try:
                        cycled = cycle_seen or (time.time() - ssh_down_since) > 45
                        if console_answers(com4):
                            log("board alive, restore only")
                            login_and_restore(com4)
                        elif time.time() - last_power > 300:
                            if not cycled:
                                log("console silent, waiting out shutdown grace")
                            else:
                                log("console silent, powering on")
                                if power_sequence(com3, com4):
                                    last_power = time.time()
                                    wait_boot(com4, 240)
                                    if not login_and_restore(com4):
                                        wait_boot(com4, 120)
                                        login_and_restore(com4)
                                else:
                                    log("power sequence failed, will retry")
                        else:
                            log("console silent, throttle active")
                    finally:
                        com4.close()
                        com3.close()
        except Exception:
            log("exception: " + traceback.format_exc().replace("\n", " | ")[-800:])
        if ssh_up():
            ssh_down_since = 0.0
            cycle_seen = False
        time.sleep(3)

if __name__ == "__main__":
    main()
