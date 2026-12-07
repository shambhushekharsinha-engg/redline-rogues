#!/usr/bin/env python3
"""
Redline Rogues — Phase 1 Starter glTF 2.0 (.glb) Pack Generator
Produces standards-compliant binary .glb models following PHASE1_BLENDER_GLB_CONVENTION.md:
  - Right-handed Y-Up (+Y up, +Z forward, +X right), 1 unit = 1 meter
  - Ground pivot at (0, 0, 0)
  - Named rigging/animation nodes: body_paint, wheel_fl/fr/rl/rr, rotor_main/tail, head/torso/leg_l/leg_r/arm_l/arm_r
  - Valid PBR metallic-roughness materials, smooth/flat normals, accurate accessor min/max bounds
"""
import json
import math
import os
import struct
import sys


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_norm(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if l < 1e-9:
        return (0.0, 1.0, 0.0)
    return (v[0] / l, v[1] / l, v[2] / l)


class MeshPart:
    def __init__(self, material_name):
        self.material_name = material_name
        self.positions = []
        self.normals = []
        self.indices = []

    def add_tri(self, p0, p1, p2, n0=None, n1=None, n2=None):
        if n0 is None:
            n = v_norm(v_cross(v_sub(p1, p0), v_sub(p2, p0)))
            n0 = n1 = n2 = n
        base = len(self.positions)
        self.positions.extend([p0, p1, p2])
        self.normals.extend([n0, n1, n2])
        self.indices.extend([base, base + 1, base + 2])

    def add_quad(self, p0, p1, p2, p3):
        n = v_norm(v_cross(v_sub(p1, p0), v_sub(p2, p0)))
        base = len(self.positions)
        self.positions.extend([p0, p1, p2, p3])
        self.normals.extend([n, n, n, n])
        self.indices.extend([base, base + 1, base + 2, base, base + 2, base + 3])

    def add_box(self, cx, cy, cz, sx, sy, sz, taper_top=1.0, taper_front=1.0, slope_y_front=0.0, slope_y_back=0.0):
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        # 8 corners: bottom (-y) and top (+y), back (-z) and front (+z)
        bx = hx
        tx = hx * taper_top
        fx = hx * taper_front
        ftx = hx * taper_top * taper_front

        v000 = (cx - bx,  cy - hy,                  cz - hz)
        v100 = (cx + bx,  cy - hy,                  cz - hz)
        v101 = (cx + fx,  cy - hy,                  cz + hz)
        v001 = (cx - fx,  cy - hy,                  cz + hz)

        v010 = (cx - tx,  cy + hy + slope_y_back,   cz - hz)
        v110 = (cx + tx,  cy + hy + slope_y_back,   cz - hz)
        v111 = (cx + ftx, cy + hy + slope_y_front,  cz + hz)
        v011 = (cx - ftx, cy + hy + slope_y_front,  cz + hz)

        # Outward CCW faces
        self.add_quad(v011, v111, v110, v010)  # Top (+Y)
        self.add_quad(v000, v100, v101, v001)  # Bottom (-Y)
        self.add_quad(v001, v101, v111, v011)  # Front (+Z)
        self.add_quad(v100, v000, v010, v110)  # Back (-Z)
        self.add_quad(v101, v100, v110, v111)  # Right (+X)
        self.add_quad(v000, v001, v011, v010)  # Left (-X)

    def add_cylinder(self, cx, cy, cz, r_bot, r_top, length, segs=16, axis="y"):
        half = length * 0.5

        def pt(rad, ang, t):
            c, s = math.cos(ang), math.sin(ang)
            if axis == "y":
                return (cx + rad * c, cy + t, cz + rad * s)
            elif axis == "x":
                return (cx + t, cy + rad * c, cz + rad * s)
            else:  # z
                return (cx + rad * c, cy + rad * s, cz + t)

        def nrm(ang):
            c, s = math.cos(ang), math.sin(ang)
            if axis == "y":
                return (c, 0.0, s)
            elif axis == "x":
                return (0.0, c, s)
            else:
                return (c, s, 0.0)

        for i in range(segs):
            a0 = (i / segs) * math.tau
            a1 = ((i + 1) / segs) * math.tau
            p00 = pt(r_bot, a0, -half)
            p10 = pt(r_bot, a1, -half)
            p11 = pt(r_top, a1, half)
            p01 = pt(r_top, a0, half)
            if axis == "y":
                self.add_tri(p00, p01, p11, nrm(a0), nrm(a0), nrm(a1))
                self.add_tri(p00, p11, p10, nrm(a0), nrm(a1), nrm(a1))
            else:
                self.add_tri(p00, p10, p11, nrm(a0), nrm(a1), nrm(a1))
                self.add_tri(p00, p11, p01, nrm(a0), nrm(a1), nrm(a0))

            # Caps
            c_bot = pt(0.0, 0.0, -half)
            c_top = pt(0.0, 0.0, half)
            if r_bot > 1e-5:
                if axis == "y":
                    self.add_tri(c_bot, p00, p10)
                else:
                    self.add_tri(c_bot, p10, p00)
            if r_top > 1e-5:
                if axis == "y":
                    self.add_tri(c_top, p11, p01)
                else:
                    self.add_tri(c_top, p01, p11)

    def add_sphere(self, cx, cy, cz, radius, rings=10, segs=14):
        for r in range(rings):
            t0 = (r / rings) * math.pi
            t1 = ((r + 1) / rings) * math.pi
            for s in range(segs):
                p0 = (s / segs) * math.tau
                p1 = ((s + 1) / segs) * math.tau

                def sp(th, ph):
                    nx = math.sin(th) * math.cos(ph)
                    ny = math.cos(th)
                    nz = math.sin(th) * math.sin(ph)
                    return (cx + radius * nx, cy + radius * ny, cz + radius * nz), (nx, ny, nz)

                v00, n00 = sp(t0, p0)
                v10, n10 = sp(t1, p0)
                v11, n11 = sp(t1, p1)
                v01, n01 = sp(t0, p1)
                if r > 0:
                    self.add_tri(v00, v01, v11, n00, n01, n11)
                if r < rings - 1:
                    self.add_tri(v00, v11, v10, n00, n11, n10)


class GLBBuilder:
    def __init__(self, asset_name):
        self.asset_name = asset_name
        self.materials = {}
        self.mat_order = []
        self.nodes = []  # list of dicts: {name, translation, children, parts}

    def add_material(self, name, base_color, metallic=0.1, roughness=0.6, emissive=None):
        if name not in self.materials:
            self.mat_order.append(name)
        mat = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": list(base_color),
                "metallicFactor": float(metallic),
                "roughnessFactor": float(roughness),
            },
        }
        if emissive is not None:
            mat["emissiveFactor"] = list(emissive)
        self.materials[name] = mat
        return name

    def add_node(self, name, translation=(0.0, 0.0, 0.0), parent_idx=None):
        idx = len(self.nodes)
        self.nodes.append({
            "name": name,
            "translation": [float(translation[0]), float(translation[1]), float(translation[2])],
            "children": [],
            "parts": {},  # mat_name -> MeshPart
        })
        if parent_idx is not None:
            self.nodes[parent_idx]["children"].append(idx)
        return idx

    def part(self, node_idx, mat_name):
        parts = self.nodes[node_idx]["parts"]
        if mat_name not in parts:
            parts[mat_name] = MeshPart(mat_name)
        return parts[mat_name]

    def export_glb(self, out_path):
        bin_buf = bytearray()
        buffer_views = []
        accessors = []
        meshes = []
        gltf_nodes = []
        root_children = set(range(len(self.nodes)))
        for nd in self.nodes:
            for c in nd["children"]:
                root_children.discard(c)

        mat_index = {name: i for i, name in enumerate(self.mat_order)}
        total_tris = 0

        def push_bytes(raw_bytes, target):
            while len(bin_buf) % 4 != 0:
                bin_buf.append(0)
            offset = len(bin_buf)
            bin_buf.extend(raw_bytes)
            bv_idx = len(buffer_views)
            bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw_bytes)}
            if target is not None:
                bv["target"] = target
            buffer_views.append(bv)
            return bv_idx

        for nd in self.nodes:
            gnode = {"name": nd["name"]}
            tx, ty, tz = nd["translation"]
            if tx != 0.0 or ty != 0.0 or tz != 0.0:
                gnode["translation"] = [tx, ty, tz]
            if nd["children"]:
                gnode["children"] = list(nd["children"])

            primitives = []
            for mname, mp in nd["parts"].items():
                if not mp.indices:
                    continue
                total_tris += len(mp.indices) // 3
                pos_bytes = bytearray()
                nrm_bytes = bytearray()
                min_p = [1e9, 1e9, 1e9]
                max_p = [-1e9, -1e9, -1e9]
                for p, n in zip(mp.positions, mp.normals):
                    for k in range(3):
                        if p[k] < min_p[k]:
                            min_p[k] = p[k]
                        if p[k] > max_p[k]:
                            max_p[k] = p[k]
                    pos_bytes.extend(struct.pack("<3f", p[0], p[1], p[2]))
                    nrm_bytes.extend(struct.pack("<3f", n[0], n[1], n[2]))

                use_u32 = len(mp.positions) > 65535
                idx_bytes = bytearray()
                for idx_val in mp.indices:
                    idx_bytes.extend(struct.pack("<I" if use_u32 else "<H", idx_val))

                bv_pos = push_bytes(pos_bytes, 34962)
                bv_nrm = push_bytes(nrm_bytes, 34962)
                bv_idx = push_bytes(idx_bytes, 34963)

                acc_pos = len(accessors)
                accessors.append({
                    "bufferView": bv_pos,
                    "componentType": 5126,
                    "count": len(mp.positions),
                    "type": "VEC3",
                    "min": [round(min_p[0], 6), round(min_p[1], 6), round(min_p[2], 6)],
                    "max": [round(max_p[0], 6), round(max_p[1], 6), round(max_p[2], 6)],
                })
                acc_nrm = len(accessors)
                accessors.append({
                    "bufferView": bv_nrm,
                    "componentType": 5126,
                    "count": len(mp.normals),
                    "type": "VEC3",
                })
                acc_idx = len(accessors)
                accessors.append({
                    "bufferView": bv_idx,
                    "componentType": 5125 if use_u32 else 5123,
                    "count": len(mp.indices),
                    "type": "SCALAR",
                })
                primitives.append({
                    "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm},
                    "indices": acc_idx,
                    "material": mat_index[mname],
                })

            if primitives:
                mesh_idx = len(meshes)
                meshes.append({"name": nd["name"] + "_mesh", "primitives": primitives})
                gnode["mesh"] = mesh_idx
            gltf_nodes.append(gnode)

        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)

        gltf = {
            "asset": {
                "version": "2.0",
                "generator": "Redline Rogues Phase 1 GLB Pipeline",
                "copyright": "CC0 / Original Procedural Asset (Redline Rogues)",
            },
            "scene": 0,
            "scenes": [{"name": self.asset_name, "nodes": sorted(root_children)}],
            "nodes": gltf_nodes,
            "meshes": meshes,
            "materials": [self.materials[m] for m in self.mat_order],
            "accessors": accessors,
            "bufferViews": buffer_views,
            "buffers": [{"byteLength": len(bin_buf)}],
        }

        json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        while len(json_bytes) % 4 != 0:
            json_bytes += b" "

        total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total_len))
            f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
            f.write(json_bytes)
            f.write(struct.pack("<II", len(bin_buf), 0x004E4942))
            f.write(bin_buf)

        return {"path": out_path, "bytes": total_len, "tris": total_tris, "nodes": [n["name"] for n in self.nodes]}


