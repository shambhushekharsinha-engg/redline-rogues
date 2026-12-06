"""
REDLINE ROGUES v4.0 — HD 1200x660 Motorsport Telegram Bot UI Renderer (Pillow).
Upgrades Bot screens with high-DPI typography, carbon-fiber weave, radial neon
ambient lighting, volumetric car headlight beams, alloy multi-spoke wheels,
glassmorphic stat pills with specular top highlights, and crisp progress gauges.
"""
import io
import math
import os
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1200, 660

FONT_BOLD = [
    "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
    "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]

FONT_REG = [
    "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
    "/usr/share/fonts/GoogleSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def _font(size: int, bold: bool = False):
    for path in (FONT_BOLD if bold else FONT_REG):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _hex_rgb(h: str, default=(225, 29, 72)):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def _make_hd_backdrop(accent=(225, 29, 72), top_col=(8, 12, 24), bot_col=(18, 28, 48)) -> Image.Image:
    base = Image.new("RGBA", (W, H), top_col + (255,))
    draw = ImageDraw.Draw(base)

    # Vertical deep-night gradient
    for y in range(H):
        t = y / H
        r = int(top_col[0] * (1 - t) + bot_col[0] * t)
        g = int(top_col[1] * (1 - t) + bot_col[1] * t)
        b = int(top_col[2] * (1 - t) + bot_col[2] * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # Carbon-fiber diagonal speed bands
    stripe = (min(255, top_col[0] + 15), min(255, top_col[1] + 22), min(255, top_col[2] + 36), 140)
    for x in range(-280, W + 280, 96):
        draw.polygon([(x, H), (x + 34, H), (x + 250, 0), (x + 216, 0)], fill=stripe)

    # Radial ambient neon glow orbs (blurred for cinematic depth)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-120, -100, 480, 380], fill=accent + (52,))
    gd.ellipse([W - 460, H - 360, W + 120, H + 100], fill=(56, 189, 248, 42))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=48))
    base = Image.alpha_composite(base, glow)
    draw = ImageDraw.Draw(base)

    # Lit city skyline silhouette along bottom
    skyline = [
        (0, 585), (70, 585), (70, 515), (140, 515), (140, 560), (210, 560), (210, 495), (295, 495),
        (295, 550), (400, 550), (400, 505), (495, 505), (495, 570), (720, 570), (720, 500),
        (810, 500), (810, 545), (930, 545), (930, 480), (1035, 480), (1035, 555), (1200, 555), (1200, 660), (0, 660)
    ]
    draw.polygon(skyline, fill=(7, 11, 20, 225))
    # Tiny golden city window lights on skyline towers
    for bx, by in [(82, 528), (104, 542), (226, 512), (254, 526), (420, 522), (740, 516), (950, 498), (985, 518)]:
        draw.rectangle([bx, by, bx + 10, by + 6], fill=(251, 191, 36, 190))

    # Top glowing motorsport trim & sleek glass frame
    draw.rectangle([0, 0, W, 10], fill=accent + (255,))
    draw.rounded_rectangle([24, 26, W - 24, H - 24], radius=24, outline=(71, 85, 105, 190), width=3)
    draw.line([(48, 27), (W - 48, 27)], fill=(255, 255, 255, 60), width=2)
    return base


def _draw_header(draw: ImageDraw.ImageDraw, badge: str, title: str, right_tag: str = "", accent=(225, 29, 72)):
    f_badge = _font(23, bold=True)
    f_title = _font(36, bold=True)
    f_tag = _font(21, bold=True)

    draw.rounded_rectangle([50, 50, 315, 98], radius=12, fill=accent + (255,))
    draw.text((68, 60), badge[:18], font=f_badge, fill=(255, 255, 255, 255))
    draw.text((334, 56), title[:30], font=_font(33, bold=True), fill=(248, 250, 252, 255))
    if right_tag:
        draw.rounded_rectangle([W - 295, 50, W - 50, 98], radius=12, fill=(24, 34, 52, 235), outline=(100, 116, 139, 180), width=2)
        draw.text((W - 274, 61), right_tag[:17], font=f_tag, fill=(251, 191, 36, 255))
    draw.line([(50, 118), (W - 50, 118)], fill=(71, 85, 105, 160), width=2)


def _draw_pill(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, label: str, val: str, accent=(56, 189, 248)):
    f_lbl = _font(17, bold=True)
    f_val = _font(30, bold=True)
    draw.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=(18, 27, 44, 230), outline=(71, 85, 105, 160), width=2)
    draw.line([(x + 14, y + 2), (x + w - 14, y + 2)], fill=(255, 255, 255, 50), width=2)
    draw.rounded_rectangle([x + 3, y + 12, x + 11, y + h - 12], radius=4, fill=accent + (255,))
    draw.text((x + 24, y + 10), label, font=f_lbl, fill=(148, 163, 184, 255))
    draw.text((x + 24, y + 34), val, font=f_val, fill=(248, 250, 252, 255))


