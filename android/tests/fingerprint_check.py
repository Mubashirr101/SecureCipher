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
            return list(ET.fromstring(adb("exec-out", "cat", "/sdcard/u.xml")).iter("node"))
        except ET.ParseError:
            time.sleep(1)
    return []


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
    print(adb("logcat", "-d", "-t", "4000").split("beginning of main")[-1][-1:], end="")
    for line in adb("logcat", "-d", "-t", "4000").splitlines():
        if re.search(r"CONSOLE|iometric|ingerprint|keystore2|AndroidRuntime", line):
            print(line)
    sys.exit(f"FAILED: never saw {pattern or rid}")


def tap(pattern=None, rid=None, timeout=40):
    n = wait(pattern, rid, timeout)
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
    sh("input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(1)


def fill(rid, text):
    tap(rid=rid)
    sh("input", "text", text)
    sh("input", "keyevent", "111")   # hide the keyboard
    time.sleep(1)


def finger(n=1):
    adb("emu", "finger", "touch", str(n))
    time.sleep(0.6)
    adb("emu", "finger", "remove")
    time.sleep(1)


def enroll_finger():
    print(sh("locksettings", "set-pin", PIN))
    sh("am", "start", "-a", "android.settings.FINGERPRINT_ENROLL")
    time.sleep(4)
    for step in range(40):
        if "enrollments" in sh("dumpsys", "fingerprint") and re.search(r'"count":[1-9]', sh("dumpsys", "fingerprint")):
            print("fingerprint enrolled")
            sh("input", "keyevent", "3")
            return
        if find(r"PIN") is not None and find(r"^(I agree|More|Next)$") is None and find(r"re-?enter|enter your|confirm your") is not None:
            sh("input", "text", PIN)
            sh("input", "keyevent", "66")
            time.sleep(3)
            continue
        b = find(r"^(I agree|Agree|More|Next|Continue|OK|Start)$")
        if b is not None:
            x1, y1, x2, y2 = map(int, re.findall(r"\d+", b.get("bounds")))
            sh("input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
            time.sleep(2)
            continue
        finger()
    show("enrolling")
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
    fill("cPw2", "correcthorsebattery")
    tap(rid="createBtn")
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