def add_wheel_node(b, parent, name, x, y, z, radius=0.40, width=0.29):
    wn = b.add_node(name, (x, y, z), parent)
    b.part(wn, "tire").add_cylinder(0, 0, 0, radius, radius, width, segs=16, axis="x")
    b.part(wn, "alloy").add_cylinder(0, 0, 0, radius * 0.64, radius * 0.64, width + 0.02, segs=12, axis="x")
    b.part(wn, "caliper").add_box(0.0, 0.08, 0.14, width * 0.55, 0.16, 0.15)
    return wn


def build_car(out_path, name, primary_rgba, style="gtr"):
    b = GLBBuilder(name)
    b.add_material("body_paint", primary_rgba, metallic=0.78, roughness=0.18)
    b.add_material("carbon_trim", (0.07, 0.08, 0.10, 1.0), metallic=0.35, roughness=0.42)
    b.add_material("glass_tinted", (0.04, 0.08, 0.14, 1.0), metallic=0.88, roughness=0.08)
    b.add_material("chrome", (0.88, 0.91, 0.95, 1.0), metallic=0.95, roughness=0.12)
    b.add_material("tire", (0.08, 0.08, 0.09, 1.0), metallic=0.05, roughness=0.88)
    b.add_material("alloy", (0.76, 0.80, 0.86, 1.0), metallic=0.88, roughness=0.22)
    b.add_material("caliper", (0.92, 0.12, 0.12, 1.0), metallic=0.3, roughness=0.35)
    b.add_material("headlight", (0.92, 0.97, 1.0, 1.0), metallic=0.1, roughness=0.1, emissive=(0.8, 0.92, 1.0))
    b.add_material("taillight", (0.9, 0.08, 0.08, 1.0), metallic=0.1, roughness=0.2, emissive=(0.85, 0.06, 0.06))
    if style == "police":
        b.add_material("siren_red", (0.95, 0.12, 0.12, 1.0), metallic=0.1, roughness=0.15, emissive=(1.0, 0.1, 0.1))
        b.add_material("siren_blue", (0.12, 0.45, 0.98, 1.0), metallic=0.1, roughness=0.15, emissive=(0.1, 0.45, 1.0))

    root = b.add_node(name + "_root")
    body = b.add_node("body_paint", (0, 0, 0), root)
    trim = b.add_node("chassis_trim", (0, 0, 0), root)

    is_muscle = (style == "muscle")
    is_police = (style == "police")
    length = 4.78 if is_police else (4.68 if is_muscle else 4.62)
    width = 2.08 if is_muscle else 2.02

    # Sculpted lower beltline + tapered hood + muscular rear haunches
    bp = b.part(body, "body_paint")
    bp.add_box(0, 0.62, 0.0, width, 0.56, length * 0.68, taper_top=0.94)
    # Sloped aerodynamic hood (+Z front)
    bp.add_box(0, 0.60, length * 0.34, width * 0.94, 0.48, length * 0.30, taper_top=0.90, taper_front=0.88, slope_y_front=-0.12, slope_y_back=0.04)
    # Rear deck / trunk (-Z back)
    bp.add_box(0, 0.68, -length * 0.34, width * 0.96, 0.52, length * 0.28, taper_top=0.92, taper_front=0.96, slope_y_back=-0.05)
    # Fender flares over wheel arches
    for sx in (-1, 1):
        bp.add_box(sx * (width * 0.48), 0.58, length * 0.30, 0.22, 0.38, 1.02, taper_top=0.82)
        bp.add_box(sx * (width * 0.48), 0.62, -length * 0.30, 0.24, 0.42, 1.08, taper_top=0.82)
    # Roof cap & side mirrors
    roof_h = 1.38 if is_police else 1.28
    bp.add_box(0, roof_h, -0.22, width * 0.72, 0.09, 1.72 if is_police else 1.48, taper_top=0.92)
    for sx in (-1, 1):
        bp.add_box(sx * (width * 0.52), 0.98, 0.52, 0.24, 0.13, 0.20, taper_front=0.8)
    if is_muscle:
        # Hood intake scoop
        b.part(trim, "carbon_trim").add_box(0, 0.92, 1.15, 0.68, 0.16, 0.92, taper_top=0.84, slope_y_front=-0.04)

    # Tinted sloped cabin greenhouse
    b.part(trim, "glass_tinted").add_box(0, (0.90 + roof_h) * 0.5, -0.18, width * 0.80, roof_h - 0.86, 2.35 if is_police else 2.18, taper_top=0.78, taper_front=0.92)

    # Front splitter, grille, rear diffuser & twin chrome exhausts
    ct = b.part(trim, "carbon_trim")
    ct.add_box(0, 0.30, length * 0.47, width * 0.96, 0.10, 0.44, taper_front=0.9)
    ct.add_box(0, 0.46, length * 0.49, width * 0.66, 0.20, 0.10)
    ct.add_box(0, 0.30, -length * 0.48, width * 0.92, 0.16, 0.30)
    # Side skirts
    for sx in (-1, 1):
        ct.add_box(sx * (width * 0.49), 0.30, 0.0, 0.12, 0.12, length * 0.56)

    # GT Carbon Wing on GTR & Muscle
    if not is_police:
        wing_y = 1.26 if style == "gtr" else 1.12
        ct.add_box(0, wing_y, -length * 0.44, width * 0.98, 0.06, 0.36, taper_top=0.95)
        for sx in (-0.64, 0.64):
            ct.add_box(sx, wing_y - 0.16, -length * 0.44, 0.06, 0.32, 0.24)
            ct.add_box(sx * 1.48, wing_y, -length * 0.44, 0.05, 0.20, 0.40)

    # Exhausts
    ex_l = b.add_node("exhaust_l", (-0.54, 0.34, -length * 0.50), root)
    ex_r = b.add_node("exhaust_r", (0.54, 0.34, -length * 0.50), root)
    b.part(ex_l, "chrome").add_cylinder(0, 0, 0, 0.075, 0.075, 0.26, segs=10, axis="z")
    b.part(ex_r, "chrome").add_cylinder(0, 0, 0, 0.075, 0.075, 0.26, segs=10, axis="z")

    # Headlights & Full-width LED Taillight bar
    hl_l = b.add_node("headlight_l", (-0.68, 0.68, length * 0.48), root)
    hl_r = b.add_node("headlight_r", (0.68, 0.68, length * 0.48), root)
    b.part(hl_l, "headlight").add_box(0, 0, 0, 0.44, 0.13, 0.10)
    b.part(hl_r, "headlight").add_box(0, 0, 0, 0.44, 0.13, 0.10)
    tl = b.add_node("taillight", (0, 0.78, -length * 0.49), root)
    b.part(tl, "taillight").add_box(0, 0, 0, width * 0.86, 0.14, 0.08)

    # Police Lightbar nodes
    if is_police:
        ct.add_box(0, roof_h + 0.09, -0.15, 1.34, 0.09, 0.32)
        sl = b.add_node("siren_l", (-0.36, roof_h + 0.17, -0.15), root)
        sr = b.add_node("siren_r", (0.36, roof_h + 0.17, -0.15), root)
        b.part(sl, "siren_red").add_box(0, 0, 0, 0.56, 0.14, 0.26)
        b.part(sr, "siren_blue").add_box(0, 0, 0, 0.56, 0.14, 0.26)

    # 4 Rigged Wheel Nodes (Y = 0.40 so bottom of tire touches Y = 0.00!)
    wx = width * 0.49
    wz = length * 0.30
    add_wheel_node(b, root, "wheel_fl", -wx, 0.40, wz)
    add_wheel_node(b, root, "wheel_fr",  wx, 0.40, wz)
    add_wheel_node(b, root, "wheel_rl", -wx, 0.40, -wz)
    add_wheel_node(b, root, "wheel_rr",  wx, 0.40, -wz)

    return b.export_glb(out_path)


