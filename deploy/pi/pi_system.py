#!/usr/bin/env python3
"""Auditable Pi-only backup/install/configuration rollback. Execute on the Pi.

No SSH, Wi-Fi edits, boot/display changes, credential provisioning or broad OS
upgrade is performed here. Subprocess output stays in a root-private audit log.
"""
from __future__ import annotations

import argparse
import configparser
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.parse
from uuid import uuid4

ROOT = Path("/opt/qingjuan-pi")
BACKUPS = Path("/var/backups/qingjuan-pi")
AUDITS = Path("/var/lib/qingjuan-pi")
PACKAGES = ["fcitx5", "fcitx5-pinyin", "fcitx5-frontend-gtk3", "wvkbd", "onboard", "at-spi2-core", "fonts-noto-cjk"]
MARK_BEGIN = "# BEGIN QINGJUAN PI KIOSK"
MARK_END = "# END QINGJUAN PI KIOSK"


class PiError(RuntimeError):
    pass


def require(ok, label):
    if not ok:
        raise PiError(label)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def save(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + ".next-" + uuid4().hex[:8])
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.chmod(0o600)
    os.replace(temporary, path)


def actor(name):
    require(re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", name) is not None, "Invalid desktop account")
    entry = pwd.getpwnam(name)
    require(entry.pw_uid >= 1000 and Path(entry.pw_dir).is_dir(), "Expected an existing desktop account")
    return entry


def command(argv, log, *, check=True, input=None):
    with Path(log).open("ab") as output:
        result = subprocess.run([str(x) for x in argv], input=input, stdout=output, stderr=output, timeout=1200)
    require(not check or result.returncode == 0, "System operation failed; inspect the root-private audit log")
    return result.returncode


def user_command(user, argv, log, *, check=True, input=None):
    environment = ["XDG_RUNTIME_DIR=/run/user/" + str(user.pw_uid),
                   "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/" + str(user.pw_uid) + "/bus"]
    return command(["runuser", "-u", user.pw_name, "--", "env", *environment, *argv], log, check=check, input=input)


def user_capture(user, argv, log):
    environment = ["XDG_RUNTIME_DIR=/run/user/" + str(user.pw_uid),
                   "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/" + str(user.pw_uid) + "/bus"]
    result = subprocess.run(["runuser", "-u", user.pw_name, "--", "env", *environment, *argv],
                            capture_output=True, timeout=30)
    with Path(log).open("ab") as output:
        output.write(result.stderr)
    require(result.returncode == 0, "Cannot read the selected user preferences for safe rollback")
    return result.stdout


def owned_write(path, value, user, mode=0o600):
    path = Path(path)
    missing = []
    parent = path.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    for directory in missing:
        os.chown(directory, user.pw_uid, user.pw_gid)
    require(not path.is_symlink(), "Refusing to overwrite a symbolic-link configuration")
    path.write_text(value)
    os.chown(path, user.pw_uid, user.pw_gid)
    path.chmod(mode)


def public_directory(path):
    """Explicit chmod is required: this administrator process uses umask 077."""
    path = Path(path)
    require(not path.is_symlink(), "Public runtime directory must not be a symbolic link")
    path.mkdir(parents=True, exist_ok=True, mode=0o755)
    path.chmod(0o755)


def legacy_managed(user):
    home = Path(user.pw_dir)
    return [ROOT, home/".config/qingjuan-pi", home/".config/systemd/user/qingjuan-kiosk.service",
            home/".config/systemd/user/qingjuan-input.service", home/".config/labwc/autostart",
            home/".config/autostart/fcitx5.desktop", home/".config/autostart/squeekboard.desktop",
            home/".config/fcitx5/profile"]


def previous_managed(user):
    home = Path(user.pw_dir)
    return legacy_managed(user) + [home/".config/fcitx5/conf/classicui.conf",
        home/".config/fcitx5/conf/pinyin.conf", home/".local/share/fcitx5/themes/qingjuan-touch"]


def phone_managed(user):
    home = Path(user.pw_dir)
    return previous_managed(user) + [home/".config/fcitx5/config",
        home/".local/share/onboard/layouts/QingjuanPhone.onboard"]


def managed(user):
    home = Path(user.pw_dir)
    return phone_managed(user) + [home/".local/share/onboard/layouts/QingjuanCandidates.svg"]


def compatible_managed_paths(receipt, user):
    recorded = receipt["managedPaths"]
    return recorded in ([str(p) for p in legacy_managed(user)],
                        [str(p) for p in previous_managed(user)], [str(p) for p in phone_managed(user)],
                        [str(p) for p in managed(user)])


def package_baseline(source, directory):
    """Retain an operator-supplied pre-install dpkg TSV with its provenance."""
    source = Path(source).resolve(strict=True)
    require(source.is_file() and not source.is_symlink(), "Original package list must be a regular TSV file")
    content = source.read_bytes()
    text = content.decode("utf-8")
    rows = [line for line in text.splitlines() if line.strip()]
    require(rows and all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9_-]+)?\t[^\s]+", line) for line in rows),
            "Original package list must be dpkg-query package-tab-version rows")
    target = Path(directory)/("packages-original-" + uuid4().hex[:8] + ".tsv")
    target.write_bytes(content); target.chmod(0o600)
    return {"path": str(target), "sha256": sha(target), "sourcePath": str(source),
            "sourceKind": "operator-provided-pre-install-dpkg-query"}


