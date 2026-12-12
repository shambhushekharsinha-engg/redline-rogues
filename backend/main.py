import hmac
import os
import random
import re
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from urllib.parse import urlparse
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from anti_bot import audit_run_telemetry, generate_visual_captcha, issue_run_token, verify_run_token
from migration_integrity import EXPECTED_MIGRATIONS
from ops_console import AdminOpsService, ObservabilityService, RateLimitExceededError, RateLimiterService
from progression import check_mission_eligibility
from pvp_combat import PvpCombatService, ServerPvpCombatEvidenceVerifier
from season_prestige import SeasonPassService, SeasonPrestigeService
from syndicate_wanted import BountyService, SyndicateService, WantedService
from cloud_save_sqlite import CloudSaveError, SQLiteCloudSaveStore
from refresh_sessions import RefreshSessionError, RefreshSessionStore
from auth import (
    create_magic_link_token,
    create_token,
    generate_transfer_code,
    hash_password,
    verify_password,
    verify_telegram_init_data,
    verify_token,
)
from campaign_loader import CampaignStore
from config_validation import resolve_cors_origins, validate_production_config
from coop_ws import GlobalWorldHub, SquadRoomManager
from database import Database

load_dotenv()

app = FastAPI(title="Redline Rogues v9.0 — 50-Chapter Dual Web + Telegram Saga API", version="9.0.0")


@app.on_event("startup")
def _validate_startup_config():
    validate_production_config()

def _build_cors_origins():
    try:
        return resolve_cors_origins()
    except RuntimeError:
        return []


cors_origins = _build_cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

db = Database()
syndicate_service = SyndicateService(db)
wanted_service = WantedService(db)
pvp_service = PvpCombatService(db)
bounty_service = BountyService(db, wanted_service, combat_verifier=ServerPvpCombatEvidenceVerifier(db))
season_prestige_service = SeasonPrestigeService(db)
season_pass_service = SeasonPassService(db)
rate_limiter = RateLimiterService(db)
observability_service = ObservabilityService(db, pvp_service=pvp_service)
admin_ops_service = AdminOpsService(db)
cloud_save_store = SQLiteCloudSaveStore(db._target)
refresh_store = RefreshSessionStore(db._target)
campaign = CampaignStore()
squads = SquadRoomManager()
world_hub = GlobalWorldHub()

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
    chapter_id: int = 1
    stage_id: int = 1
    part_id: int


class CompletePartReq(BaseModel):
    chapter_id: int = 1
    stage_id: int = 1
    part_id: int
    choice_id: Optional[str] = None
    score: int = 0
    completed_via: str = "web"
    difficulty: str = "standard"
    run_token: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = None


class BrowserHandoffReq(BaseModel):
    chapter_id: int = 1
    stage_id: int = 1
    part_id: int = 1


class DailyOpClaimReq(BaseModel):
    op_key: str


class EndlessStartReq(BaseModel):
    mode_kind: str = "endless_race"


class EndlessCompleteReq(BaseModel):
    mode_kind: str = "endless_race"
    metric_value: int = 0
    score: int = 0
    run_token: str = ""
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


class HeistStartReq(BaseModel):
    heist_id: str


class HeistCompleteReq(BaseModel):
    heist_id: str
    elapsed_sec: int = 60
    run_token: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = None


class SeasonClaimReq(BaseModel):
    week: int


class LiveWorldEventReq(BaseModel):
    event_kind: str
    district_id: str = ''
    event_token: str = ''


class WorldDiscoverReq(BaseModel):
    discovery_id: str
    kind: str = 'stash'


class OpStartReq(BaseModel):
    op_id: str


class CompleteOpReq(BaseModel):
    op_id: str
    score: int = 0
    run_token: str = ''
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
        "version": "9.0.0",
        "mastery_objectives": len(campaign.parts_index) * 3,
        "vehicles": len(campaign.vehicles_by_id),
        "weapons": len(campaign.weapons_by_id),
        "season_weeks": len(campaign.season_pass_by_week),
        "total_chapters": len(campaign.chapter_ids),
        "total_stages": len(campaign.stages),
        "adventure_heists": len(campaign.adventure_heists["heists"]),
        "open_city_districts": len(campaign.open_city["districts"]),
        "open_city_stashes": len(campaign.open_city["stashes"]),
        "live_stages": len(campaign.stage_ids),
        "live_parts": len(campaign.parts_index),
    }


@app.get("/api/ready")
def readiness():
    try:
        validate_production_config()
        from db_backend import open_connection
        conn = open_connection(db._target)
        try:
            rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version ASC").fetchall()
            versions = [int(r["version"]) for r in rows]
        finally:
            conn.close()
        if versions != EXPECTED_MIGRATIONS:
            return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "migrations_incomplete"})
        return {"status": "ready", "dialect": db.dialect, "migrations": versions}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "dependency_unavailable"})


@app.get("/api/config")
def get_config():
    cfg = db.get_remote_config()
    cfg["today_mutator"] = campaign.get_today_mutator()
    return cfg


@app.get("/api/catalog")
def get_catalog():
    return campaign.catalog