def build_apache_chopper(out_path):
    b = GLBBuilder("apache_chopper")
    b.add_material("body_paint", (0.21, 0.30, 0.12, 1.0), metallic=0.45, roughness=0.42)
    b.add_material("dark_metal", (0.10, 0.12, 0.14, 1.0), metallic=0.65, roughness=0.38)
    b.add_material("glass_tinted", (0.06, 0.12, 0.18, 1.0), metallic=0.85, roughness=0.08)
    b.add_material("ordnance", (0.85, 0.28, 0.10, 1.0), metallic=0.35, roughness=0.45)

    root = b.add_node("apache_root")
    body = b.add_node("body_paint", (0, 0, 0), root)
    bp = b.part(body, "body_paint")
    dm = b.part(body, "dark_metal")
    gl = b.part(body, "glass_tinted")
    ordm = b.part(body, "ordnance")

    # Tapered fuselage + armored cockpit canopy + tail boom + vertical stabilizer
    bp.add_box(0, 2.05, 0.2, 2.1, 1.65, 6.2, taper_top=0.82, taper_front=0.72)
    gl.add_box(0, 2.15, 3.6, 1.52, 1.25, 2.5, taper_top=0.65, taper_front=0.45, slope_y_front=-0.45)
    bp.add_box(0, 2.30, -5.6, 0.62, 0.72, 6.2, taper_top=0.75, taper_front=1.1)
    bp.add_box(0, 3.15, -8.5, 0.22, 2.15, 1.15, taper_front=0.75)
    bp.add_box(0, 2.40, -8.4, 2.4, 0.14, 0.62)

    # Stub wings + dual rocket pods + nose chain-gun
    dm.add_box(0, 1.85, 0.55, 6.0, 0.24, 1.22, taper_front=0.85)
    for sx in (-2.55, 2.55):
        dm.add_cylinder(sx, 1.52, 0.75, 0.34, 0.34, 1.85, segs=12, axis="z")
        ordm.add_cylinder(sx, 1.52, 1.68, 0.28, 0.28, 0.12, segs=10, axis="z")
    dm.add_cylinder(0, 1.12, 4.1, 0.10, 0.08, 1.45, segs=8, axis="z")

    # Landing skids (resting at Y = 0.0)
    for sx in (-1.25, 1.25):
        dm.add_cylinder(sx, 0.10, 0.3, 0.10, 0.10, 5.2, segs=8, axis="z")
        dm.add_box(sx * 0.85, 0.70, 1.4, 0.14, 1.2, 0.16)
        dm.add_box(sx * 0.85, 0.70, -1.0, 0.14, 1.2, 0.16)

    # Animated Main Rotor Hub
    rm = b.add_node("rotor_main", (0, 3.35, 0.2), root)
    rm_dm = b.part(rm, "dark_metal")
    rm_dm.add_cylinder(0, -0.25, 0, 0.26, 0.22, 0.65, segs=10, axis="y")
    rm_dm.add_box(0, 0.05, 0, 11.4, 0.07, 0.38)
    rm_dm.add_box(0, 0.05, 0, 0.38, 0.07, 11.4)

    # Animated Tail Rotor Hub
    rt = b.add_node("rotor_tail", (0.28, 3.35, -8.5), root)
    b.part(rt, "dark_metal").add_box(0, 0, 0, 0.06, 1.9, 0.18)
    b.part(rt, "dark_metal").add_box(0, 0, 0, 0.06, 0.18, 1.9)

    return b.export_glb(out_path)