def scoped_dconf_plan(text):
    """Only Onboard and the single toolkit accessibility key are in scope."""
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",), strict=True)
    parser.optionxform = str
    parser.read_string(text)
    require(not parser.defaults(), "Unexpected defaults in original dconf snapshot")
    sections = []
    for section in parser.sections():
        if section == "org/onboard" or section.startswith("org/onboard/"):
            relative = section.removeprefix("org/onboard").lstrip("/") or "/"
            sections.append("[" + relative + "]\n" + "\n".join(key + "=" + value for key, value in parser[section].items()) + "\n")
    toolkit = (parser.get("org/gnome/desktop/interface", "toolkit-accessibility", fallback=None)
               if parser.has_section("org/gnome/desktop/interface") else None)
    require(toolkit in {None, "true", "false"}, "Unexpected original toolkit accessibility value")
    return {"onboardIni": "\n".join(sections), "toolkitAccessibility": toolkit,
            "toolkitDefault": toolkit is None}


def restore_scoped_dconf(user, plan, directory, log):
    key = "/org/gnome/desktop/interface/toolkit-accessibility"
    current = {"onboardIni": user_capture(user, ["dconf", "dump", "/org/onboard/"], log).decode(),
               "toolkitAccessibility": user_capture(user, ["dconf", "read", key], log).decode().strip() or None}
    save(Path(directory)/"dconf-before-rollback-selected.json", current)

    def apply(value):
        user_command(user, ["dconf", "reset", "-f", "/org/onboard/"], log)
        if value["onboardIni"].strip():
            user_command(user, ["dconf", "load", "/org/onboard/"], log, input=value["onboardIni"].encode())
        if value["toolkitAccessibility"] is None:
            user_command(user, ["dconf", "reset", key], log)
        else:
            user_command(user, ["dconf", "write", key, value["toolkitAccessibility"]], log)

    try:
        apply(plan)
    except Exception:
        apply(current)
        raise
    save(Path(directory)/"dconf-rollback-receipt.json", {"restoredPaths": ["/org/onboard/", key],
        "toolkitOriginalDefault": plan["toolkitAccessibility"] is None, "unrelatedDconfUntouched": True})


