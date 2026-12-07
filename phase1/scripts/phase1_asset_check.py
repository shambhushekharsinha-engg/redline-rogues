#!/usr/bin/env python3
"""
Redline Rogues — Phase 1 Automated GLB Binary, Manifest & Pipeline Validator
Usage:
    python phase1/scripts/phase1_asset_check.py <frontend_dir>
"""
import json
import os
import struct
import sys

REQUIRED_NODES = {
    "vehicles": {
        "apex_gtr": ["body_paint", "wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr", "headlight_l", "headlight_r", "exhaust_l", "exhaust_r"],
        "vortex_muscle": ["body_paint", "wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr"],
        "metro_police": ["body_paint", "wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr", "siren_l", "siren_r"],
        "apache_chopper": ["body_paint", "rotor_main", "rotor_tail"],
    },
    "characters": {
        "_default": ["rig", "head", "torso", "leg_l", "leg_r", "arm_l", "arm_r"],
    },
    "weapons": {
        "_default": ["weapon_root", "muzzle_point", "optic_dot"],
    },
}

MAX_TRIS = {
    "vehicles": 12000,
    "characters": 6000,
    "weapons": 4000,
    "props": 1500,
}


def validate_glb(filepath, asset_id, category):
    raw = open(filepath, "rb").read()
    if len(raw) < 28:
        raise ValueError(f"{asset_id}: file too small ({len(raw)} bytes)")

    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67:
        raise ValueError(f"{asset_id}: invalid glTF magic 0x{magic:08x}")
    if version != 2:
        raise ValueError(f"{asset_id}: unsupported glTF version {version}")
    if total_len != len(raw):
        raise ValueError(f"{asset_id}: header length {total_len} != actual {len(raw)}")

    json_len, json_type = struct.unpack_from("<II", raw, 12)
    if json_type != 0x4E4F534A or json_len % 4 != 0:
        raise ValueError(f"{asset_id}: invalid JSON chunk header or alignment")
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))

    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", raw, bin_off)
    if bin_type != 0x004E4942 or bin_len % 4 != 0:
        raise ValueError(f"{asset_id}: invalid BIN chunk header or alignment")
    if bin_off + 8 + bin_len != len(raw):
        raise ValueError(f"{asset_id}: BIN chunk length mismatch")

    # Verify nodes, triangle count & buffer bounds
    node_names = {n.get("name", "") for n in gltf.get("nodes", [])}
    req = REQUIRED_NODES.get(category, {}).get(asset_id) or REQUIRED_NODES.get(category, {}).get("_default") or []
    missing_nodes = [rn for rn in req if rn not in node_names]
    if missing_nodes:
        raise ValueError(f"{asset_id}: missing required convention nodes: {missing_nodes}")

    accessors = gltf.get("accessors", [])
    bvs = gltf.get("bufferViews", [])
    for idx, bv in enumerate(bvs):
        if bv["byteOffset"] + bv["byteLength"] > bin_len:
            raise ValueError(f"{asset_id}: bufferView {idx} overflows BIN buffer")

    tris = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "POSITION" not in prim.get("attributes", {}) or "NORMAL" not in prim["attributes"]:
                raise ValueError(f"{asset_id}: primitive missing POSITION or NORMAL")
            pos_acc = accessors[prim["attributes"]["POSITION"]]
            if "min" not in pos_acc or "max" not in pos_acc:
                raise ValueError(f"{asset_id}: POSITION accessor missing min/max bounds")
            if "indices" in prim:
                tris += accessors[prim["indices"]]["count"] // 3
            else:
                tris += pos_acc["count"] // 3

    cap = MAX_TRIS.get(category, 12000)
    if tris == 0 or tris > cap:
        raise ValueError(f"{asset_id}: triangle count {tris} outside 1..{cap} budget")

    return tris, len(raw)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    errors = []

    manifest_path = os.path.join(root, "assets/manifest.json")
    licenses_path = os.path.join(root, "assets/LICENSES.md")
    loader_path = os.path.join(root, "js/asset_loader.js")
    idx_path = os.path.join(root, "index.html")
    ent_path = os.path.join(root, "js/entities.js")
    eng_path = os.path.join(root, "js/engine.js")
    world_path = os.path.join(root, "js/world.js")

    for p in (manifest_path, licenses_path, loader_path, idx_path, ent_path, eng_path, world_path):
        if not os.path.isfile(p):
            errors.append(f"Missing Phase 1 file: {os.path.relpath(p, root)}")
    if errors:
        for e in errors:
            print("FAIL:", e)
        sys.exit(1)

    manifest = json.loads(open(manifest_path, encoding="utf-8").read())
    assets = manifest.get("assets", {})
    if len(assets) < 10:
        errors.append(f"Expected at least 10 starter GLB assets in manifest.json, found {len(assets)}")

    licenses_txt = open(licenses_path, encoding="utf-8").read()
    total_bytes = 0
    total_tris = 0

    for aid, meta in assets.items():
        fp = os.path.join(root, meta["url"])
        if not os.path.isfile(fp):
            errors.append(f"Missing GLB file for '{aid}': {meta['url']}")
            continue
        if aid not in licenses_txt:
            errors.append(f"Asset '{aid}' is not documented in assets/LICENSES.md")
        try:
            tris, nbytes = validate_glb(fp, aid, meta["category"])
            total_tris += tris
            total_bytes += nbytes
            print(f"[PASS] GLB {aid:15s} ({meta['category']:10s}) | {tris:4d} tris | {nbytes:6d} bytes")
        except Exception as exc:
            errors.append(str(exc))

    # Verify Phase 1 runtime wiring guards
    idx = open(idx_path, encoding="utf-8").read()
    ent = open(ent_path, encoding="utf-8").read()
    eng = open(eng_path, encoding="utf-8").read()
    world = open(world_path, encoding="utf-8").read()
    ldr = open(loader_path, encoding="utf-8").read()

    guards = [
        ("P1-01 GLTFLoader script + fallback", "GLTFLoader.js" in idx and "js/asset_loader.js" in idx),
        ("P1-02 AssetManager preload + cache + fallback", "preloadAll(" in ldr and "instantiate(" in ldr and "file://" in ldr),
        ("P1-03 Async boot preloading in engine.js", "async init()" in eng and "AssetManager.preloadAll" in eng),
        ("P1-04 Vehicle & Character GLB hooks in entities.js", "AssetManager.has(glbId)" in ent and "AssetManager.has(charId)" in ent and "vortex47_fp" in ent),
        ("P1-05 Prop GLB hooks in world.js", "AssetManager.has('street_lamp')" in world and "AssetManager.has('fuel_barrel')" in world),
        ("P1-06 DIAG overlay reports GLB stats", "AssetManager.getStats" in eng and "GLB (" in eng),
        ("P1-07 Total starter pack payload <= 1.5 MB", total_bytes <= 1500000),
    ]
    for name, ok in guards:
        if ok:
            print(f"[PASS] Phase 1 Guard: {name}")
        else:
            errors.append(f"Phase 1 Guard failed: {name}")

    if errors:
        print("\n=== PHASE 1 ASSET CHECK FAILED ===")
        for e in errors:
            print("  FAIL:", e)
        sys.exit(1)

    print(f"\n=== ALL PHASE 1 ASSET CHECKS PASSED ({len(assets)} GLBs, {total_tris:,} tris, {total_bytes/1024:.1f} KB total) ===")


if __name__ == "__main__":
    main()