def build_character(out_path, name, shirt_rgba, vest_rgba, pants_rgba, skin_rgba, visor_rgba):
    b = GLBBuilder(name)
    b.add_material("shirt", shirt_rgba, metallic=0.08, roughness=0.76)
    b.add_material("vest", vest_rgba, metallic=0.22, roughness=0.52)
    b.add_material("pants", pants_rgba, metallic=0.05, roughness=0.85)
    b.add_material("boots", (0.07, 0.07, 0.08, 1.0), metallic=0.15, roughness=0.65)
    b.add_material("skin", skin_rgba, metallic=0.02, roughness=0.68)
    b.add_material("visor", visor_rgba, metallic=0.82, roughness=0.15)
    b.add_material("gun", (0.10, 0.11, 0.13, 1.0), metallic=0.75, roughness=0.30)

    root = b.add_node(name + "_root")
    rig = b.add_node("rig", (0, 0, 0), root)

    # Left & Right Legs (pivoted at hip Y=0.84 so leg swing rotates naturally; boots rest at Y=0.00!)
    leg_l = b.add_node("leg_l", (-0.16, 0.84, 0), rig)
    b.part(leg_l, "pants").add_cylinder(0, -0.34, 0, 0.11, 0.13, 0.68, segs=10, axis="y")
    b.part(leg_l, "boots").add_box(0, -0.76, 0.04, 0.20, 0.16, 0.30, taper_front=0.85)

    leg_r = b.add_node("leg_r", (0.16, 0.84, 0), rig)
    b.part(leg_r, "pants").add_cylinder(0, -0.34, 0, 0.11, 0.13, 0.68, segs=10, axis="y")
    b.part(leg_r, "boots").add_box(0, -0.76, 0.04, 0.20, 0.16, 0.30, taper_front=0.85)

    # Sculpted Tactical Torso + Plate Carrier Vest + Shoulder Pads
    torso = b.add_node("torso", (0, 1.22, 0), rig)
    b.part(torso, "shirt").add_box(0, 0.0, 0, 0.54, 0.72, 0.30, taper_top=1.08)
    b.part(torso, "vest").add_box(0, 0.04, 0.01, 0.58, 0.48, 0.35, taper_top=0.96)
    b.part(torso, "boots").add_box(0, -0.32, 0, 0.56, 0.10, 0.33)  # tactical belt

    # Head + Helmet + Tactical Visor (named 'head' for headshot raycast)
    head = b.add_node("head", (0, 1.74, 0), rig)
    b.part(head, "skin").add_sphere(0, 0.0, 0, 0.19, rings=10, segs=12)
    b.part(head, "vest").add_sphere(0, 0.06, -0.01, 0.22, rings=8, segs=12)
    b.part(head, "visor").add_box(0, 0.03, 0.17, 0.30, 0.10, 0.10, taper_front=0.86)

    # Left Arm (pivoted at shoulder Y=1.46)
    arm_l = b.add_node("arm_l", (-0.38, 1.46, 0), rig)
    b.part(arm_l, "shirt").add_cylinder(0, -0.28, 0, 0.085, 0.10, 0.56, segs=8, axis="y")
    b.part(arm_l, "skin").add_sphere(0, -0.58, 0, 0.08, rings=6, segs=8)

    # Right Arm + Tactical Rifle
    arm_r = b.add_node("arm_r", (0.38, 1.46, 0), rig)
    b.part(arm_r, "shirt").add_cylinder(0, -0.28, 0, 0.085, 0.10, 0.56, segs=8, axis="y")
    b.part(arm_r, "skin").add_sphere(0, -0.58, 0, 0.08, rings=6, segs=8)
    g = b.part(arm_r, "gun")
    g.add_box(0, -0.42, 0.32, 0.08, 0.12, 0.68)
    g.add_cylinder(0, -0.40, 0.78, 0.025, 0.025, 0.34, segs=8, axis="z")

    return b.export_glb(out_path)