# ---------------- Auth ----------------
def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key="rr_refresh_token",
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=(os.getenv("RR_ENV", "development").lower() == "production"),
        path="/api/auth",
        max_age=30 * 86400,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(key="rr_refresh_token", path="/api/auth")


@app.post("/api/auth/register")
def register(req: RegisterReq, response: Response):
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
    uid = bundle["user"]["user_id"]
    token = create_token({"sub": uid, "provider": "email"})
    _set_refresh_cookie(response, refresh_store.issue(uid, "email")["refresh_token"])
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/login")
def login(req: LoginReq, response: Response):
    email = req.email.strip().lower()
    ident = db.find_identity("email", email)
    if not ident or not ident.get("password_hash") or not verify_password(req.password, ident["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    bundle = db.get_user_bundle(ident["user_id"])
    token = create_token({"sub": ident["user_id"], "provider": "email"})
    _set_refresh_cookie(response, refresh_store.issue(ident["user_id"], "email")["refresh_token"])
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/guest")
def guest_login(response: Response):
    import secrets
    gid = f"guest_{secrets.token_hex(6)}"
    bundle = db.create_user(runner_name="Rogue_" + gid[-4:].upper(), provider="guest", provider_user_id=gid)
    uid = bundle["user"]["user_id"]
    token = create_token({"sub": uid, "provider": "guest"})
    _set_refresh_cookie(response, refresh_store.issue(uid, "guest")["refresh_token"])
    return {"access_token": token, "profile": bundle}


@app.post("/api/auth/telegram")
def telegram_auth(req: TelegramAuthReq, response: Response):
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
    uid = bundle["user"]["user_id"]
    token = create_token({"sub": uid, "provider": "telegram"})
    _set_refresh_cookie(response, refresh_store.issue(uid, "telegram")["refresh_token"])
    return {"access_token": token, "profile": bundle}


def _allowed_cookie_origins() -> set:
    origins = set()
    for env_name in ("ALLOWED_ORIGINS", "CORS_ORIGINS"):
        raw = os.getenv(env_name, "")
        for item in raw.split(","):
            s = item.strip().rstrip("/")
            if s and s != "*":
                origins.add(s)
    front = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    if front and "your-domain" not in front:
        origins.add(front)
    if os.getenv("RR_ENV", "development").lower() != "production":
        origins.update({"http://localhost:8080", "http://127.0.0.1:8080", "http://testserver"})
    return origins


def _validate_cookie_origin(request: Request) -> None:
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        ref = (request.headers.get("referer") or "").strip()
        if ref:
            p = urlparse(ref)
            if p.scheme and p.netloc:
                origin = f"{p.scheme}://{p.netloc}"
    if not origin or origin not in _allowed_cookie_origins():
        raise HTTPException(status_code=403, detail="Untrusted or missing Origin for cookie-authenticated request.")


def _resolve_session_kind(user_id: str) -> str:
    with db.connect() as conn:
        rows = conn.execute("SELECT provider FROM auth_identities WHERE user_id=?", (user_id,)).fetchall()
    providers = {r["provider"] for r in rows}
    for candidate in ("email", "telegram", "guest"):
        if candidate in providers:
            return candidate
    return "guest"


@app.post("/api/auth/refresh")
def refresh_access_token(request: Request, response: Response, rr_refresh_token: Optional[str] = Cookie(default=None)):
    _validate_cookie_origin(request)
    if not rr_refresh_token:
        raise HTTPException(status_code=401, detail="Missing refresh token cookie.")
    try:
        rotated = refresh_store.rotate(rr_refresh_token)
    except RefreshSessionError as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    except Exception:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable.")
    try:
        with db.connect() as conn:
            u = conn.execute("SELECT is_banned FROM users WHERE user_id=?", (rotated["user_id"],)).fetchone()
    except Exception:
        # Preserve session recoverability: deliver the rotated refresh cookie on 503 without issuing an access token.
        err_resp = JSONResponse(status_code=503, content={"detail": "Database temporarily unavailable."})
        _set_refresh_cookie(err_resp, rotated["refresh_token"])
        return err_resp
    if not u or u["is_banned"]:
        try:
            refresh_store.revoke(rotated["refresh_token"])
        except Exception:
            err_resp = JSONResponse(status_code=503, content={"detail": "Database temporarily unavailable."})
            _set_refresh_cookie(err_resp, rotated["refresh_token"])
            return err_resp
        err_resp = JSONResponse(status_code=403, content={"detail": "Account unavailable or banned."})
        _clear_refresh_cookie(err_resp)
        return err_resp
    _set_refresh_cookie(response, rotated["refresh_token"])
    access_token = create_token({"sub": rotated["user_id"], "provider": rotated["session_kind"]})
    return {"access_token": access_token, "token_type": "bearer", "user_id": rotated["user_id"]}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, rr_refresh_token: Optional[str] = Cookie(default=None)):
    _validate_cookie_origin(request)
    refresh_store.revoke(rr_refresh_token)
    _clear_refresh_cookie(response)
    return {"ok": True}


@app.post("/api/auth/logout-all")
def logout_all(response: Response, user_id: str = Depends(get_current_user_id)):
    revoked_count = refresh_store.revoke_all_for_user(user_id)
    _clear_refresh_cookie(response)
    return {"ok": True, "revoked_sessions": revoked_count}


@app.post("/api/auth/magic-link")
def consume_magic_link(req: MagicLinkConsumeReq, response: Response):
    payload = verify_token(req.token)
    if not payload or payload.get("kind") != "magic_link" or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Magic link expired or invalid. Tap Play in Telegram again.")
    user_id = str(payload["sub"])
    bundle = db.get_user_bundle(user_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Account not found.")
    access_token = create_token({"sub": user_id, "provider": "telegram_browser_handoff"})
    _set_refresh_cookie(response, refresh_store.issue(user_id, _resolve_session_kind(user_id))["refresh_token"])
    return {
        "access_token": access_token,
        "target_chapter": int(payload.get("chapter", 1)),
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
def redeem_transfer_code(req: TransferRedeemReq, response: Response):
    user_id = db.redeem_transfer_code(req.code)
    if not user_id:
        raise HTTPException(status_code=400, detail="Invalid, used, or expired transfer code.")
    if req.email and req.password and len(req.password) >= 6:
        db.link_identity(user_id, "email", req.email.strip().lower(), hash_password(req.password))
    bundle = db.get_user_bundle(user_id)
    token = create_token({"sub": user_id, "provider": "transfer_restore"})
    _set_refresh_cookie(response, refresh_store.issue(user_id, _resolve_session_kind(user_id))["refresh_token"])
    return {"access_token": token, "profile": bundle}


# ---------------- Anti-Bot Run Sessions & Visual CAPTCHA ----------------
@app.post("/api/run/start")
def start_run(req: StartRunReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="User not found")
    if bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    ok_elig, err_code, err_detail, part = check_mission_eligibility(
        db, campaign, bundle, req.chapter_id, req.stage_id, req.part_id
    )
    if not ok_elig:
        status = 404 if err_code in ("UNKNOWN_CHAPTER", "UNKNOWN_STAGE", "UNKNOWN_PART") else 403
        raise HTTPException(status_code=status, detail=err_detail)
    return issue_run_token(user_id, (req.chapter_id - 1) * 10 + req.stage_id, req.part_id, part["web_mode"])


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

    ok_elig, err_code, err_detail, part = check_mission_eligibility(
        db, campaign, bundle, req.chapter_id, req.stage_id, req.part_id
    )
    if not ok_elig:
        status = 404 if err_code in ("UNKNOWN_CHAPTER", "UNKNOWN_STAGE", "UNKNOWN_PART") else 403
        raise HTTPException(status_code=status, detail=err_detail)

    # Enforce signed single-use run token for all reward-bearing mission completions
    if not req.run_token:
        db.record_antibot_event(user_id, "missing_run_token", 20, f"part {req.part_id}")
        raise HTTPException(status_code=403, detail="Run token required for mission completion")
    tok_stage_id = (req.chapter_id - 1) * 10 + req.stage_id
    ok_tok, msg_tok, tok_data = verify_run_token(
        req.run_token, user_id, tok_stage_id, req.part_id, expected_web_mode=part.get("web_mode")
    )
    if not ok_tok:
        if tok_data and tok_data.get("expired"):
            receipt = db.get_completion_receipt(tok_data["nonce"], user_id, tok_stage_id, req.part_id)
            if receipt is not None:
                return receipt
        db.record_antibot_event(user_id, "bad_run_token", 25, msg_tok)
        raise HTTPException(status_code=403, detail=msg_tok)

    if part["play_mode"] == "WEB_3D":
        audit = audit_run_telemetry(part["web_mode"], part.get("mission_config", {}), tok_data["elapsed_server_sec"], req.telemetry)
        if not audit["ok"]:
            db.record_antibot_event(user_id, "autoscript_detected", audit["risk_delta"], ";".join(audit["reasons"]))
            raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
        elif audit["risk_delta"] > 0:
            db.record_antibot_event(user_id, "telemetry_warn", audit["risk_delta"], ";".join(audit["reasons"]))

    try:
        rewards, flag_key, outcome = campaign.resolve_part_rewards(req.part_id, req.choice_id, req.chapter_id, req.stage_id)
        diff_spec = campaign.get_difficulty_spec(req.difficulty)
        mut = campaign.get_today_mutator()
        rep_mult = (1.5 if mut["effect"] == "bonus_rep" else 1.0) * float(diff_spec.get("rep_mult", 1.0))
        rew_mult = float(diff_spec.get("reward_mult", 1.0))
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
            difficulty=diff_spec["id"],
            reward_multiplier=rew_mult,
            nonce_info={"nonce": tok_data["nonce"], "stage_id": tok_stage_id, "part_id": req.part_id},
            outcome=outcome,
        )
        if not result.get("idempotent_replay"):
            result["outcome"] = outcome
            result["flag_set"] = flag_key
            result["season_progress"] = season_pass_service.record_verified_season_xp(
                user_id, "campaign_clear", tok_data["nonce"]
            )
            result["syndicate_contribution"] = syndicate_service.record_trusted_contribution(
                user_id, "campaign_clear", tok_data["nonce"]
            )
        return result
    except ValueError as e:
        if str(e) == "RUN_NONCE_ALREADY_USED":
            db.record_antibot_event(user_id, "replay_nonce", 35, tok_data["nonce"])
            raise HTTPException(status_code=409, detail="Run token already used (replay blocked).")
        raise HTTPException(status_code=400, detail=str(e))


OP_COOLDOWN_SEC = 60


@app.post("/api/campaign/op/start")
def start_syndicate_op(req: OpStartReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    entry = campaign.ops_by_id.get(req.op_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown Syndicate Op")
    op_idx, match = entry
    since = db.seconds_since_last_op(user_id, req.op_id)
    if since is not None and since < OP_COOLDOWN_SEC:
        rem = int(OP_COOLDOWN_SEC - since) + 1
        raise HTTPException(status_code=429, detail=f"Syndicate Op cooling down ({rem}s left)")
    return issue_run_token(user_id, 8000, 8000 + op_idx, match["web_mode"])


@app.post("/api/campaign/op/complete")
def complete_syndicate_op(req: CompleteOpReq, user_id: str = Depends(get_current_user_id)):
    entry = campaign.ops_by_id.get(req.op_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown Syndicate Op")
    op_idx, match = entry
    if not req.run_token:
        db.record_antibot_event(user_id, "missing_op_token", 20, req.op_id)
        raise HTTPException(status_code=403, detail="Run token required for Syndicate Ops")
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    ok_tok, msg_tok, tok_data = verify_run_token(req.run_token, user_id, 8000, 8000 + op_idx)
    if not ok_tok:
        db.record_antibot_event(user_id, "bad_op_token", 25, msg_tok)
        raise HTTPException(status_code=403, detail=msg_tok)
    since = db.seconds_since_last_op(user_id, req.op_id)
    if since is not None and since < OP_COOLDOWN_SEC:
        raise HTTPException(status_code=429, detail="Syndicate Op cooling down")
    if not db.consume_run_nonce(tok_data["nonce"], user_id, 8000, 8000 + op_idx):
        db.record_antibot_event(user_id, "replay_op_nonce", 35, tok_data["nonce"])
        raise HTTPException(status_code=409, detail="Syndicate Op run token already used")
    audit = audit_run_telemetry(match["web_mode"], match, tok_data["elapsed_server_sec"], req.telemetry)
    if not audit["ok"]:
        db.record_antibot_event(user_id, "op_autoscript_detected", audit["risk_delta"], ";".join(audit["reasons"]))
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    mut = campaign.get_today_mutator()
    rep = 225 if mut["effect"] == "bonus_rep" else 150
    return db.record_syndicate_op_completion(user_id, req.op_id, match["rewards"], score=req.score, rep_delta=rep)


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



# ---------------- GTA-Style Open-City World Endpoints ----------------
@app.get("/api/world/city")
def get_open_city():
    return campaign.open_city


@app.post("/api/world/discover")
def post_world_discover(req: WorldDiscoverReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    item = campaign.stashes_by_id.get(req.discovery_id) or campaign.ramps_by_id.get(req.discovery_id)
    if not item:
        raise HTTPException(status_code=404, detail="Unknown open-city stash or stunt ramp")
    return db.record_freeroam_discovery(user_id, req.discovery_id, req.kind, item["rewards"])



@app.get("/api/world/heists")
def get_adventure_heists():
    return campaign.adventure_heists


@app.post("/api/world/heist/start")
def start_adventure_heist(req: HeistStartReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    h = campaign.heists_by_id.get(req.heist_id)
    if not h:
        raise HTTPException(status_code=404, detail="Unknown Adventure Heist")
    return issue_run_token(user_id, h["stage_req"], 900 + h["stage_req"], "adventure_heist")


@app.post("/api/world/heist/complete")
def complete_adventure_heist(req: HeistCompleteReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    h = campaign.heists_by_id.get(req.heist_id)
    if not h:
        raise HTTPException(status_code=404, detail="Unknown Adventure Heist")
    if not req.run_token:
        db.record_antibot_event(user_id, "missing_heist_token", 20, req.heist_id)
        raise HTTPException(status_code=403, detail="Run token required for heists")
    ok_tok, msg_tok, tok_data = verify_run_token(req.run_token, user_id, h["stage_req"], 900 + h["stage_req"])
    if not ok_tok:
        db.record_antibot_event(user_id, "bad_heist_token", 25, msg_tok)
        raise HTTPException(status_code=403, detail=msg_tok)
    if not db.consume_run_nonce(tok_data["nonce"], user_id, h["stage_req"], 900 + h["stage_req"]):
        db.record_antibot_event(user_id, "replay_heist_nonce", 35, tok_data["nonce"])
        raise HTTPException(status_code=409, detail="Heist run token already used.")
    # Physical minimum time for a 4-phase GTA heist (driving + combat + hacking + escape)
    min_heist_sec = 22.0
    if tok_data["elapsed_server_sec"] < min_heist_sec:
        db.record_antibot_event(user_id, "heist_speedhack", 45, f"{tok_data['elapsed_server_sec']:.1f}s")
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    mut = campaign.get_today_mutator()
    rep_mult = 1.5 if mut["effect"] == "bonus_rep" else 1.0
    db.capture_district(user_id, h['target_district_id'])
    return db.record_heist_completion(user_id, req.heist_id, max(1, req.elapsed_sec), h['rewards'], rep_multiplier=rep_mult)



# ---------------- v7.0: 1-Year 12-Chapter Saga, 52-Week Season Pass & Live World Hub ----------------
@app.get("/api/campaign/saga")
def get_year1_saga():
    return campaign.year1_saga


@app.get("/api/campaign/chapter/{chapter_id}")
def get_chapter_stages(chapter_id: int, user_id: str = Depends(get_current_user_id)):
    if chapter_id not in campaign.chapters_by_id:
        raise HTTPException(status_code=404, detail="Unknown chapter (1..50)")
    bundle = db.get_user_bundle(user_id)
    stages = campaign.get_chapter_stages(chapter_id)
    completed = {}
    for st in stages:
        sid = st["stage_id"]
        completed[str(sid)] = [
            p["part_id"] for p in bundle["completed_parts"]
            if p["chapter_id"] == chapter_id and p["stage_id"] == sid
        ]
    return {
        "chapter": campaign.chapters_by_id[chapter_id],
        "player_garage_power": db.get_garage_power(bundle),
        "player_rep": int(bundle["user"].get("rep_points", 0)),
        "unlocked": chapter_id == 1 or db.get_garage_power(bundle) >= int(campaign.chapters_by_id[chapter_id].get("min_garage_power", 5)) or int(bundle["user"].get("rep_points", 0)) >= int(campaign.chapters_by_id[chapter_id].get("min_rep", 0)),
        "stages": stages,
        "completed": completed,
        "today_mutator": campaign.get_today_mutator(),
    }


@app.post("/api/season/claim")
def claim_season_week(req: SeasonClaimReq, user_id: str = Depends(get_current_user_id)):
    spec = campaign.season_pass_by_week.get(req.week)
    if not spec:
        raise HTTPException(status_code=404, detail="Unknown Season Pass week (1..104)")
    try:
        return db.claim_season_pass_week(user_id, spec)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/world/turf/tribute")
def post_turf_tribute(user_id: str = Depends(get_current_user_id)):
    try:
        return db.claim_turf_tribute(user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


LIVE_EVENT_RULES = {  # kind: (ticket part id, min seconds, max seconds, cooldown seconds)
    "rift_surge": (7001, 12, 140, 90),
    "vault_convoy": (7002, 15, 115, 90),
    "street_drag": (7003, 6, 50, 60),
}


@app.post("/api/world/live-event/start")
def start_live_world_event(req: LiveWorldEventReq, user_id: str = Depends(get_current_user_id)):
    rule = LIVE_EVENT_RULES.get(req.event_kind)
    if not rule:
        raise HTTPException(status_code=400, detail="Unknown live world event kind")
    since = db.seconds_since_last_live_event(user_id, req.event_kind)
    if since is not None and since < rule[3]:
        raise HTTPException(status_code=429, detail="Live event cooling down")
    tok = issue_run_token(user_id, 7000, rule[0], "live_" + req.event_kind)
    return {"event_token": tok["run_token"], "event_kind": req.event_kind}


@app.post("/api/world/live-event/complete")
async def complete_live_world_event(req: LiveWorldEventReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    rule = LIVE_EVENT_RULES.get(req.event_kind)
    if not rule:
        raise HTTPException(status_code=400, detail="Unknown live world event kind")
    if not req.event_token:
        db.record_antibot_event(user_id, "missing_event_token", 20, req.event_kind)
        raise HTTPException(status_code=403, detail="Event ticket required")
    ok_tok, msg_tok, tok_data = verify_run_token(req.event_token, user_id, 7000, rule[0])
    if not ok_tok:
        db.record_antibot_event(user_id, "bad_event_token", 25, msg_tok)
        raise HTTPException(status_code=403, detail=msg_tok)
    if not (rule[1] <= tok_data["elapsed_server_sec"] <= rule[2]):
        db.record_antibot_event(user_id, "event_timing", 30, f"{tok_data['elapsed_server_sec']:.1f}s")
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    since = db.seconds_since_last_live_event(user_id, req.event_kind)
    if since is not None and since < rule[3]:
        raise HTTPException(status_code=429, detail="Live event cooling down")
    if not db.consume_run_nonce(tok_data["nonce"], user_id, 7000, rule[0]):
        db.record_antibot_event(user_id, "replay_event_nonce", 35, tok_data["nonce"])
        raise HTTPException(status_code=409, detail="Event ticket already used")
    try:
        res = db.record_live_world_event(user_id, req.event_kind, req.district_id)
        rname = res["bundle"]["user"]["runner_name"]
        label = {"rift_surge": "sealed an Arcane Aether Rift", "vault_convoy": "hijacked a Syndicate Vault Convoy", "street_drag": "won a Live Street Drag"}[req.event_kind]
        await world_hub.broadcast_event(f"⚡ [LIVE] {rname} {label}!", kind=req.event_kind)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.websocket("/ws/world")
async def world_live_websocket(ws: WebSocket):
    if len(world_hub.clients) >= 500:
        await ws.close(code=1013)
        return
    await world_hub.connect(ws)
    try:
        while True:
            data = await ws.receive_json()
            if data.get("type") == "ping":
                await ws.send_json({"type": "pong", "online_count": len(world_hub.clients)})
    except WebSocketDisconnect:
        world_hub.disconnect(ws)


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
    expected_secret = os.getenv("MONETAG_POSTBACK_SECRET", "")
    if (not expected_secret or expected_secret == "change-this-monetag-secret"
            or not hmac.compare_digest(secret.encode(), expected_secret.encode())):
        raise HTTPException(status_code=403, detail="Invalid postback secret")
    if not re.fullmatch(r"[A-Za-z0-9._-]{4,64}", ymid):
        raise HTTPException(status_code=400, detail="Invalid ymid characters")
    cfg = db.get_remote_config()
    if not cfg.get("ads_enabled", False):
        return {"ok": True, "credited": False, "reason": "ads_disabled_by_remote_config"}
    res = db.record_monetag_reward(ymid, user_id, placement, reward_event_type, event_type, zone_id)
    return {"ok": True, **res}


@app.websocket("/ws/squad/{room_code}")
async def squad_websocket(ws: WebSocket, room_code: str, runner_name: str = "Rogue", role: str = "driver", token: str = ""):
    payload = verify_token(token) if token else None
    if not payload or not payload.get("sub"):
        await ws.close(code=1008)
        return
    runner_name = re.sub(r"[^\w .-]", "", runner_name)[:20] or "Rogue"
    role = role if role in ("driver", "gunner") else "driver"
    member = await squads.join(room_code, ws, runner_name, role)
    if not member:
        return
    try:
        while True:
            data = await ws.receive_json()
            if not isinstance(data, dict) or len(str(data)) > 4096:
                continue
            if data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue
            data["from_role"] = member["role"]
            data["from_name"] = member["runner_name"]
            await squads.broadcast(room_code, data, exclude_ws=ws)
    except WebSocketDisconnect:
        await squads.leave(room_code, ws)



# ---------------- v9.0: Telegram -> Full Browser Handoff, Daily Ops & Endless Survival ----------------
@app.post("/api/auth/browser-handoff")
def browser_handoff(req: BrowserHandoffReq, user_id: str = Depends(get_current_user_id)):
    magic = create_magic_link_token(user_id, target_part=req.part_id, target_stage=req.stage_id, target_chapter=req.chapter_id)
    base = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    qs = f"/?token={magic}&chapter={req.chapter_id}&stage={req.stage_id}&part={req.part_id}"
    return {"magic_token": magic, "relative_url": qs, "full_url": (base + qs) if base else qs}


@app.get("/api/daily-ops")
def get_daily_ops(user_id: str = Depends(get_current_user_id)):
    return db.get_daily_ops_status(user_id, campaign.catalog.get("daily_operations", []))


@app.post("/api/daily-ops/claim")
def post_daily_op_claim(req: DailyOpClaimReq, user_id: str = Depends(get_current_user_id)):
    spec = campaign.daily_ops_by_key.get(req.op_key)
    if not spec:
        raise HTTPException(status_code=404, detail="Unknown Daily Operation")
    try:
        return db.claim_daily_op(user_id, spec, campaign.catalog.get("daily_operations", []))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/endless/start")
def start_endless(req: EndlessStartReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    if req.mode_kind not in ("endless_race", "endless_siege"):
        raise HTTPException(status_code=400, detail="Unknown endless mode")
    pid = 9001 if req.mode_kind == "endless_race" else 9002
    return issue_run_token(user_id, 9000, pid, req.mode_kind)


@app.post("/api/endless/complete")
def complete_endless(req: EndlessCompleteReq, user_id: str = Depends(get_current_user_id)):
    bundle = db.get_user_bundle(user_id)
    if bundle and bundle["user"].get("captcha_required"):
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    if req.mode_kind not in ("endless_race", "endless_siege"):
        raise HTTPException(status_code=400, detail="Unknown endless mode")
    pid = 9001 if req.mode_kind == "endless_race" else 9002
    if not req.run_token:
        raise HTTPException(status_code=403, detail="Run token required for Endless modes")
    ok_tok, msg_tok, tok_data = verify_run_token(req.run_token, user_id, 9000, pid)
    if not ok_tok:
        raise HTTPException(status_code=403, detail=msg_tok)
    if not db.consume_run_nonce(tok_data["nonce"], user_id, 9000, pid):
        raise HTTPException(status_code=409, detail="Endless run token already used")
    # Basic physical plausibility bound (cannot reach 5km in 2 seconds or 10 waves in 3 seconds)
    elapsed = float(tok_data["elapsed_server_sec"])
    if (req.mode_kind == "endless_race" and req.metric_value > max(800, elapsed * 165)) or (req.mode_kind == "endless_siege" and req.metric_value > max(2, elapsed / 3.0)):
        db.record_antibot_event(user_id, "endless_speedhack", 40, f"{req.mode_kind}:{req.metric_value}@{elapsed:.1f}s")
        raise HTTPException(status_code=428, detail="CAPTCHA_REQUIRED")
    return db.record_endless_run(user_id, req.mode_kind, req.metric_value, req.score)


@app.get("/api/endless/leaderboard")
def endless_leaderboard():
    return db.get_endless_leaderboard(15)


class CloudSaveInitReq(BaseModel):
    request_id: str


class CloudSaveImportReq(BaseModel):
    request_id: str
    browser_save: Dict[str, Any]


class CloudSaveUpdateReq(BaseModel):
    request_id: str
    expected_version: int
    browser_save: Dict[str, Any]


@app.get("/api/v15/profile")
def v15_get_profile(user_id: str = Depends(get_current_user_id)):
    with db.connect() as conn:
        user = conn.execute(
            "SELECT user_id, runner_name, coins, rep_points FROM users WHERE user_id=?",
            (user_id,),
        ).fetchone()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "profile": {
            "user_id": user["user_id"],
            "runner_name": user["runner_name"],
            "coins": user["coins"],
            "rep_points": user["rep_points"],
        },
        "browser_save": cloud_save_store.get_browser_save(user_id),
    }


@app.post("/api/v15/profile/initialize")
def v15_initialize_profile(req: CloudSaveInitReq, user_id: str = Depends(get_current_user_id)):
    try:
        return cloud_save_store.initialize(user_id, req.request_id)
    except CloudSaveError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    except Exception:
        raise HTTPException(status_code=503, detail="Cloud-save service temporarily unavailable.")


@app.post("/api/v15/profile/import-legacy")
def v15_import_legacy_profile(req: CloudSaveImportReq, user_id: str = Depends(get_current_user_id)):
    try:
        return cloud_save_store.import_legacy(user_id, req.request_id, req.browser_save)
    except CloudSaveError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    except Exception:
        raise HTTPException(status_code=503, detail="Cloud-save service temporarily unavailable.")


@app.put("/api/v15/profile/browser-save")
def v15_update_browser_save(req: CloudSaveUpdateReq, user_id: str = Depends(get_current_user_id)):
    try:
        return cloud_save_store.update_snapshot(user_id, req.request_id, req.expected_version, req.browser_save)
    except CloudSaveError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    except Exception:
        raise HTTPException(status_code=503, detail="Cloud-save service temporarily unavailable.")


if FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
    if (FRONTEND_DIR / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR / "assets")), name="assets")
    if SHARED_DIR.exists():
        app.mount("/shared", StaticFiles(directory=str(SHARED_DIR)), name="shared")

    @app.get("/")
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))

    @app.get("/manifest.json")
    def serve_manifest():
        return FileResponse(str(FRONTEND_DIR / "manifest.json"))

    @app.get("/sw.js")
    def serve_sw():
        return FileResponse(str(FRONTEND_DIR / "sw.js"), media_type="application/javascript")


# ---------------- Phase 5.2: Syndicate, Wanted & Bounty APIs ----------------
class CreateSyndicateReq(BaseModel):
    name: str
    description: str = ""


class InviteMemberReq(BaseModel):
    target_user_id: str
    ttl_hours: int = 48


class TransferLeadershipReq(BaseModel):
    new_leader_id: str


class AcceptBountyReq(BaseModel):
    target_user_id: str


class ClaimBountyReq(BaseModel):
    combat_evidence: Optional[str] = None


def _handle_domain_err(exc: Exception) -> None:
    if isinstance(exc, RateLimitExceededError):
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after_sec)})
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, PermissionError):
        raise HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc))
    raise exc


