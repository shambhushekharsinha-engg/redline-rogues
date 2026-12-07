#!/usr/bin/env python3
"""
Redline Rogues — Phase 0 Automated Frontend Static & Integrity Checker
Usage:
    python phase0/scripts/phase0_static_check.py <frontend_dir>
Exits 0 on full pass, non-zero on any failure.
"""
import os
import re
import sys

def check_js_balance(path):
    text = open(path, encoding="utf-8").read()
    i, n = 0, len(text)
    stack = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    line = 1
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n":
                    line += 1
                i += 1
            i += 2
            continue
        if ch in ("'", '"'):
            q = ch
            i += 1
            while i < n and text[i] != q:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "\n":
                    raise SyntaxError(f"{path}:{line}: Unterminated string")
                i += 1
            if i >= n:
                raise SyntaxError(f"{path}:{line}: Unterminated string at EOF")
            i += 1
            continue
        if ch == "`":
            i += 1
            while i < n and text[i] != "`":
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "\n":
                    line += 1
                i += 1
            if i >= n:
                raise SyntaxError(f"{path}:{line}: Unterminated template literal")
            i += 1
            continue
        if ch in pairs:
            stack.append((ch, line))
        elif ch in pairs.values():
            if not stack or pairs[stack[-1][0]] != ch:
                raise SyntaxError(f"{path}:{line}: Unexpected '{ch}'")
            stack.pop()
        i += 1
    if stack:
        raise SyntaxError(f"{path}: Unclosed delimiter {stack[-1]}")

def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    errors = []

    required_files = [
        "index.html", "sw.js", "css/style.css",
        "js/audio.js", "js/textures.js", "js/data.js",
        "js/world.js", "js/entities.js", "js/controls.js", "js/engine.js"
    ]
    for rel in required_files:
        fp = os.path.join(root, rel)
        if not os.path.isfile(fp):
            errors.append(f"Missing required file: {rel}")

    if errors:
        for e in errors:
            print("FAIL:", e)
        sys.exit(1)

    js_files = [os.path.join(root, r) for r in required_files if r.endswith(".js")]
    for jf in js_files:
        try:
            check_js_balance(jf)
            print(f"[PASS] JS syntax/delimiters: {os.path.relpath(jf, root)}")
        except Exception as exc:
            errors.append(str(exc))

    idx = open(os.path.join(root, "index.html"), encoding="utf-8").read()
    eng = open(os.path.join(root, "js/engine.js"), encoding="utf-8").read()
    ctrl = open(os.path.join(root, "js/controls.js"), encoding="utf-8").read()

    # 1. Cross-check all getElementById references exist in index.html
    html_ids = set(re.findall(r'id="([^"]+)"', idx))
    for jf in js_files:
        txt = open(jf, encoding="utf-8").read()
        for mid in re.findall(r"getElementById\(['\"]([^'\"]+)['\"]\)", txt):
            if mid not in html_ids:
                errors.append(f"Missing DOM id '{mid}' referenced in {os.path.basename(jf)}")
    if not errors:
        print(f"[PASS] DOM ID integrity ({len(html_ids)} IDs verified)")

    # 2. Cross-check all onclick="Game.xxx(" handlers exist on Game
    calls = set(re.findall(r'onclick="Game\.([a-zA-Z0-9_]+)\(', idx))
    calls |= set(re.findall(r'onclick="Game\.([a-zA-Z0-9_]+)\(', eng))
    defined = set(re.findall(r'^\s{4}([a-zA-Z0-9_]+)\s*\(', eng, re.M))
    missing_handlers = sorted(calls - defined)
    if missing_handlers:
        errors.append(f"Missing Game onclick handlers: {missing_handlers}")
    else:
        print(f"[PASS] Game onclick handlers ({len(calls)} verified)")

    # 3. Phase 0 Regression Guards (ensure all 12 blockers stay fixed)
    guards = [
        ("BUG-01 THREE guard", "typeof window.THREE === 'undefined'" in eng),
        ("BUG-02 Weapon HUD init sync", "this.selectWeapon(this.player.weaponIdx)" in eng),
        ("BUG-03 Blur/Visibility input reset", "resetAll()" in ctrl and "visibilitychange" in ctrl),
        ("BUG-04 Touch chopper descend", "isChopperDescending()" in ctrl and "isChopperDescending()" in eng),
        ("BUG-05 Race rival vehicle cleanup", "cleanupRaceEntities()" in eng),
        ("BUG-06 Particle material disposal", "pt.mesh.material.dispose()" in eng),
        ("BUG-07 WebGL context loss guard", "webglcontextlost" in eng),
        ("BUG-08 Pickup cooldown guard", "pk.cooldown > 0" in eng),
        ("BUG-09 Rank badge restore", "this.updateRankBadge()" in eng),
        ("BUG-10 Save sanitizer & schema", "sanitizeSave(" in eng and "schemaVersion" in eng),
        ("BUG-11 Safe SW registration", "navigator.serviceWorker.register" in eng),
        ("BUG-12 Live Diagnostics panel", "renderDiagnostics()" in eng and 'id="diagPanel"' in idx),
        ("BUG-13 Mobile HUD drawer & primary pills", "toggleMobileMenu" in eng and 'id="morePillsBtn"' in idx and 'id="extraPills"' in idx),
        ("BUG-14 Mobile auto-FAST & GPU scaling", "applyGraphicsPreset(" in eng and "this.isMobile ? 0 : 2" in eng and "hudLastRender" in eng),
        ("BUG-15 Sky dome camera.far scaling", "skyMesh.scale.setScalar" in eng),
        ("BUG-16 Portrait weapon dock clearance", "bottom: 196px" in open(os.path.join(root, "css/style.css"), encoding="utf-8").read()),
    ]
    for name, ok in guards:
        if ok:
            print(f"[PASS] Phase 0 Guard: {name}")
        else:
            errors.append(f"Phase 0 Guard failed: {name}")

    # 4. Three.js r147 compatibility check
    for bad in ["SRGBColorSpace", "outputColorSpace", "THREE.CapsuleGeometry"]:
        if bad in eng:
            errors.append(f"Incompatible Three.js r147 symbol found: {bad}")

    if errors:
        print("\n=== PHASE 0 STATIC CHECK FAILED ===")
        for e in errors:
            print("  FAIL:", e)
        sys.exit(1)

    print("\n=== ALL PHASE 0 STATIC CHECKS PASSED ===")

if __name__ == "__main__":
    main()