def _draw_bar(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, pct: float, fill=(245, 158, 11)):
    pct = max(0.0, min(1.0, pct))
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=(26, 36, 56, 230), outline=(51, 65, 85, 150), width=1)
    if pct > 0.02:
        fw = max(h, int(w * pct))
        draw.rounded_rectangle([x, y, x + fw, y + h], radius=h // 2, fill=fill + (255,))
        draw.line([(x + h // 2, y + 3), (x + fw - h // 2, y + 3)], fill=(255, 255, 255, 110), width=2)


def _draw_hd_car(img: Image.Image, cx: int, cy: int, color_hex: str, model_type: str = "coupe") -> Image.Image:
    col = _hex_rgb(color_hex)
    dark = (max(0, col[0] - 60), max(0, col[1] - 60), max(0, col[2] - 60))
    lite = (min(255, col[0] + 65), min(255, col[1] + 65), min(255, col[2] + 65))

    # Volumetric headlight cone + underglow reflection
    fx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    fd.polygon([(cx - 190, cy + 12), (cx - 410, cy - 35), (cx - 410, cy + 80), (cx - 190, cy + 32)], fill=(254, 240, 138, 42))
    fd.ellipse([cx - 210, cy + 52, cx + 210, cy + 92], fill=col + (70,))
    fx = fx.filter(ImageFilter.GaussianBlur(radius=14))
    img = Image.alpha_composite(img, fx)
    d = ImageDraw.Draw(img)

    # Turntable halo ring
    d.ellipse([cx - 205, cy + 54, cx + 205, cy + 90], fill=(10, 16, 28, 220), outline=col + (240,), width=3)

    if model_type == "suv":
        body = [(cx - 180, cy + 52), (cx - 172, cy - 10), (cx - 110, cy - 18), (cx - 72, cy - 80),
                (cx + 128, cy - 80), (cx + 168, cy - 14), (cx + 184, cy + 52)]
        win = [(cx - 64, cy - 68), (cx + 116, cy - 68), (cx + 140, cy - 20), (cx - 90, cy - 20)]
    elif model_type == "hypercar":
        body = [(cx - 208, cy + 52), (cx - 196, cy + 4), (cx - 84, cy - 44), (cx + 58, cy - 46),
                (cx + 162, cy - 8), (cx + 198, cy - 30), (cx + 204, cy + 52)]
        win = [(cx - 70, cy - 34), (cx + 50, cy - 35), (cx + 104, cy - 10), (cx - 110, cy - 8)]
    else:
        body = [(cx - 192, cy + 52), (cx - 184, cy + 2), (cx - 88, cy - 22), (cx - 32, cy - 68),
                (cx + 84, cy - 64), (cx + 148, cy - 18), (cx + 190, cy - 24), (cx + 190, cy + 52)]
        win = [(cx - 26, cy - 56), (cx + 76, cy - 54), (cx + 118, cy - 20), (cx - 64, cy - 20)]

    d.polygon(body, fill=col + (255,), outline=(241, 245, 249, 220))
    d.polygon(win, fill=(38, 152, 220, 240), outline=(186, 230, 253, 210))
    # Specular metallic body stripe
    d.line([(cx - 174, cy + 16), (cx + 174, cy + 16)], fill=lite + (180,), width=4)
    d.line([(cx - 176, cy + 28), (cx + 176, cy + 28)], fill=dark + (255,), width=7)
    # Headlight & LED tail bar
    d.rounded_rectangle([cx - 196, cy + 8, cx - 170, cy + 24], radius=4, fill=(254, 249, 195, 255))
    d.rounded_rectangle([cx + 168, cy + 4, cx + 194, cy + 20], radius=4, fill=(255, 30, 66, 255))

    # Multi-spoke alloy wheels + red brake caliper
    for wx in (cx - 110, cx + 110):
        d.ellipse([wx - 36, cy + 18, wx + 36, cy + 88], fill=(12, 18, 30, 255), outline=(226, 232, 240, 255), width=5)
        d.ellipse([wx - 22, cy + 32, wx + 22, cy + 74], fill=(30, 41, 59, 255), outline=(148, 163, 184, 255), width=2)
        for deg in range(0, 360, 72):
            rad = math.radians(deg)
            d.line([(wx, cy + 53), (wx + int(math.cos(rad) * 20), cy + 53 + int(math.sin(rad) * 20))], fill=(226, 232, 240, 255), width=3)
        d.ellipse([wx - 7, cy + 46, wx + 7, cy + 60], fill=(239, 68, 68, 255))
    return img


def _to_png_bytes(img: Image.Image) -> io.BytesIO:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf


# ======================== 8 HD RENDERERS ========================
def render_home_card(
    bundle: Dict[str, Any], stage_id: int, next_part: Dict[str, Any], done_cnt: int, total_cnt: int, mutator: Dict[str, Any], role: str = "user", chapter_id: int = 1
) -> io.BytesIO:
    u = bundle["user"]
    accent = (245, 158, 11) if role == "sudo" else ((56, 189, 248) if role == "admin" else (225, 29, 72))
    img = _make_hd_backdrop(accent=accent)
    d = ImageDraw.Draw(img)

    role_tag = "OWNER / SUDO" if role == "sudo" else ("ADMIN MOD" if role == "admin" else f"STREAK DAY {u['login_streak']}")
    _draw_header(d, "REDLINE ROGUES", f"{u['runner_name']} • {u['home_city']}", role_tag, accent=accent)

    pills = [
        ("GOLD COINS", str(u["coins"]), (245, 158, 11)),
        ("ALLOY SCRAP", str(u["scrap"]), (148, 163, 184)),
        ("NITRO CORES", str(u["nitro_cores"]), (56, 189, 248)),
        ("CIPHER KEYS", str(u["cipher_keys"]), (16, 185, 129)),
        ("SYNDICATE CHIPS", str(u["syndicate_chips"]), (225, 29, 72)),
        ("BLUEPRINTS", str(u["blueprints"]), (168, 85, 247)),
    ]
    for idx, (lbl, val, col) in enumerate(pills):
        px = 52 + (idx % 3) * 372
        py = 140 + (idx // 3) * 96
        _draw_pill(d, px, py, 352, 82, lbl, val, col)

    # Next Mission Progress Glass Panel
    d.rounded_rectangle([52, 348, W - 52, 532], radius=18, fill=(16, 24, 40, 235), outline=(71, 85, 105, 180), width=2)
    f_sub = _font(20, bold=True)
    f_big = _font(32, bold=True)
    f_sm = _font(20, bold=False)

    mode_str = "BOT + WEB HYBRID" if next_part["play_mode"] == "HYBRID" else f"3D BROWSER ({next_part['web_mode'].upper()})"
    sec_tag = "  |  SECURITY LOCK!" if u.get("captcha_required") else "  |  VERIFIED"
    d.text((76, 366), f"CHAPTER {chapter_id}/50 • STAGE {stage_id}  •  {done_cnt}/{total_cnt} PARTS  •  REP: {u['rep_points']}{sec_tag}", font=f_sub, fill=(251, 191, 36, 255))
    d.text((76, 404), f"NEXT: Part {next_part['part_id']} — {next_part['title'][:38]}", font=f_big, fill=(248, 250, 252, 255))
    d.text((76, 452), f"{next_part['act_title']}   [{mode_str}]", font=f_sm, fill=(148, 163, 184, 255))
    _draw_bar(d, 76, 492, W - 152, 20, done_cnt / max(1, total_cnt), fill=accent)

    # Daily Mutator Strip
    d.rounded_rectangle([52, 554, W - 52, 612], radius=14, fill=(52, 32, 10, 235), outline=(217, 119, 6, 220), width=2)
    d.text((76, 571), f"DAILY MUTATOR: {mutator['name'].upper()} — {mutator['desc'][:62]}", font=f_sub, fill=(254, 240, 138, 255))
    return _to_png_bytes(img)


def render_profile_card(bundle: Dict[str, Any], car_spec: Dict[str, Any], weapon_spec: Dict[str, Any], role: str = "user") -> io.BytesIO:
    u = bundle["user"]
    img = _make_hd_backdrop(accent=(56, 189, 248))
    img = _draw_hd_car(img, 300, 315, u.get("car_color", "#e11d48"), car_spec.get("model_type", "coupe"))
    d = ImageDraw.Draw(img)
    _draw_header(d, "RUNNER LICENSE", u["runner_name"], f"ROLE: {role.upper()}", accent=(56, 189, 248))

    f_b = _font(26, bold=True)
    f_s = _font(20, bold=False)
    d.text((74, 442), f"CAR: {car_spec['name']}", font=f_b, fill=(248, 250, 252, 255))
    d.text((74, 480), f"WEAPON: {weapon_spec['name']}", font=f_s, fill=(56, 189, 248, 255))
    d.text((74, 514), f"CITY HUB: {u['home_city']}", font=f_s, fill=(148, 163, 184, 255))
    d.text((74, 548), f"CODE: {u.get('referral_code', 'N/A')}  •  STREAK: {u['login_streak']}d", font=f_s, fill=(251, 191, 36, 255))

    total_done = len(bundle["completed_parts"])
    stats = [
        ("TOTAL REP", str(u["rep_points"]), (245, 158, 11)),
        ("50-CH SAGA PARTS", f"{total_done} / 10,105 Parts", (16, 185, 129)),
        ("SECURITY RISK SCORE", f"{u.get('risk_score', 0)} (Clean)" if u.get("risk_score", 0) < 30 else f"{u.get('risk_score', 0)} (Check)", (56, 189, 248)),
        ("CREW INVITES", f"{bundle['referrals']['verified_active']} Verified / {bundle['referrals']['total_invited']} Total", (168, 85, 247)),
    ]
    for i, (k, v, c) in enumerate(stats):
        _draw_pill(d, 615, 150 + i * 112, 530, 94, k, v, c)
    return _to_png_bytes(img)


def render_garage_card(bundle: Dict[str, Any], car_spec: Dict[str, Any], weapon_spec: Dict[str, Any]) -> io.BytesIO:
    u = bundle["user"]
    g = bundle["garage"]
    img = _make_hd_backdrop(accent=(245, 158, 11))
    img = _draw_hd_car(img, 315, 330, u.get("car_color", "#e11d48"), car_spec.get("model_type", "coupe"))
    d = ImageDraw.Draw(img)
    _draw_header(d, "HARBOR GARAGE", car_spec["name"], f"COINS: {u['coins']}", accent=(245, 158, 11))

    f_b = _font(23, bold=True)
    f_s = _font(19, bold=False)
    d.text((66, 462), f"CLASS: {car_spec['class'].upper()}", font=f_b, fill=(251, 191, 36, 255))
    d.text((66, 498), f"ARMORY: {weapon_spec['name']}", font=f_s, fill=(226, 232, 240, 255))
    d.text((66, 532), f"CARS: {len(g.get('unlocked_cars', []))} / 20   •   GUNS: {len(g.get('unlocked_weapons', []))} / 15   •   PWR: {sum(int(g.get(k,1)) for k in ('engine_lv','nitro_lv','armor_lv','tires_lv','scope_lv'))}/250", font=f_s, fill=(148, 163, 184, 255))

    bars = [
        ("ENGINE", g["engine_lv"], (225, 29, 72)),
        ("NITRO", g["nitro_lv"], (56, 189, 248)),
        ("ARMOR", g["armor_lv"], (16, 185, 129)),
        ("TIRES", g["tires_lv"], (245, 158, 11)),
        ("SCOPE", g["scope_lv"], (168, 85, 247)),
    ]
    for i, (lbl, lv, col) in enumerate(bars):
        by = 152 + i * 88
        d.text((615, by), f"{lbl}   LV.{lv} / 50", font=f_b, fill=(248, 250, 252, 255))
        _draw_bar(d, 615, by + 36, 525, 24, lv / 50.0, fill=col)
    return _to_png_bytes(img)


def render_mission_card(stage_id: int, part: Dict[str, Any], chapter_id: int = 1) -> io.BytesIO:
    is_hybrid = part["play_mode"] == "HYBRID"
    accent = (56, 189, 248) if is_hybrid else (225, 29, 72)
    img = _make_hd_backdrop(accent=accent)
    d = ImageDraw.Draw(img)
    tag = "BOT + WEB HYBRID" if is_hybrid else f"3D {part['web_mode'].upper()}"
    _draw_header(d, f"CH.{chapter_id} S{stage_id} • P{part['part_id']}", part["title"], tag, accent=accent)

    f_act = _font(22, bold=True)
    f_spk = _font(28, bold=True)
    f_dlg = _font(24, bold=False)

    d.text((60, 146), (part.get("act_title") or f"ACT {part.get('act', 1)}").upper(), font=f_act, fill=(251, 191, 36, 255))
    d.rounded_rectangle([58, 190, W - 58, 476], radius=20, fill=(16, 24, 40, 235), outline=accent + (255,), width=3)
    d.text((88, 214), f"RADIO COMMS // {part['speaker'].upper()}", font=f_spk, fill=accent + (255,))

    words = part["dialogue"].split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= 62:
            cur = (cur + " " + w).strip()
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    for idx, line in enumerate(lines[:5]):
        d.text((88, 266 + idx * 36), line, font=f_dlg, fill=(241, 245, 249, 255))

    rew = part.get("rewards", {})
    rew_str = "   |   ".join(f"+{v} {k.upper()}" for k, v in rew.items() if v)
    d.rounded_rectangle([58, 504, W - 58, 594], radius=14, fill=(22, 34, 52, 235), outline=(71, 85, 105, 180), width=2)
    d.text((88, 535), f"MISSION LOOT:   {rew_str}", font=_font(23, bold=True), fill=(254, 240, 138, 255))
    return _to_png_bytes(img)


def render_leaderboard_card(lb_data: Dict[str, List[Dict[str, Any]]]) -> io.BytesIO:
    img = _make_hd_backdrop(accent=(245, 158, 11))
    d = ImageDraw.Draw(img)
    _draw_header(d, "GLOBAL RANKS", "Top Runners & Virtual Cities", "LIVE SEASON", accent=(245, 158, 11))

    f_h = _font(23, bold=True)
    f_r = _font(22, bold=False)
    d.text((62, 146), "TOP RUNNERS (BY REP)", font=f_h, fill=(251, 191, 36, 255))
    d.text((642, 146), "TOP VIRTUAL CITIES (AVG REP)", font=f_h, fill=(56, 189, 248, 255))

    for idx, p in enumerate(lb_data.get("players", [])[:6]):
        y = 194 + idx * 66
        d.rounded_rectangle([58, y, 606, y + 54], radius=12, fill=(20, 30, 48, 230), outline=(51, 65, 85, 140), width=1)
        d.text((78, y + 13), f"#{idx+1}  {p['runner_name'][:17]}", font=f_r, fill=(248, 250, 252, 255))
        d.text((430, y + 13), f"{p['rep_points']} Rep", font=f_h, fill=(251, 191, 36, 255))

    for idx, c in enumerate(lb_data.get("cities", [])[:6]):
        y = 194 + idx * 66
        d.rounded_rectangle([640, y, W - 58, y + 54], radius=12, fill=(20, 30, 48, 230), outline=(51, 65, 85, 140), width=1)
        d.text((660, y + 13), f"#{idx+1}  {c['home_city'][:17]}", font=f_r, fill=(248, 250, 252, 255))
        d.text((960, y + 13), f"{c['avg_rep']} Avg", font=f_h, fill=(56, 189, 248, 255))
    return _to_png_bytes(img)


def render_daily_card(streak: int, streak_table: List[Dict[str, Any]]) -> io.BytesIO:
    img = _make_hd_backdrop(accent=(16, 185, 129))
    d = ImageDraw.Draw(img)
    _draw_header(d, "DAILY CHECK-IN", "7-Day Street Hustle Streak", f"DAY {streak} / 7", accent=(16, 185, 129))

    f_d = _font(24, bold=True)
    f_l = _font(18, bold=False)
    for i, item in enumerate(streak_table[:7]):
        col = i % 4
        row = i // 4
        x = 58 + col * 276 if row == 0 else 58 + col * 368
        y = 160 + row * 220
        w = 256 if row == 0 else 348
        done = item["day"] <= streak
        nxt = item["day"] == (streak % 7) + 1
        bg = (12, 54, 42, 235) if done else ((58, 36, 12, 235) if nxt else (20, 29, 46, 230))
        out = (16, 185, 129, 255) if done else ((245, 158, 11, 255) if nxt else (51, 65, 85, 180))
        d.rounded_rectangle([x, y, x + w, y + 190], radius=16, fill=bg, outline=out, width=3)
        d.text((x + 20, y + 20), f"DAY {item['day']}" + (" [OK]" if done else (" [NEXT]" if nxt else "")), font=f_d, fill=(248, 250, 252, 255))
        for j, pt in enumerate(item["label"].split(" + ")[:3]):
            d.text((x + 20, y + 70 + j * 32), pt[:26], font=f_l, fill=(254, 240, 138, 255))
    return _to_png_bytes(img)


def render_crate_card(keys_count: int, last_drop: Optional[str] = None) -> io.BytesIO:
    img = _make_hd_backdrop(accent=(168, 85, 247))
    d = ImageDraw.Draw(img)
    _draw_header(d, "CONTRABAND", "Harbor Vault Crate & Odds", f"KEYS: {keys_count}", accent=(168, 85, 247))

    f_b = _font(23, bold=True)
    odds = [
        ("450 Gold Coins", 0.40, (245, 158, 11)),
        ("5 Alloy Scrap + 150 Coins", 0.25, (148, 163, 184)),
        ("2 Nitro Cores + 200 Coins", 0.18, (56, 189, 248)),
        ("2 Syndicate Chips", 0.12, (225, 29, 72)),
        ("1 Rare Blueprint + 500 Coins", 0.05, (168, 85, 247)),
    ]
    for i, (lbl, prob, col) in enumerate(odds):
        y = 152 + i * 74
        d.text((64, y), f"{lbl}  —  {int(prob*100)}%", font=f_b, fill=(248, 250, 252, 255))
        _draw_bar(d, 64, y + 36, W - 128, 18, prob, fill=col)

    banner_txt = f"LAST DROP: {last_drop}" if last_drop else "Cost: 1 Cipher Key  •  Disclosed Fair Drop Rates"
    d.rounded_rectangle([58, 540, W - 58, 608], radius=14, fill=(38, 20, 62, 235), outline=(168, 85, 247, 255), width=2)
    d.text((84, 560), banner_txt[:66], font=f_b, fill=(243, 232, 255, 255))
    return _to_png_bytes(img)


def render_staff_panel_card(stats: Dict[str, Any], role: str) -> io.BytesIO:
    accent = (245, 158, 11) if role == "sudo" else (56, 189, 248)
    img = _make_hd_backdrop(accent=accent)
    d = ImageDraw.Draw(img)
    title = "SUDO OWNER CONSOLE" if role == "sudo" else "ADMIN MOD CONSOLE"
    _draw_header(d, role.upper(), title, "LIVE TELEMETRY", accent=accent)

    pills = [
        ("TOTAL PLAYERS", str(stats["total_users"]), (56, 189, 248)),
        ("ACTIVE 24H (DAU)", str(stats["dau_24h"]), (16, 185, 129)),
        ("PARTS CLEARED", str(stats["total_parts_cleared"]), (245, 158, 11)),
        ("TOTAL COINS", str(stats["total_coins"]), (251, 191, 36)),
        ("BLUEPRINTS / CHIPS", f"{stats['total_blueprints']} / {stats['total_chips']}", (168, 85, 247)),
        ("BANNED ACCOUNTS", str(stats["banned_users"]), (225, 29, 72)),
    ]
    for idx, (lbl, val, col) in enumerate(pills):
        px = 52 + (idx % 3) * 372
        py = 152 + (idx // 3) * 112
        _draw_pill(d, px, py, 352, 92, lbl, val, col)

    flags_line = (
        f"ADS: {'ON' if stats['ads_enabled'] else 'OFF'}   |   "
        f"WEB SHOP: {'ON' if stats['shop_enabled'] else 'OFF'}   |   "
        f"MAINTENANCE: {'ON' if stats['maintenance_mode'] else 'OFF'}"
    )
    d.rounded_rectangle([52, 412, W - 52, 500], radius=16, fill=(20, 30, 48, 235), outline=accent + (255,), width=3)
    d.text((84, 441), flags_line, font=_font(26, bold=True), fill=(254, 240, 138, 255))

    perm_note = (
        "FULL RIGHTS: Admins • Ads/Shop/Maint • Anti-Bot Force CAPTCHA • Grant/Deduct • Ban • Broadcast • Export DB"
        if role == "sudo"
        else "PARTIAL RIGHTS: Inspect Users • Capped Gifts (<=1000 Coins) • Warn • Mute • Audit Log"
    )
    d.text((62, 548), perm_note[:108], font=_font(18, bold=True), fill=(148, 163, 184, 255))
    return _to_png_bytes(img)
