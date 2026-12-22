"""Turn on and use fingerprint unlock on a running Android emulator (API 30+), as a person would.

Usage: python3 android/tests/fingerprint_check.py      (the app must already be installed)
Everything goes through the screen: a real Keystore key, the real system prompt, a virtual finger.
"""
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

APP = "io.github.mubashirr101.securecipher"
PIN = "1111"


def adb(*a, check=False):
    return subprocess.run(["adb", *a], capture_output=True, text=True, check=check).stdout


def sh(*a):
    return adb("shell", *a)


def nodes():
    for _ in range(8):
        sh("rm", "-f", "/sdcard/u.xml")
        sh("uiautomator", "dump", "/sdcard/u.xml")
        try:
            found = list(ET.fromstring(adb("exec-out", "cat", "/sdcard/u.xml")).iter("node"))
        except ET.ParseError:
            time.sleep(1)
            continue
        busy = [n for n in found if label(n) == "Wait"]   # "... isn't responding": slow emulator
        if not busy:
            return found
        press(busy[0])
        time.sleep(3)
    return []


def press(n):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
    sh("input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))


def label(n):
    return (n.get("text") or n.get("content-desc") or "").strip()


def find(pattern=None, rid=None):
    for n in nodes():
        if n.get("bounds") == "[0,0][0,0]":
            continue
        if rid and n.get("resource-id", "").split("/")[-1] == rid:
            return n
        if pattern and re.search(pattern, label(n), re.I):
            return n
    return None


def show(title):
    print(f"--- on screen ({title}):", [label(n) for n in nodes() if label(n)][:60], flush=True)


def wait(pattern=None, rid=None, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        n = find(pattern, rid)
        if n is not None:
            return n
        time.sleep(1)
    show("timeout")
    for line in adb("logcat", "-d", "-t", "4000").splitlines():
        if re.search(r"CONSOLE|iometric|ingerprint|AuthSession|FATAL|securecipher", line):
            print(line)
    sys.exit(f"FAILED: never saw {pattern or rid}")


def tap(pattern=None, rid=None, timeout=40):
    press(wait(pattern, rid, timeout))
    time.sleep(1)


def fill(rid, text, key="111"):   # 111 hides the keyboard, 66 is Enter
    tap(rid=rid)
    sh("input", "text", text)
    sh("input", "keyevent", key)
    time.sleep(1)


def finger(n=1):
    adb("emu", "finger", "touch", str(n))
    time.sleep(0.6)
    adb("emu", "finger", "remove")
    time.sleep(1)


def enroll_finger():
    sh("settings", "put", "global", "hide_error_dialogs", "1")
    print(sh("locksettings", "set-pin", PIN).strip())
    time.sleep(20)   # let the emulator settle
    sh("am", "start", "-W", "-a", "android.settings.FINGERPRINT_ENROLL")
    time.sleep(5)
    for _ in range(45):
        if re.search(r'"count":[1-9]', sh("dumpsys", "fingerprint")):
            print("ok  finger enrolled", flush=True)
            sh("input", "keyevent", "3")
            return
        seen = nodes()
        words = [label(n) for n in seen if label(n)]
        print("enrolling:", words[:12], flush=True)
        button = next((n for n in seen if re.search(r"^(I agree|Agree|More|Next|Continue|OK|Start)$", label(n), re.I)), None)
        if button is not None:
            press(button)
            time.sleep(2)
        elif any(re.search(r"(enter|confirm|use) your (device )?PIN|re-enter", w, re.I) for w in words):
            sh("input", "text", PIN)
            sh("input", "keyevent", "66")
            time.sleep(3)
        else:
            finger()
    sys.exit("FAILED: couldn't enroll a finger on the emulator")


def start():
    sh("am", "start", "-W", "-n", f"{APP}/.MainActivity")
    tap(r"^Vault$")


def main():
    enroll_finger()
    adb("logcat", "-c")
    start()
    tap(r"^Create a vault$|^Create vault$|^Create$")
    fill("cUser", "alex")
    fill("cPw", "correcthorsebattery")
    fill("cPw2", "correcthorsebattery", key="66")
    wait(r"alex's vault", timeout=90)
    tap(r"^More")
    tap(r"Turn on fingerprint unlock")
    wait(r"Confirm with your fingerprint")
    finger()
    wait(r"Fingerprint unlock is on")
    print("ok  turned on")
    tap(r"^(OK|Close)$")
    tap(rid="lockBtn")
    tap(rid="bioBtn")
    wait(r"Use your fingerprint or face")
    finger()
    wait(r"alex's vault")
    print("ok  unlocked with a finger")
    sh("am", "force-stop", APP)
    start()
    tap(rid="bioBtn")
    wait(r"Use your fingerprint or face")
    finger()
    wait(r"alex's vault")
    print("ok  unlocked with a finger after restarting the app")


main()
