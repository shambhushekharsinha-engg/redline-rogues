import os
import random
import re
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from anti_bot import audit_run_telemetry, generate_visual_captcha, issue_run_token, verify_run_token
from auth import (
    create_token,
    generate_transfer_code,
    hash_password,
    verify_password,
    verify_telegram_init_data,
    verify_token,
)
from campaign_loader import CampaignStore
from coop_ws import SquadRoomManager
from database import Database

load_dotenv()

app = FastAPI(title="Redline Rogues v4.0 API", version="4.0.0")

cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = Database()
campaign = CampaignStore()
squads = SquadRoomManager()

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
SHARED_DIR = Path(__file__).resolve().parent.parent / "shared"


# ---------------- Schemas ----------------
class RegisterReq(BaseModel):
    email: str
    password: str
    runner_name: str
    home_city: str = "Mumbai, IN"
    referral_code: Optional[str] = None


class LoginReq(BaseModel):
    email: str
    password: str


class TelegramAuthReq(BaseModel):
    init_data: str


class MagicLinkConsumeReq(BaseModel):
    token: str


class TransferRedeemReq(BaseModel):
    code: str
    email: Optional[str] = None
    password: Optional[str] = None


class StartRunReq(BaseModel):
    stage_id: int = 1
    part_id: int


class CompletePartReq(BaseModel):
    chapter_id: int = 1
    stage_id: int = 1
    part_id: int
    choice_id: Optional[str] = None
    score: int = 0
    completed_via: str = "web"
    run_token: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = None


class CaptchaVerifyReq(BaseModel):
    challenge_id: str
    answer: str


class UpgradeReq(BaseModel):
    stat: str


class CarActionReq(BaseModel):
    car_id: str
    action: str = "unlock"


class WeaponActionReq(BaseModel):
    weapon_id: str
    action: str = "unlock"


class ReferralBindReq(BaseModel):
    referral_code: str


class ReferralClaimReq(BaseModel):
    tier: int


class ProfileUpdateReq(BaseModel):
    runner_name: Optional[str] = None
    home_city: Optional[str] = None
    car_color: Optional[str] = None


class CompleteOpReq(BaseModel):
    op_id: str
    score: int = 0
    telemetry: Optional[Dict[str, Any]] = None


def get_current_user_id(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    payload = verify_token(authorization.split(" ", 1)[1])
    if not payload or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return str(payload["sub"])


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "game": "REDLINE ROGUES",
        "version": "4.0.0",
        "live_stages": len(campaign.stage_ids),
        "live_parts": len(campaign.parts_index),
    }


@app.get("/api/config")
def get_config():
    cfg = db.get_remote_config()
    cfg["today_mutator"] = campaign.get_today_mutator()
    return cfg


@app.get("/api/catalog")
def get_catalog():
    return campaign.catalog