def inventory(user):
    home = Path(user.pw_dir)
    paths = managed(user) + [home/".config/labwc", home/".config/kanshi", home/".config/onboard",
        home/".config/fcitx5", home/".config/dconf", home/".local/share/squeekboard",
        home/".local/share/qingjuan-pi", home/".config/chromium", Path("/etc/lightdm"),
        Path("/etc/NetworkManager/system-connections"), Path("/boot/firmware/config.txt"),
        Path("/boot/firmware/cmdline.txt"), Path("/etc/default/keyboard")]
    selected = []
    for path in sorted(set(paths), key=lambda p: (len(p.parts), str(p))):
        if not any(path.is_relative_to(parent) for parent in selected):
            selected.append(path)
    return selected


def backup(args):
    user = actor(args.user)
    # Live Chromium SQLite files are not a consistent browser-profile backup.
    running = subprocess.run(["pgrep", "-u", str(user.pw_uid), "-x", "chromium"], capture_output=True)
    require(running.returncode == 1, "Close Chromium gracefully before backing up its profile")
    BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
    BACKUPS.chmod(0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    directory = BACKUPS/stamp
    directory.mkdir(mode=0o700)
    archive = directory/"pi-config.tar.gz"
    present = []
    with tarfile.open(archive, "w:gz", dereference=False) as packed:
        for path in inventory(user):
            if path.exists() or path.is_symlink():
                packed.add(path, arcname="root/" + path.as_posix().lstrip("/"))
                present.append(str(path))
    archive.chmod(0o600)
    packages = subprocess.check_output(["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\n"])
    (directory/"packages-before.tsv").write_bytes(packages)
    (directory/"packages-before.tsv").chmod(0o600)
    dconf = subprocess.run(["runuser", "-u", user.pw_name, "--", "dconf", "dump", "/"], capture_output=True)
    (directory/"dconf-before.ini").write_bytes(dconf.stdout if dconf.returncode == 0 else b"")
    (directory/"dconf-before.ini").chmod(0o600)
    receipt = {"formatVersion": 2, "kind": "pi-configuration-backup", "user": user.pw_name,
               "backup": str(archive), "sha256": sha(archive), "paths": present,
               "managedPaths": [str(p) for p in managed(user)], "createdAtUtc": stamp,
               "dconfCaptured": dconf.returncode == 0, "dconfSha256": sha(directory/"dconf-before.ini"), "directory": str(directory),
               "notAnSdCardImage": True}
    if args.original_package_list:
        receipt["originalPackageList"] = package_baseline(args.original_package_list, directory)
    save(directory/"receipt.json", receipt)
    return dict(receipt, receipt=str(directory/"receipt.json"))


def checked_receipt(path, user):
    value = json.loads(Path(path).read_text())
    require(value.get("kind") == "pi-configuration-backup" and value.get("user") == user.pw_name,
            "Backup receipt belongs to a different device account or format")
    archive = Path(value["backup"])
    require(archive.is_file() and not archive.is_symlink() and sha(archive) == value["sha256"],
            "Pi backup verification failed")
    require(compatible_managed_paths(value, user), "Backup managed-path boundary differs")
    return value


def unit(command_name):
    return """[Unit]
Description=Qingjuan student terminal %s
After=graphical-session.target
PartOf=graphical-session.target
StartLimitIntervalSec=0
[Service]
Type=simple
ExecStart=/usr/bin/python3 /opt/qingjuan-pi/kiosk_runtime.py %s --config %%h/.config/qingjuan-pi/kiosk.json
Restart=always
RestartSec=5
TimeoutStopSec=10
KillMode=control-group
UMask=0077
[Install]
WantedBy=graphical-session.target
""" % (command_name, command_name)


def install(args):
    user = actor(args.user)
    receipt = checked_receipt(args.backup_receipt, user)
    parsed = urllib.parse.urlsplit(args.url)
    require(parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment, "Public HTTPS application URL is required")
    require(Path("/usr/bin/chromium").is_file() and Path("/usr/bin/labwc").exists(),
            "Expected the existing Chromium/labwc desktop")
    AUDITS.mkdir(parents=True, exist_ok=True, mode=0o700)
    AUDITS.chmod(0o700)
    state_dir = AUDITS/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
    state_dir.mkdir(mode=0o700)
    log = state_dir/"install.log"
    state = {"formatVersion": 1, "user": user.pw_name, "backupReceipt": receipt,
             "phase": "backed-up", "state": str(state_dir/"state.json")}
    if args.original_package_list:
        state["packageBaseline"] = package_baseline(args.original_package_list, state_dir)
    elif receipt.get("originalPackageList"):
        state["packageBaseline"] = receipt["originalPackageList"]
    save(state_dir/"state.json", state)
    command(["apt-get", "update"], log)
    command(["apt-get", "install", "-y", "--no-install-recommends", *PACKAGES], log)
    require(not ROOT.is_symlink(), "Runtime installation directory must not be a link")
    public_directory(ROOT)
    shutil.copyfile(Path(__file__).with_name("kiosk_runtime.py"), ROOT/"kiosk_runtime.py")
    (ROOT/"kiosk_runtime.py").chmod(0o755)
    home = Path(user.pw_dir)
    configuration = {"formatVersion": 1, "url": args.url, "inputMode": args.input_mode,
                     "profile": str(home/".local/share/qingjuan-pi/chromium")}
    owned_write(home/".config/qingjuan-pi/kiosk.json", json.dumps(configuration, indent=2) + "\n", user)
    for name, runtime in [("qingjuan-kiosk", "browser"), ("qingjuan-input", "input")]:
        owned_write(home/".config/systemd/user"/(name + ".service"), unit(runtime), user)
    for name in ("fcitx5", "squeekboard"):
        owned_write(home/".config/autostart"/(name + ".desktop"),
                    "[Desktop Entry]\nType=Application\nName=" + name + "\nHidden=true\n", user)
    owned_write(home/".config/fcitx5/profile", "[Groups/0]\nName=Default\nDefault Layout=gb\nDefaultIM=pinyin\n\n"
                "[Groups/0/Items/0]\nName=keyboard-gb\nLayout=\n\n[Groups/0/Items/1]\nName=pinyin\nLayout=\n\n[GroupOrder]\n0=Default\n", user)
    autostart = home/".config/labwc/autostart"
    original = autostart.read_text() if autostart.exists() else ""
    require(MARK_BEGIN not in original and MARK_END not in original, "A kiosk startup block already exists")
    block = ("\n" + MARK_BEGIN + "\n"
             "systemctl --user import-environment WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE\n"
             "dbus-update-activation-environment --systemd WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE\n"
             "systemctl --user --no-block start qingjuan-input.service qingjuan-kiosk.service\n"
             + MARK_END + "\n")
    owned_write(autostart, original + block, user, 0o700)
    state.update({"phase": "installed", "inputMode": args.input_mode, "url": args.url,
                  "runtimeSha256": sha(ROOT/"kiosk_runtime.py"),
                  "packagesRetainedOnRollback": PACKAGES,
                  "acceptanceRequired": ["native Chinese touchscreen input or explicit xwayland fallback",
                                         "5-second browser exit recovery", "reboot", "offline recovery"]})
    save(state_dir/"state.json", state)
    user_command(user, ["systemctl", "--user", "daemon-reload"], log, check=False)
    if args.start:
        # labwc's autostart supplies the GUI environment on the next login. A
        # live start is explicit and must be invoked from that desktop session.
        user_command(user, ["systemctl", "--user", "restart", "qingjuan-input.service", "qingjuan-kiosk.service"], log)
    return state


def input_mode(args):
    user = actor(args.user)
    path = Path(user.pw_dir)/".config/qingjuan-pi/kiosk.json"
    config = json.loads(path.read_text())
    config["inputMode"] = args.mode
    owned_write(path, json.dumps(config, indent=2) + "\n", user)
    log = AUDITS/"input-mode.log"
    user_command(user, ["systemctl", "--user", "restart", "qingjuan-input.service", "qingjuan-kiosk.service"], log)
    return {"ok": True, "inputMode": args.mode, "desktopRetained": "labwc", "acceptanceRequired": True}


def rollback(args):
    state = json.loads(args.state.read_text())
    user = actor(state["user"])
    receipt = state["backupReceipt"]
    require(sha(receipt["backup"]) == receipt["sha256"], "Rollback archive hash differs")
    require(compatible_managed_paths(receipt, user), "Rollback path boundary differs")
    dconf_source = Path(receipt["directory"])/"dconf-before.ini"
    require(receipt.get("dconfCaptured") and dconf_source.is_file(), "Original dconf snapshot is unavailable; scoped rollback refused")
    if receipt.get("dconfSha256"):
        require(sha(dconf_source) == receipt["dconfSha256"], "Original dconf snapshot hash differs")
    dconf_plan = scoped_dconf_plan(dconf_source.read_text())
    if args.original_package_list:
        state["packageBaseline"] = package_baseline(args.original_package_list, args.state.parent)
        save(args.state, state)
    baseline = state.get("packageBaseline") or receipt.get("originalPackageList")
    if baseline:
        require(sha(baseline["path"]) == baseline["sha256"], "Original package baseline hash differs")
        prior_packages = Path(baseline["path"]).read_text()
    else:
        prior_packages = (Path(receipt["directory"])/"packages-before.tsv").read_text()
    log = args.state.parent/"rollback.log"
    user_command(user, ["systemctl", "--user", "stop", "qingjuan-kiosk.service", "qingjuan-input.service"], log, check=False)
    for path in sorted(managed(user), key=lambda p: len(p.parts), reverse=True):
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    restored = []
    with tarfile.open(receipt["backup"], "r:gz") as packed:
        for member in packed.getmembers():
            require(member.name.startswith("root/") and ".." not in Path(member.name).parts,
                    "Unsafe rollback archive member")
            absolute = Path("/")/member.name.removeprefix("root/")
            if any(absolute == p or absolute.is_relative_to(p) for p in managed(user)):
                member.name = member.name.removeprefix("root/")
                restored.append(member)
        packed.extractall("/", members=restored, filter="fully_trusted")
    # New packages are deliberately retained; suppress their package-provided
    # autostart when Fcitx did not exist before this installation.
    if not any(line.startswith("fcitx5\t") or line.startswith("fcitx5:") for line in prior_packages.splitlines()):
        owned_write(Path(user.pw_dir)/".config/autostart/fcitx5.desktop",
                    "[Desktop Entry]\nType=Application\nName=Fcitx5\nHidden=true\n", user)
    restore_scoped_dconf(user, dconf_plan, args.state.parent, log)
    user_command(user, ["systemctl", "--user", "daemon-reload"], log, check=False)
    state["phase"] = "configuration-rolled-back"
    save(args.state, state)
    return {"ok": True, "phase": state["phase"], "packagesRemoved": False,
            "networkDisplayAndDesktopUntouched": True, "reloginRequired": True,
            "onboardAndToolkitPreferencesRestored": True,
            "usedOriginalPackageBaseline": baseline is not None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("backup"); p.add_argument("--user", required=True)
    p.add_argument("--original-package-list", type=Path)
    p = sub.add_parser("install"); p.add_argument("--user", required=True)
    p.add_argument("--url", required=True); p.add_argument("--backup-receipt", type=Path, required=True)
    p.add_argument("--input-mode", choices=["native", "xwayland"], default="native")
    p.add_argument("--start", action="store_true")
    p.add_argument("--original-package-list", type=Path)
    p = sub.add_parser("input-mode"); p.add_argument("--user", required=True)
    p.add_argument("--mode", choices=["native", "xwayland"], required=True)
    p = sub.add_parser("rollback"); p.add_argument("--state", type=Path, required=True)
    p.add_argument("--original-package-list", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    require(os.geteuid() == 0, "Execute this script as root on the Pi")
    return {"backup": backup, "install": install, "input-mode": input_mode, "rollback": rollback}[args.command](args)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except PiError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print("Pi operation failed; private state is retained for inspection.", file=sys.stderr)
        raise SystemExit(1)