def build_fp_rifle(out_path):
    b = GLBBuilder("vortex47_fp")
    b.add_material("gun_body", (0.11, 0.12, 0.14, 1.0), metallic=0.78, roughness=0.28)
    b.add_material("rail_steel", (0.24, 0.27, 0.32, 1.0), metallic=0.85, roughness=0.25)
    b.add_material("grip_polymer", (0.16, 0.17, 0.19, 1.0), metallic=0.15, roughness=0.72)
    b.add_material("optic_dot", (1.0, 0.12, 0.12, 1.0), metallic=0.0, roughness=0.1, emissive=(1.0, 0.1, 0.1))

    root = b.add_node("weapon_root")
    gb = b.part(root, "gun_body")
    rs = b.part(root, "rail_steel")
    gp = b.part(root, "grip_polymer")

    # Forward is -Z in camera local space for First-Person viewmodel
    gb.add_box(0, 0.0, -0.05, 0.09, 0.12, 0.56, taper_top=0.92)
    rs.add_box(0, 0.068, -0.08, 0.055, 0.022, 0.48)  # Picatinny top rail
    rs.add_cylinder(0, 0.02, -0.48, 0.022, 0.022, 0.34, segs=10, axis="z")  # Barrel
    gb.add_cylinder(0, 0.02, -0.68, 0.036, 0.036, 0.20, segs=12, axis="z")  # Suppressor
    gp.add_box(0, -0.14, -0.06, 0.058, 0.22, 0.10)  # Magazine
    gp.add_box(0, -0.11, 0.14, 0.055, 0.15, 0.07)   # Pistol grip
    # Holographic optic frame + red dot
    rs.add_box(0, 0.11, -0.04, 0.068, 0.055, 0.09)
    dot = b.add_node("optic_dot", (0, 0.115, -0.04), root)
    b.part(dot, "optic_dot").add_sphere(0, 0, 0, 0.008, rings=6, segs=8)
    b.add_node("muzzle_point", (0, 0.02, -0.80), root)

    return b.export_glb(out_path)


