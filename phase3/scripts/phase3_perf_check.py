#!/usr/bin/env python3
"""
Redline Rogues — Phase 3 World Streaming, Instancing & Optimization Validator
"""
import os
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
            line += 1; i += 1; continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n": i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n": line += 1
                i += 1
            i += 2; continue
        if ch in ("'", '"'):
            q = ch; i += 1
            while i < n and text[i] != q:
                if text[i] == "\\": i += 2; continue
                if text[i] == "\n": raise SyntaxError(f"{path}:{line}: Unterminated string")
                i += 1
            if i >= n: raise SyntaxError(f"{path}:{line}: Unterminated string at EOF")
            i += 1; continue
        if ch == "`":
            i += 1
            while i < n and text[i] != "`":
                if text[i] == "\\": i += 2; continue
                if text[i] == "\n": line += 1
                i += 1
            if i >= n: raise SyntaxError(f"{path}:{line}: Unterminated template literal")
            i += 1; continue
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

    st_path = os.path.join(root, "js/streaming.js")
    w_path = os.path.join(root, "js/world.js")
    eng_path = os.path.join(root, "js/engine.js")
    ms_path = os.path.join(root, "js/missions.js")
    idx_path = os.path.join(root, "index.html")
    sw_path = os.path.join(root, "sw.js")

    for p in (st_path, w_path, eng_path, ms_path, idx_path, sw_path):
        if not os.path.isfile(p):
            errors.append(f"Missing Phase 3 file: {os.path.relpath(p, root)}")
    if errors:
        for e in errors: print("FAIL:", e)
        sys.exit(1)

    try:
        check_js_balance(st_path)
        print("[PASS] JS syntax/delimiters: js/streaming.js")
    except Exception as exc:
        errors.append(str(exc))

    st = open(st_path, encoding="utf-8").read()
    w = open(w_path, encoding="utf-8").read()
    eng = open(eng_path, encoding="utf-8").read()
    ms = open(ms_path, encoding="utf-8").read()
    idx = open(idx_path, encoding="utf-8").read()
    sw = open(sw_path, encoding="utf-8").read()

    guards = [
        ("P3-01 streaming.js loaded in index.html & sw.js", "js/streaming.js" in idx and "js/streaming.js" in sw),
        ("P3-02 250m x 250m spatial chunk grid", "CHUNK_SIZE = 250" in st and "registerObject(" in st and "registerCollider(" in st),
        ("P3-03 InstancedMesh batching (curbs, lamps, palms, pines, roofs)", w.count("THREE.InstancedMesh") >= 10),
        ("P3-04 Spatial collider neighborhood query in resolveCollisions()", "WorldStreamer.queryColliders(" in eng),
        ("P3-05 Entity distance & LOD culling + shadow frustum scaling", "culledVehicles" in st and "culledNpcs" in st and "shadowSpan" in st),
        ("P3-06 Particle budget caps per quality preset", "getParticleCap(" in eng and "particleCap:" in st),
        ("P3-07 Adaptive sustained-FPS quality guard", "autoAdaptEnabled" in st and "lowFpsAccumSec" in st),
        ("P3-08 DIAG overlay reports Chunks(250m), Instanced & Culled metrics", "WorldStreamer.getDiagSummary" in eng and "Chunks(250m):" in st),
        ("P3-09 Phase 2 abortActive() NPC cleanup preserved", "game.npcs = game.npcs.filter(n => !owned.has(n))" in ms),
    ]
    for name, ok in guards:
        if ok:
            print(f"[PASS] Phase 3 Guard: {name}")
        else:
            errors.append(f"Phase 3 Guard failed: {name}")

    if errors:
        print("\n=== PHASE 3 STREAMING CHECK FAILED ===")
        for e in errors: print("  FAIL:", e)
        sys.exit(1)

    print("\n=== ALL PHASE 3 STREAMING & OPTIMIZATION CHECKS PASSED (9/9 guards) ===")

if __name__ == "__main__":
    main()