@app.post("/api/syndicates")
def api_create_syndicate(req: CreateSyndicateReq, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.create_syndicate(user_id, req.name, req.description)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/syndicates/leaderboard")
def api_syndicate_leaderboard(limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    return {"syndicates": season_prestige_service.get_syndicate_leaderboard(limit=limit, offset=offset)}


@app.get("/api/syndicates/{syndicate_id}")
def api_get_syndicate(syndicate_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.get_syndicate(syndicate_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/syndicates/{syndicate_id}/members")
def api_list_syndicate_members(syndicate_id: str, limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    try:
        return {"members": syndicate_service.list_members(syndicate_id, user_id, limit=limit, offset=offset)}
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/syndicates/{syndicate_id}/invites")
def api_invite_member(syndicate_id: str, req: InviteMemberReq, user_id: str = Depends(get_current_user_id)):
    try:
        rate_limiter.check_and_consume(user_id, "syndicate_invite", limit=10, window_seconds=60)
        return syndicate_service.invite_member(syndicate_id, user_id, req.target_user_id, ttl_hours=req.ttl_hours)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/syndicates/invites/{invite_id}/accept")
def api_accept_invite(invite_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.accept_invite(invite_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/syndicates/invites/{invite_id}/reject")
def api_reject_invite(invite_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.reject_invite(invite_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.delete("/api/syndicates/invites/{invite_id}")
def api_cancel_invite(invite_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.cancel_invite(invite_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/syndicates/{syndicate_id}/leave")
def api_leave_syndicate(syndicate_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.leave_syndicate(syndicate_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/syndicates/{syndicate_id}/members/{player_id}/kick")
def api_kick_member(syndicate_id: str, player_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.kick_member(syndicate_id, user_id, player_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/syndicates/{syndicate_id}/leadership/transfer")
def api_transfer_leadership(syndicate_id: str, req: TransferLeadershipReq, user_id: str = Depends(get_current_user_id)):
    try:
        return syndicate_service.transfer_leadership(syndicate_id, user_id, req.new_leader_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/syndicates/{syndicate_id}/activity")
def api_list_syndicate_activity(syndicate_id: str, limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    try:
        return {"activity": syndicate_service.list_activity(syndicate_id, user_id, limit=limit, offset=offset)}
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/wanted")
def api_list_wanted(limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    return {"targets": wanted_service.list_wanted(limit=limit, offset=offset)}


@app.get("/api/wanted/me")
def api_wanted_me(user_id: str = Depends(get_current_user_id)):
    return wanted_service.get_wanted_status(user_id)


@app.get("/api/wanted/{player_id}")
def api_wanted_player(player_id: str, user_id: str = Depends(get_current_user_id)):
    return wanted_service.get_wanted_status(player_id)


@app.get("/api/bounties")
def api_list_bounties(limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    return {"targets": wanted_service.list_wanted(limit=limit, offset=offset)}


@app.post("/api/bounties/accept")
def api_accept_bounty(req: AcceptBountyReq, user_id: str = Depends(get_current_user_id)):
    try:
        return bounty_service.accept_contract(user_id, req.target_user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/bounties/my-contracts")
def api_my_bounties(limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    return {"contracts": bounty_service.list_my_contracts(user_id, limit=limit, offset=offset)}


@app.post("/api/bounties/{contract_id}/claim")
def api_claim_bounty(contract_id: str, req: ClaimBountyReq, user_id: str = Depends(get_current_user_id)):
    try:
        rate_limiter.check_and_consume(user_id, "bounty_claim", limit=10, window_seconds=60)
        return bounty_service.claim_contract(contract_id, user_id, req.combat_evidence)
    except Exception as exc:
        _handle_domain_err(exc)


# ---------------- Phase 5.3: Server-Authoritative PvP Duels ----------------
class CreateDuelReq(BaseModel):
    defender_id: str
    ttl_minutes: int = 15


@app.post("/api/pvp/duels")
def api_create_duel(req: CreateDuelReq, user_id: str = Depends(get_current_user_id)):
    try:
        rate_limiter.check_and_consume(user_id, "pvp_duel_create", limit=10, window_seconds=60)
        return pvp_service.create_duel(user_id, req.defender_id, ttl_minutes=req.ttl_minutes)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/pvp/duels/{duel_id}/accept")
def api_accept_duel(duel_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return pvp_service.accept_duel(duel_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.post("/api/pvp/duels/{duel_id}/resolve")
def api_resolve_duel(duel_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return pvp_service.resolve_duel(duel_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/pvp/duels/{duel_id}")
def api_get_duel(duel_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        return pvp_service.get_duel(duel_id, user_id)
    except Exception as exc:
        _handle_domain_err(exc)


# ---------------- Phase 5.4 & 5.5: Syndicate Milestones & Season Pass ----------------
class SeasonXpClaimReq(BaseModel):
    event_type: str
    event_id: str


@app.post("/api/syndicates/{syndicate_id}/milestones/{milestone_level}/claim")
def api_claim_syndicate_milestone(syndicate_id: str, milestone_level: int, user_id: str = Depends(get_current_user_id)):
    try:
        return season_prestige_service.claim_syndicate_milestone(syndicate_id, user_id, milestone_level)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/season/progress")
def api_season_progress(user_id: str = Depends(get_current_user_id)):
    return season_pass_service.get_progress(user_id)


@app.post("/api/season/xp/claim")
def api_claim_season_xp(req: SeasonXpClaimReq, user_id: str = Depends(get_current_user_id)):
    try:
        rate_limiter.check_and_consume(user_id, "season_xp_claim", limit=20, window_seconds=60)
        return season_pass_service.record_verified_season_xp(user_id, req.event_type, req.event_id)
    except Exception as exc:
        _handle_domain_err(exc)


# ---------------- Phase 9: Observability & Read-Only Admin Ops ----------------
@app.get("/api/ops/health")
def api_ops_health():
    return observability_service.get_subsystem_health()


@app.get("/api/admin/integrity")
def api_admin_integrity(user_id: str = Depends(get_current_user_id)):
    try:
        return admin_ops_service.get_integrity_report(user_id)
    except Exception as exc:
        _handle_domain_err(exc)


@app.get("/api/admin/audit")
def api_admin_audit(limit: int = 50, offset: int = 0, user_id: str = Depends(get_current_user_id)):
    try:
        return admin_ops_service.get_audit_summary(user_id, limit=limit, offset=offset)
    except Exception as exc:
        _handle_domain_err(exc)