def build_fuel_barrel(out_path):
    b = GLBBuilder("fuel_barrel")
    b.add_material("barrel_red", (0.82, 0.12, 0.12, 1.0), metallic=0.48, roughness=0.36)
    b.add_material("hazard_yellow", (0.95, 0.78, 0.10, 1.0), metallic=0.25, roughness=0.42)
    b.add_material("steel_cap", (0.55, 0.58, 0.62, 1.0), metallic=0.85, roughness=0.25)

    root = b.add_node("barrel_root")
    br = b.part(root, "barrel_red")
    hy = b.part(root, "hazard_yellow")
    sc = b.part(root, "steel_cap")

    br.add_cylinder(0, 0.78, 0, 0.60, 0.60, 1.56, segs=16, axis="y")
    # Raised reinforcement ribs
    for ry in (0.04, 0.52, 1.04, 1.52):
        br.add_cylinder(0, ry, 0, 0.635, 0.635, 0.07, segs=16, axis="y")
    hy.add_cylinder(0, 0.78, 0, 0.615, 0.615, 0.28, segs=16, axis="y")
    sc.add_cylinder(0.24, 1.59, 0.10, 0.08, 0.08, 0.07, segs=8, axis="y")
    return b.export_glb(out_path)


def build_street_lamp(out_path):
    b = GLBBuilder("street_lamp")
    b.add_material("pole_steel", (0.22, 0.26, 0.32, 1.0), metallic=0.72, roughness=0.38)
    b.add_material("lamp_bulb", (1.0, 0.96, 0.84, 1.0), metallic=0.05, roughness=0.15, emissive=(1.0, 0.9, 0.6))

    root = b.add_node("lamp_root")
    ps = b.part(root, "pole_steel")
    lb = b.part(root, "lamp_bulb")

    ps.add_cylinder(0, 0.35, 0, 0.34, 0.28, 0.70, segs=8, axis="y")  # concrete/steel plinth
    ps.add_cylinder(0, 5.0, 0, 0.22, 0.14, 9.0, segs=8, axis="y")   # tapered column
    ps.add_box(0.85, 9.45, 0, 1.85, 0.18, 0.22)                     # cantilever arm
    ps.add_box(1.62, 9.48, 0, 0.95, 0.22, 0.48, taper_top=0.82)     # cobra-head hood
    lb.add_box(1.62, 9.33, 0, 0.80, 0.10, 0.38)                     # LED fixture
    return b.export_glb(out_path)


