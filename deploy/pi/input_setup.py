#!/usr/bin/env python3
"""User-scoped, reproducible input setup for the accepted Pi XWayland fallback.

Run as the desktop user in its graphical session, after qingjuan-input.service
has started: python3 input_setup.py apply. This never restarts the kiosk.
The first apply atomically preserves exact managed settings/files in a private
before.json. Existing entries are retained; newly managed paths are appended
before their first write. reset-baseline
archives that receipt; use it only after a deliberate original-system rollback.

Onboard sources: /usr/share/onboard/layouts/Phone.onboard (GPLv3+, original
copyright/license retained in the derived user layout), Onboard DBUS.md,
KbdWindow.py WMQuirksDefault. Fcitx theme format: fcitx-im.org/wiki/Fcitx_5_Theme.
"""
from __future__ import annotations

import argparse
import base64
import configparser
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

HOME_DIR = Path.home()
STATE = HOME_DIR / ".local/state/qingjuan-pi/input-setup"
BEFORE = STATE / "before.json"
LAYOUT = HOME_DIR / ".local/share/onboard/layouts/QingjuanPhone.onboard"
CANDIDATES = HOME_DIR / ".local/share/onboard/layouts/QingjuanCandidates.svg"
THEME = HOME_DIR / ".local/share/fcitx5/themes/qingjuan-touch"
MANAGED = [HOME_DIR / ".config/fcitx5/conf/classicui.conf",
           HOME_DIR / ".config/fcitx5/conf/pinyin.conf",
           HOME_DIR / ".config/fcitx5/config", HOME_DIR / ".config/fcitx5/profile",
           LAYOUT, THEME, CANDIDATES]


def settings() -> list[tuple[str, str, object]]:
    result = [
        ("org.gnome.desktop.interface", "toolkit-accessibility", True),
        ("org.onboard", "layout", str(LAYOUT)),
        ("org.onboard", "theme", "/usr/share/onboard/themes/Droid.theme"),
        ("org.onboard", "key-label-font", "Noto Sans CJK SC"),
        ("org.onboard", "start-minimized", True),
        ("org.onboard.auto-show", "enabled", True),
        ("org.onboard.auto-show", "hide-on-key-press", False),
        ("org.onboard.auto-show", "keyboard-device-detection-enabled", False),
        ("org.onboard.auto-show", "tablet-mode-detection-enabled", False),
        ("org.onboard.auto-show", "reposition-method-floating", "none"),
        ("org.onboard.window", "docking-enabled", False),
        ("org.onboard.window", "force-to-top", True),
        ("org.onboard.window", "window-decoration", False),
        ("org.onboard.window", "window-handles", ""),
        ("org.onboard.window", "keep-aspect-ratio", False),
        ("org.onboard.icon-palette", "in-use", True),
        ("org.onboard.typing-assistance.word-suggestions", "enabled", False),
        ("org.onboard.typing-assistance.word-suggestions", "auto-learn", False),
        ("org.onboard.typing-assistance.word-suggestions", "stealth-mode", True),
    ]
    for orientation in ("portrait", "landscape"):
        schema = "org.onboard.window." + orientation
        result += [(schema, "x", 0), (schema, "y", 480),
                   (schema, "width", 480), (schema, "height", 320)]
        schema = "org.onboard.icon-palette." + orientation
        result += [(schema, "x", 408), (schema, "y", 408),
                   (schema, "width", 64), (schema, "height", 64)]
    return result


def gui_environment() -> dict[str, str]:
    if os.geteuid() == 0:
        raise RuntimeError("Run input_setup as the desktop user, not root")
    env = dict(os.environ)
    imported = subprocess.check_output(
        ["systemctl", "--user", "show-environment"], text=True)
    allowed = {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS",
               "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE"}
    for line in imported.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in allowed:
            env[key] = value
    if not env.get("DISPLAY") or not env.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("The desktop session must import DISPLAY and its D-Bus address first")
    os.environ.update({key: env[key] for key in allowed if key in env})
    return env


def run(argv: list[str], env: dict[str, str], *, capture: bool = False) -> str:
    result = subprocess.run(argv, env=env, check=True, text=True,
                            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.PIPE, timeout=20)
    return result.stdout.strip() if capture else ""