# ---------------- Auth ----------------
@app.post("/api/auth/register")
def register(req: RegisterReq):
    email = req.email.strip().lower()
    if "@" not in email or len(req.password) < 6:
        raise HTTPException(status_code=400, detail="Valid email and 6+ char password required.")
    if db.find_identity("email", email):
        raise HTTPException(status_code=409, detail="Email already registered. Please log in.")
    bundle = db.create_user(
        runner_name=req.runner_name,
        provider="email",
        provider_user_id=email,
        password_hash=hash_password(req.password),
        home_city=req.home_city,
        referral_code_used=req.referral_code,
    )
    token = create_token({"sub": bundle["user"]["user_id"], "provider": "email"})
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/login")
def login(req: LoginReq):
    email = req.email.strip().lower()
    ident = db.find_identity("email", email)
    if not ident or not ident.get("password_hash") or not verify_password(req.password, ident["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    bundle = db.get_user_bundle(ident["user_id"])
    token = create_token({"sub": ident["user_id"], "provider": "email"})
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/guest")
def guest_login():
    import secrets
    gid = f"guest_{secrets.token_hex(6)}"
    bundle = db.create_user(runner_name="Rogue_" + gid[-4:].upper(), provider="guest", provider_user_id=gid)
    token = create_token({"sub": bundle["user"]["user_id"], "provider": "guest"})
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/telegram")
def telegram_auth(req: TelegramAuthReq):
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    parsed = verify_telegram_init_data(req.init_data, bot_token)
    if not parsed or "user" not in parsed:
        raise HTTPException(status_code=401, detail="Invalid Telegram initData signature.")
    tg_user = parsed["user"]
    tg_id = str(tg_user["id"])
    ident = db.find_identity("telegram", tg_id)
    if ident:
        bundle = db.get_user_bundle(ident["user_id"])
    else:
        name = tg_user.get("first_name") or tg_user.get("username") or "TelegramRunner"
        bundle = db.create_user(runner_name=name, provider="telegram", provider_user_id=tg_id)
    token = create_token({"sub": bundle["user"]["user_id"], "provider": "telegram"})
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/magic-link")
def consume_magic_link(req: MagicLinkConsumeReq):
    payload = verify_token(req.token)
    if not payload or payload.get("kind") != "magic_link" or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Magic link expired or invalid. Tap Play in Telegram again.")
    user_id = str(payload["sub"])
    bundle = db.get_user_bundle(user_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Account not found.")
    access_token = create_token({"sub": user_id, "provider": "telegram_browser_handoff"})
    return {
        "access_token": access_token,
        "target_stage": int(payload.get("stage", 1)),
        "target_part": int(payload.get("part", 1)),
        "profile": bundle,
    }


@app.post("/api/auth/transfer-code/generate")
def gen_transfer_code(user_id: str = Depends(get_current_user_id)):
    code, expires_at = generate_transfer_code()
    db.save_transfer_code(user_id, code, expires_at)
    return {
        "transfer_code": code,
        "expires_at": expires_at,
        "note": "Enter this 8-character code in Browser or the future Play Store app to restore 100% of your cloud progress.",
    }


@app.post("/api/auth/transfer-code/redeem")
def redeem_transfer_code(req: TransferRedeemReq):
    user_id = db.redeem_transfer_code(req.code)
    if not user_id:
        raise HTTPException(status_code=400, detail="Invalid, used, or expired transfer code.")
    if req.email and req.password and len(req.password) >= 6:
        db.link_identity(user_id, "email", req.email.strip().lower(), hash_password(req.password))
    bundle = db.get_user_bundle(user_id)
    token = create_token({"sub": user_id, "provider": "transfer_restore"})
    return {"access_token": token, "profile": bundle}


# ---------------- Anti-Bot Run Sessions & Visual CAPTCHA ----------------
@app.post("/api/run/start")
def start_run(req: StartRunReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="User not found")
    if bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    part = campaign.get_part(req.part_id, 1, req.stage_id)
    if not part:
        raise HTTPException(status_code=404, detail="Unknown stage/part")
    return issue_run_token(user_id, req.stage_id, req.part_id, part["web_mode"])


@app.get("/api/antibot/challenge")
def get_antibot_challenge(user_id: str = Depends(get_current_user_id)):
    cap = generate_visual_captcha(difficulty=2)
    db.save_captcha_challenge(user_id, cap["challenge_id"], cap["answer"], cap["options"], cap["expires_in_sec"])
    return {
        "challenge_id": cap["challenge_id"],
        "image_data_uri": cap["image_data_uri"],
        "options": cap["options"],
        "expires_in_sec": cap["expires_in_sec"],
        "prompt": cap["prompt"],
    }


@app.post("/api/antibot/verify")
def post_antibot_verify(req: CaptchaVerifyReq, user_id: str = Depends(get_current_user_id)):
    res = db.verify_captcha_challenge(user_id, req.challenge_id, req.answer)
    if not res["verified"]:
        raise HTTPException(status_code=400, detail=res["reason"])
    return {"ok": True, **res, "profile": db.get_user_bundle(user_id)}


# ---------------- Profile & 5-Stage Campaign ----------------
@app.get("/api/me")
def get_me(user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Profile not found")
    bundle["remote_config"] = get_config()
    return bundle


@app.patch("/api/me")
def patch_me(req: ProfileUpdateReq, user_id: str = Depends(get_current_user_id)):
    return db.update_profile(user_id, req.runner_name, req.home_city, req.car_color)


@app.get("/api/campaign/roadmap")
def get_roadmap():
    return campaign.roadmap


@app.get("/api/campaign/ch01/stages")
def get_ch01_stages(user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    completed = {}
    next_part = {}
    for sid in campaign.stage_ids:
        done = [p["part_id"] for p in bundle["completed_parts"] if p["chapter_id"] == 1 and p["stage_id"] == sid]
        completed[str(sid)] = done
        next_part[str(sid)] = campaign.get_next_part_id(done, 1, sid)
    return {
        "stages": campaign.get_all_stages_ch01(),
        "syndicate_ops": campaign.ch01_ops["contracts"],
        "completed": completed,
        "next_part": next_part,
        "today_mutator": campaign.get_today_mutator(),
        "flags": bundle["flags"],
    }


@app.get("/api/campaign/ch01/stage01")
def get_stage01(user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    done_ids = [p["part_id"] for p in bundle["completed_parts"] if p["chapter_id"] == 1 and p["stage_id"] == 1]
    return {
        "stage": campaign.ch01_st01,
        "syndicate_ops": campaign.ch01_ops["contracts"],
        "completed_part_ids": done_ids,
        "next_part_id": campaign.get_next_part_id(done_ids, 1, 1),
        "flags": bundle["flags"],
    }


@app.post("/api/campaign/part/complete")
def complete_part(req: CompletePartReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="User not found")
    if bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")

    part = campaign.get_part(req.part_id, req.chapter_id, req.stage_id)
    if not part:
        raise HTTPException(status_code=404, detail="Unknown stage/part")

    # Enforce signed single-use run token + anti-autoscript telemetry audit on 3D missions
    if part["play_mode"] == "WEB_3D" and req.run_token:
        ok_tok, msg_tok, tok_data = verify_run_token(req.run_token, user_id, req.stage_id, req.part_id)
        if not ok_tok:
            db.record_antibot_event(user_id, "bad_run_token", 25, msg_tok)
            raise HTTPException(status_code=403, detail=msg_tok)
        if not db.consume_run_nonce(tok_data["nonce"], user_id, req.stage_id, req.part_id):
            db.record_antibot_event(user_id, "replay_nonce", 35, tok_data["nonce"])
            raise HTTPException(status_code=409, detail="Run token already used (replay blocked).")
        audit = audit_run_telemetry(part["web_mode"], part.get("mission_config", {}), tok_data["elapsed_server_sec"], req.telemetry)
        if not audit["ok"]:
            db.record_antibot_event(user_id, "autoscript_detected", audit["risk_delta"], ";".join(audit["reasons"]))
            raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
        elif audit["risk_delta"] > 0:
            db.record_antibot_event(user_id, "telemetry_warn", audit["risk_delta"], ";".join(audit["reasons"]))

    try:
        rewards, flag_key, outcome = campaign.resolve_part_rewards(req.part_id, req.choice_id, req.chapter_id, req.stage_id)
        mut = campaign.get_today_mutator()
        rep_mult = 1.5 if mut["effect"] == "bonus_rep" else 1.0
        result = db.record_part_completion(
            user_id=user_id,
            chapter_id=req.chapter_id,
            stage_id=req.stage_id,
            part_id=req.part_id,
            rewards=rewards,
            choice_id=req.choice_id,
            flag_key=flag_key,
            score=req.score,
            completed_via=req.completed_via,
            rep_multiplier=rep_mult,
        )
        result["outcome"] = outcome
        result["flag_set"] = flag_key
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/campaign/op/complete")
def complete_syndicate_op(req: CompleteOpReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    match = next((c for c in campaign.ch01_ops["contracts"] if c["op_id"] == req.op_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="Unknown Syndicate Op")
    mut = campaign.get_today_mutator()
    rep = 225 if mut["effect"] == "bonus_rep" else 150
    applied = db.apply_rewards(user_id, match["rewards"], reason="syndicate_op", ref_id=req.op_id, rep_delta=rep)
    return {"awarded": applied, "rep_gained": rep, "bundle": db.get_user_bundle(user_id)}


# ---------------- Garage, Vehicles, Weapons, Crates, Jugaad ----------------
@app.post("/api/garage/upgrade")
def upgrade_garage(req: UpgradeReq, user_id: str = Depends(get_current_user_id)):
    try:
        return db.upgrade_garage_stat(user_id, req.stat)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/garage/car")
def car_action(req: CarActionReq, user_id: str = Depends(get_current_user_id)):
    spec = campaign.vehicles_by_id.get(req.car_id)
    if not spec:
        raise HTTPException(status_code=404, detail="Unknown vehicle")
    try:
        return db.unlock_or_equip_car(user_id, spec, req.action)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/armory/weapon")
def weapon_action(req: WeaponActionReq, user_id: str = Depends(get_current_user_id)):
    spec = campaign.weapons_by_id.get(req.weapon_id)
    if not spec:
        raise HTTPException(status_code=404, detail="Unknown weapon")
    try:
        return db.unlock_or_equip_weapon(user_id, spec, req.action)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/jugaad/boost")
def buy_jugaad(user_id: str = Depends(get_current_user_id)):
    try:
        return db.buy_jugaad_boost(user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/crate/open")
def open_crate(user_id: str = Depends(get_current_user_id)):
    try:
        return db.open_contraband_crate(user_id, random.random())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/daily/claim")
def claim_daily(user_id: str = Depends(get_current_user_id)):
    try:
        return db.claim_daily_streak(user_id, campaign.catalog["daily_streak_rewards"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/referral/bind")
def bind_referral(req: ReferralBindReq, user_id: str = Depends(get_current_user_id)):
    try:
        return db.bind_referral_code(user_id, req.referral_code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/referral/claim")
def claim_referral(req: ReferralClaimReq, user_id: str = Depends(get_current_user_id)):
    spec = next((t for t in campaign.catalog["referral_tiers"] if t["tier"] == req.tier), None)
    if not spec:
        raise HTTPException(status_code=404, detail="Unknown referral tier")
    try:
        return db.claim_referral_tier(user_id, spec)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/leaderboard")
def leaderboard():
    return db.get_leaderboard(25)


@app.post("/api/squad/create")
def create_squad(user_id: str = Depends(get_current_user_id)):
    return {"room_code": squads.create_code()}


@app.get("/api/ads/monetag/callback")
def monetag_s2s_callback(
    secret: str = Query(...),
    ymid: str = Query(...),
    user_id: str = Query(...),
    placement: str = Query(default="bonus_crate"),
    reward_event_type: str = Query(default="valued"),
    event_type: str = Query(default="impression"),
    zone_id: str = Query(default="0"),
):
    expected_secret = os.getenv("MONETAG_POSTBACK_SECRET", "change-this-monetag-secret")
    if secret != expected_secret:
        raise HTTPException(status_code=403, detail="Invalid postback secret")
    if not re.fullmatch(r"[A-Za-z0-9._-]{4,64}", ymid):
        raise HTTPException(status_code=400, detail="Invalid ymid characters")
    cfg = db.get_remote_config()
    if not cfg.get("ads_enabled", False):
        return {"ok": True, "credited": False, "reason": "ads_disabled_by_remote_config"}
    res = db.record_monetag_reward(ymid, user_id, placement, reward_event_type, event_type, zone_id)
    return {"ok": True, **res}


@app.websocket("/ws/squad/{room_code}")
async def squad_websocket(ws: WebSocket, room_code: str, runner_name: str = "Rogue", role: str = "driver"):
    member = await squads.join(room_code, ws, runner_name, role)
    if not member:
        return
    try:
        while True:
            data = await ws.receive_json()
            if data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue
            data["from_role"] = member["role"]
            data["from_name"] = member["runner_name"]
            await squads.broadcast(room_code, data, exclude_ws=ws)
    except WebSocketDisconnect:
        await squads.leave(room_code, ws)


if FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
    if SHARED_DIR.exists():
        app.mount("/shared", StaticFiles(directory=str(SHARED_DIR)), name="shared")

    @app.get("/")
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))