def generate_all(assets_root):
    records = [
        ("rogue_player",   "characters", "models/characters/rogue_player.glb",
         build_character(os.path.join(assets_root, "models/characters/rogue_player.glb"), "rogue_player",
                         (0.08, 0.11, 0.18, 1.0), (0.96, 0.45, 0.09, 1.0), (0.12, 0.16, 0.24, 1.0), (0.88, 0.72, 0.58, 1.0), (0.20, 0.76, 0.98, 1.0))),
        ("igi_guard",      "characters", "models/characters/igi_guard.glb",
         build_character(os.path.join(assets_root, "models/characters/igi_guard.glb"), "igi_guard",
                         (0.22, 0.32, 0.12, 1.0), (0.78, 0.16, 0.16, 1.0), (0.14, 0.16, 0.18, 1.0), (0.85, 0.68, 0.54, 1.0), (0.95, 0.22, 0.22, 1.0))),
        ("swat_operator",  "characters", "models/characters/swat_operator.glb",
         build_character(os.path.join(assets_root, "models/characters/swat_operator.glb"), "swat_operator",
                         (0.10, 0.14, 0.22, 1.0), (0.18, 0.58, 0.88, 1.0), (0.08, 0.10, 0.16, 1.0), (0.12, 0.12, 0.14, 1.0), (0.25, 0.80, 1.0, 1.0))),
        ("apex_gtr",       "vehicles",   "models/vehicles/apex_gtr.glb",
         build_car(os.path.join(assets_root, "models/vehicles/apex_gtr.glb"), "apex_gtr", (0.86, 0.14, 0.14, 1.0), "gtr")),
        ("vortex_muscle",  "vehicles",   "models/vehicles/vortex_muscle.glb",
         build_car(os.path.join(assets_root, "models/vehicles/vortex_muscle.glb"), "vortex_muscle", (0.96, 0.45, 0.09, 1.0), "muscle")),
        ("metro_police",   "vehicles",   "models/vehicles/metro_police.glb",
         build_car(os.path.join(assets_root, "models/vehicles/metro_police.glb"), "metro_police", (0.12, 0.16, 0.24, 1.0), "police")),
        ("apache_chopper", "vehicles",   "models/vehicles/apache_chopper.glb",
         build_apache_chopper(os.path.join(assets_root, "models/vehicles/apache_chopper.glb"))),
        ("vortex47_fp",    "weapons",    "models/weapons/vortex47_fp.glb",
         build_fp_rifle(os.path.join(assets_root, "models/weapons/vortex47_fp.glb"))),
        ("fuel_barrel",    "props",      "models/props/fuel_barrel.glb",
         build_fuel_barrel(os.path.join(assets_root, "models/props/fuel_barrel.glb"))),
        ("street_lamp",    "props",      "models/props/street_lamp.glb",
         build_street_lamp(os.path.join(assets_root, "models/props/street_lamp.glb"))),
    ]

    manifest = {
        "schemaVersion": 1,
        "convention": {
            "units": "meters",
            "upAxis": "+Y",
            "forwardAxis": "+Z",
            "pivot": "ground_center_y0",
            "maxMobileTexPx": 1024,
        },
        "assets": {},
    }
    for aid, cat, rel_url, info in records:
        manifest["assets"][aid] = {
            "category": cat,
            "url": "assets/" + rel_url,
            "scale": 1.0,
            "tris": info["tris"],
            "bytes": info["bytes"],
            "nodes": info["nodes"],
            "license": "CC0-1.0 / Original Redline Rogues",
        }
        print(f"Built {aid:16s} -> {rel_url:38s} | {info['tris']:4d} tris | {info['bytes']:6d} bytes")

    mpath = os.path.join(assets_root, "manifest.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"Wrote manifest: {mpath} ({len(records)} GLB assets)")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "assets"
    generate_all(target)