def atomic_json(path: Path, value: object, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    fd, temporary = tempfile.mkstemp(prefix=".input-before-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        if exclusive:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def snapshot_path(path: Path) -> dict:
    if path.is_symlink():
        raise RuntimeError("Managed input paths must not be symbolic links")
    value = {"path": str(path), "exists": path.exists(), "directory": path.is_dir()}
    if path.is_file():
        value.update(data=base64.b64encode(path.read_bytes()).decode(),
                     mode=path.stat().st_mode & 0o777)
    elif path.is_dir():
        value["files"] = [snapshot_path(child) for child in sorted(path.rglob("*"))
                          if child.is_file() or child.is_symlink()]
    return value


def save_baseline(env: dict[str, str]) -> None:
    if BEFORE.is_symlink():
        raise RuntimeError("The input baseline must not be a symlink")
    if BEFORE.exists():
        value = json.loads(BEFORE.read_text())
        if value.get("formatVersion") != 1:
            raise RuntimeError("Unrecognized input baseline")
        recorded = {item["path"] for item in value.get("files", [])}
        additions = [snapshot_path(path) for path in MANAGED if str(path) not in recorded]
        if additions:
            value["files"].extend(additions)
            value["extendedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
            atomic_json(BEFORE, value)
        return
    records = []
    for schema, key, _ in settings():
        # These installed schemas have fixed paths matching their dotted names.
        dconf_path = "/" + schema.replace(".", "/") + "/" + key
        records.append({"schema": schema, "key": key, "dconfPath": dconf_path,
                        "userValue": run(["dconf", "read", dconf_path], env, capture=True)})
    atomic_json(BEFORE, {"formatVersion": 1, "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                         "settings": records, "files": [snapshot_path(p) for p in MANAGED]},
                exclusive=True)


def write_layout() -> None:
    source_dir = Path("/usr/share/onboard/layouts")
    source = (source_dir / "Phone.onboard").read_text()
    # Retain the upstream license and all standard letter/number/symbol layers.
    source = source.replace('id="Phone"', 'id="QingjuanPhone"', 1)
    source = source.replace('summary="Mobile keyboard for small screens"',
                            'summary="Qingjuan small-screen input with direct IM and hide controls"')
    for attribute in ("file", "filename"):
        import re
        source = re.sub(attribute + r'="([^"/]+)"',
                        lambda match: attribute + '="' + str(source_dir / match[1]) + '"', source)
    # Include attributes also use single quotes in the stock wordlist panel.
    source = source.replace("file='word_suggestions.xml'",
                            "file='/usr/share/onboard/layouts/word_suggestions.xml'")
    old = '<key group="alphanumeric" id="AA01" char="," label="," unlatch_layer="false"/>'
    new = '<key group="bottomrow" id="AA01" keysym="0xff2a" label="中/英" action="single-stroke"/>'
    if source.count(old) != 1:
        raise RuntimeError("Unexpected installed Phone layout; no automatic modification made")
    source = source.replace(old, new)
    old = '<key group="alphanumeric" id="AA02" char="." label="." unlatch_layer="false"/>'
    new = '<key group="bottomrow" id="hide" svg_id="AA02" label="收起" button="true"/>'
    if source.count(old) != 1:
        raise RuntimeError("Unexpected installed Phone hide slot")
    source = source.replace(old, new)
    # Keep common sentence punctuation on the number layer. These replace its
    # Tab and semicolon slots; advanced desktop shortcuts are outside this kiosk.
    old_tab = '<key group="alphanumeric" id="TAB"/>'
    new_tab = '<key group="alphanumeric" id="comma" svg_id="TAB" keysym="0x2c" label="," unlatch_layer="false"/>'
    old_semicolon = '<key group="alphanumeric" id="BB01" char=";" label=";"/>'
    new_period = '<key group="alphanumeric" id="BB01" keysym="0x2e" label="." unlatch_layer="false"/>'
    if source.count(old_tab) != 1 or source.count(old_semicolon) != 1:
        raise RuntimeError("Unexpected installed Phone punctuation slots")
    source = source.replace(old_tab, new_tab).replace(old_semicolon, new_period)
    # ClassicUI's X11 candidate popup handles mouse button events, not native
    # touch. Keep selection on Onboard's working touch path: number key events
    # choose the matching visible candidate; PageUp/PageDown change its page.
    # At 480x320 this row yields six ~80x50 targets without enlarging the overlay.
    candidate_keys = [
        ("candidate_prev", "0xff55", "上页"),
        ("candidate_1", "0x31", "选1"),
        ("candidate_2", "0x32", "选2"),
        ("candidate_3", "0x33", "选3"),
        ("candidate_4", "0x34", "选4"),
        ("candidate_next", "0xff56", "下页"),
    ]
    row = '<panel filename="' + str(CANDIDATES) + '">'
    row += ''.join('<key group="candidate-controls" id="' + key + '" keysym="' + keysym +
                   '" label="' + label + '" action="single-stroke" unlatch_layer="false"/>'
                   for key, keysym, label in candidate_keys)
    row += '</panel>'
    container = '<box border="0.5" spacing="2.0" orientation="vertical">'
    if source.count(container) != 1:
        raise RuntimeError("Unexpected installed Phone row container")
    source = source.replace(container, container + '\n' + row, 1)
    LAYOUT.parent.mkdir(parents=True, exist_ok=True)
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="20">'
    svg += ''.join('<rect id="' + key + '" x="' + str(index * 40 + 0.5) +
                   '" y="0.5" width="39" height="19"/>'
                   for index, (key, _, _) in enumerate(candidate_keys))
    svg += '</svg>\n'
    CANDIDATES.write_text(svg)
    CANDIDATES.chmod(0o600)
    LAYOUT.write_text(source)
    LAYOUT.chmod(0o600)


def controller():
    import dbus
    bus = dbus.SessionBus()
    if not bus.name_has_owner("org.fcitx.Fcitx5"):
        raise RuntimeError("The configured input service has not started Fcitx yet")
    return dbus.Interface(bus.get_object("org.fcitx.Fcitx5", "/controller"),
                          "org.fcitx.Fcitx.Controller1")


def configure_fcitx() -> None:
    import dbus
    ctl = controller()
    global_config, _ = ctl.GetConfig("fcitx://config/global")
    triggers = global_config["Hotkey"]["TriggerKeys"]
    if "Zenkaku_Hankaku" not in list(triggers.values()):
        raise RuntimeError("Fcitx must retain its Zenkaku_Hankaku trigger for the direct 中/英 key")
    shutil.copytree("/usr/share/fcitx5/themes/default", THEME, dirs_exist_ok=True)
    conf = configparser.ConfigParser(interpolation=None, strict=False)
    conf.optionxform = str
    conf.read(THEME / "theme.conf")
    conf["Metadata"]["Name"] = "Qingjuan Touch"
    conf["InputPanel/TextMargin"]["Top"] = "10"
    conf["InputPanel/TextMargin"]["Bottom"] = "10"
    with (THEME / "theme.conf").open("w") as stream:
        # Fcitx's theme format must not receive ConfigParser's spaced delimiters.
        conf.write(stream, space_around_delimiters=False)
    updates = [
        ("fcitx://config/addon/classicui", {"Font": "Noto Sans CJK SC 20",
          "Vertical Candidate List": "True", "Theme": "qingjuan-touch",
          "UseDarkTheme": "False", "UseAccentColor": "False"}),
        ("fcitx://config/inputmethod/pinyin", {"PageSize": "4", "CloudPinyinEnabled": "False"}),
    ]
    for uri, values in updates:
        current, _ = ctl.GetConfig(uri)
        for key, value in values.items():
            current[key] = dbus.String(value, variant_level=1)
        ctl.SetConfig(uri, current)
    ctl.Save()


def keyboard_call(method: str) -> None:
    import dbus
    bus = dbus.SessionBus()
    # A get_object call during service startup can auto-activate a second Onboard
    # without GDK_BACKEND=x11. It then owns the name and breaks the managed child.
    if not bus.name_has_owner("org.onboard.Onboard"):
        raise RuntimeError("The configured input service has not started Onboard yet")
    keyboard = dbus.Interface(bus.get_object("org.onboard.Onboard",
        "/org/onboard/Onboard/Keyboard"), "org.onboard.Onboard.Keyboard")
    getattr(keyboard, method)()


def apply(env: dict[str, str]) -> dict:
    config = json.loads((HOME_DIR / ".config/qingjuan-pi/kiosk.json").read_text())
    if config.get("inputMode") != "xwayland":
        raise RuntimeError("This accepted input setup is for the recorded XWayland fallback only")
    controller()  # Preflight the existing input service before any write.
    save_baseline(env)
    write_layout()
    configure_fcitx()
    for schema, key, value in settings():
        literal = json.dumps(value, ensure_ascii=False) if isinstance(value, str) else str(value).lower()
        run(["gsettings", "set", schema, key, literal], env)
    run(["systemctl", "--user", "restart", "qingjuan-input.service"], env)
    for _ in range(50):
        try:
            keyboard_call("Hide")
            break
        except Exception:
            time.sleep(0.2)
    else:
        raise RuntimeError("Onboard D-Bus did not become ready after input-only restart")
    return {"ok": True, "baseline": str(BEFORE), "layout": str(LAYOUT),
            "candidateControls": {"asset": str(CANDIDATES), "pageSize": 4,
                                  "keys": ["上页", "选1", "选2", "选3", "选4", "下页"]},
            "keyboard": {"x": 0, "y": 480, "width": 480, "height": 320,
                         "placement": "floating-override-redirect"},
            "kioskRestarted": False, "cloudPinyin": False,
            "acceptanceRequired": "physical-finger touch remains a separate manual check"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["apply", "show", "hide", "toggle", "status", "reset-baseline"])
    args = parser.parse_args()
    env = gui_environment()
    if args.command == "apply":
        result = apply(env)
    elif args.command == "reset-baseline":
        if not BEFORE.is_file() or BEFORE.is_symlink():
            raise RuntimeError("No regular baseline exists to archive")
        archive = STATE / ("before-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
        os.rename(BEFORE, archive)
        result = {"archivedBaseline": str(archive), "nextApplyWillRecordCurrentState": True}
    elif args.command == "status":
        import dbus
        proxy = dbus.SessionBus().get_object("org.onboard.Onboard", "/org/onboard/Onboard/Keyboard")
        props = dbus.Interface(proxy, "org.freedesktop.DBus.Properties")
        result = {"visible": bool(props.Get("org.onboard.Onboard.Keyboard", "Visible")),
                  "baselineExists": BEFORE.is_file()}
    else:
        keyboard_call({"show": "Show", "hide": "Hide", "toggle": "ToggleVisible"}[args.command])
        result = {"requested": args.command}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
