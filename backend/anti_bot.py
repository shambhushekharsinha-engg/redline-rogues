"""
REDLINE ROGUES v4.0 — Anti-Autoscript, Visual CAPTCHA & Run Telemetry Guard.

Defends both the 3D Browser game and Telegram Bot against:
  1. Auto-clickers & headless JS farm scripts (via signed single-use run tokens,
     minimum physical clear-time bounds, and human input timing entropy analysis).
  2. Telegram text-scraping macro bots (via distorted, rotated, noisy Pillow
     Visual Tactical CAPTCHA PNGs with 90-second expiry and shuffled choices).
"""
import base64
import hashlib
import hmac
import io
import math
import os
import random
import secrets
import statistics
import time
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SAFE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # No ambiguous 0/O/1/I

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
    "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def _load_font(size: int):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _hmac_secret() -> bytes:
    from auth import _secret  # single shared signing key (see auth._secret)
    return _secret()


# ---------------- 1. Signed Single-Use 3D Run Token ----------------
def issue_run_token(user_id: str, stage_id: int, part_id: int, web_mode: str) -> Dict[str, Any]:
    nonce = secrets.token_hex(12)
    seed = secrets.randbelow(900_000) + 100_000
    issued_at = int(time.time())
    payload = f"{nonce}|{user_id}|{stage_id}|{part_id}|{web_mode}|{seed}|{issued_at}"
    sig = hmac.new(_hmac_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return {
        "run_token": f"{payload}|{sig}",
        "nonce": nonce,
        "seed": seed,
        "issued_at": issued_at,
    }


def verify_run_token(
    run_token: str,
    expected_user_id: str,
    stage_id: int,
    part_id: int,
    expected_web_mode: Optional[str] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    try:
        parts = run_token.split("|")
        if len(parts) != 8:
            return False, "Malformed run token", None
        nonce, uid, st_s, pid_s, wmode, seed_s, ts_s, sig = parts
        payload = "|".join(parts[:7])
        calc = hmac.new(_hmac_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(calc, sig):
            return False, "Invalid run token signature", None
        if uid != expected_user_id:
            return False, "Run token belongs to another account", None
        if int(st_s) != stage_id or int(pid_s) != part_id:
            return False, "Run token does not match stage/part", None
        if expected_web_mode is not None and wmode != expected_web_mode:
            return False, "Run token does not match mission mode", None
        age = time.time() - int(ts_s)
        if age < -30:
            return False, "Run token timestamp invalid", None
        if age > 900:
            return False, "Run token expired (>15m)", {
                "nonce": nonce,
                "web_mode": wmode,
                "seed": int(seed_s),
                "elapsed_server_sec": age,
                "expired": True,
            }
        return True, "ok", {"nonce": nonce, "web_mode": wmode, "seed": int(seed_s), "elapsed_server_sec": max(0.0, age)}
    except Exception:
        return False, "Corrupted run token", None


# ---------------- 2. Anti-Autoscript Telemetry Audit ----------------
def audit_run_telemetry(
    web_mode: str,
    mission_config: Dict[str, Any],
    elapsed_server_sec: float,
    telemetry: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Scores a submitted 3D run for automation/tampering.
    Returns: {"ok": bool, "risk_delta": int, "reasons": list[str]}
    """
    reasons: List[str] = []
    risk = 0

    # A. Physical minimum clear-time bound
    if web_mode in ("race", "boss_race"):
        dist = float(mission_config.get("distance", 1600))
        # Even a maxed Spectre Hypercar with full Nitro cannot exceed ~135 m/s average
        min_phys_sec = max(8.0, dist / 145.0)
        if elapsed_server_sec < min_phys_sec:
            reasons.append(f"speed_hack:{elapsed_server_sec:.1f}s<{min_phys_sec:.1f}s")
            risk += 45
    elif web_mode in ("sniper", "gunner"):
        targets = int(mission_config.get("targets", 6))
        min_phys_sec = max(3.5, targets * 0.45)
        if elapsed_server_sec < min_phys_sec:
            reasons.append(f"instant_aimbot:{elapsed_server_sec:.1f}s<{min_phys_sec:.1f}s")
            risk += 45

    if not telemetry:
        return {"ok": risk < 40, "risk_delta": risk + 5, "reasons": reasons}

    # B. Minimum human interaction check
    input_count = int(telemetry.get("input_count", 0))
    if input_count < 3:
        reasons.append(f"zero_input_bot:{input_count}")
        risk += 35

    # C. Timing interval entropy check (detects fixed-interval auto-clickers like 100ms, 100ms, 100ms)
    intervals = telemetry.get("input_intervals_ms") or []
    clean_intervals = [float(x) for x in intervals if isinstance(x, (int, float)) and 15 <= x <= 4000]
    if len(clean_intervals) >= 6:
        stdev = statistics.pstdev(clean_intervals)
        if stdev < 6.5:
            reasons.append(f"robotic_constant_interval_stdev:{stdev:.2f}ms")
            risk += 40
        mean_ms = statistics.mean(clean_intervals)
        if mean_ms < 42.0:
            reasons.append(f"inhuman_cps_mean:{mean_ms:.1f}ms")
            risk += 35

    # D. Client vs Server clock tampering check
    client_sec = float(telemetry.get("client_elapsed_sec", elapsed_server_sec))
    if abs(client_sec - elapsed_server_sec) > max(18.0, elapsed_server_sec * 0.45):
        reasons.append(f"clock_skew:client={client_sec:.1f}s,srv={elapsed_server_sec:.1f}s")
        risk += 25

    return {"ok": risk < 40, "risk_delta": risk, "reasons": reasons}


# ---------------- 3. Distorted Visual Tactical CAPTCHA (Pillow) ----------------
def _mutate_decoy(code: str) -> str:
    """Creates plausible visual decoys differing by 1-2 characters to defeat blind guessing."""
    chars = list(code)
    idx = random.randrange(len(chars))
    repl = random.choice([c for c in SAFE_ALPHABET if c != chars[idx]])
    chars[idx] = repl
    if random.random() > 0.45:
        idx2 = random.randrange(len(chars))
        chars[idx2] = random.choice([c for c in SAFE_ALPHABET if c != chars[idx2]])
    return "".join(chars)


def generate_visual_captcha(difficulty: int = 2) -> Dict[str, Any]:
    """
    Generates a high-contrast distorted motorsport 'Security Plate' CAPTCHA image.
    - Rotated individual glyphs with varying baseline jitter & colors
    - Crossing curved interference arcs + background grid + noise speckles
    - Returns PNG bytes, base64 data URI (for Web), answer, and 4 shuffled options (for Bot/Mobile).
    """
    length = 5 if difficulty >= 2 else 4
    code = "".join(secrets.choice(SAFE_ALPHABET) for _ in range(length))

    # Build 4 unique shuffled choices for rapid tap verification inside Telegram/Mobile
    choices = {code}
    while len(choices) < 4:
        choices.add(_mutate_decoy(code))
    options = list(choices)
    random.shuffle(options)

    W, H = 560, 220
    img = Image.new("RGB", (W, H), (11, 16, 28))
    draw = ImageDraw.Draw(img)

    # Background metallic diagonal pattern
    for x in range(-120, W + 120, 26):
        draw.line([(x, 0), (x + 110, H)], fill=(20, 30, 48), width=2)
    for y in range(0, H, 24):
        draw.line([(0, y), (W, y)], fill=(17, 25, 40), width=1)

    # Top security bar
    draw.rectangle([0, 0, W, 38], fill=(153, 27, 27))
    f_hdr = _load_font(16)
    draw.text((18, 10), "SYNDICATE SECURITY CHECK  •  HUMAN VERIFICATION", font=f_hdr, fill=(254, 240, 138))

    # Random colored distraction ellipses behind text
    distract_cols = [(30, 58, 138), (88, 28, 135), (120, 53, 15), (15, 118, 110)]
    for _ in range(8 + difficulty * 3):
        cx, cy = random.randint(20, W - 20), random.randint(52, H - 20)
        rx, ry = random.randint(12, 34), random.randint(10, 26)
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=random.choice(distract_cols), width=2)

    # Render each character on its own transparent layer, rotate & jitter
    glyph_colors = [(251, 191, 36), (56, 189, 248), (248, 250, 252), (52, 211, 153), (251, 113, 133)]
    f_char = _load_font(62)
    step_x = (W - 100) // length
    for idx, ch in enumerate(code):
        tile = Image.new("RGBA", (96, 104), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        col = glyph_colors[(idx + random.randint(0, 4)) % len(glyph_colors)]
        # Shadow + glyph
        td.text((22, 16), ch, font=f_char, fill=(0, 0, 0, 200))
        td.text((19, 13), ch, font=f_char, fill=col + (255,))
        angle = random.uniform(-24, 24)
        rot = tile.rotate(angle, resample=Image.BICUBIC, expand=True)
        px = 42 + idx * step_x + random.randint(-8, 8)
        py = 62 + random.randint(-12, 16)
        img.paste(rot, (px, py), rot)

    # Sine-wave interference arcs across the characters (defeats OCR segmentation)
    draw = ImageDraw.Draw(img)
    for k in range(3 + difficulty):
        amp = random.uniform(8, 20)
        freq = random.uniform(0.018, 0.036)
        phase = random.uniform(0, math.tau)
        base_y = random.randint(72, H - 36)
        pts = [(x, int(base_y + math.sin(x * freq + phase) * amp)) for x in range(18, W - 18, 6)]
        line_col = random.choice([(225, 29, 72), (56, 189, 248), (245, 158, 11), (148, 163, 184)])
        draw.line(pts, fill=line_col, width=random.choice([2, 3]))

    # Salt & pepper noise dots
    for _ in range(280 + difficulty * 90):
        nx, ny = random.randint(0, W - 1), random.randint(40, H - 1)
        draw.point((nx, ny), fill=random.choice([(248, 250, 252), (245, 158, 11), (56, 189, 248), (15, 23, 42)]))

    draw.rectangle([2, 2, W - 3, H - 3], outline=(245, 158, 11), width=3)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()
    b64_uri = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")

    return {
        "challenge_id": secrets.token_hex(8),
        "answer": code,
        "options": options,
        "png_bytes": png_bytes,
        "image_data_uri": b64_uri,
        "expires_in_sec": 90,
        "prompt": "Read the 5-character Security Plate to prove you're human (no auto-scripts!).",
    }
