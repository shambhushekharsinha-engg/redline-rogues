"""
REDLINE ROGUES v6.0 ULTRA — Telegram Bot with Dynamic UI Card Images & Full RBAC.

Permission Tiers:
  • SUDO  (Owner Full Rights — configured via SUDO_IDS in .env or DB role='sudo'):
      /sudo, /addadmin, /deladmin, /listadmins, /toggleads, /toggleshop, /maint,
      /grant, /deduct, /setstage, /ban, /unban, /shadowban, /stats, /broadcast, /exportdb
  • ADMIN (Partial Rights — promoted by Sudo via /addadmin):
      /admin, /userinfo, /gift (capped!), /warn, /mute, /unmute, /auditlog
  • USER  (All Player Commands):
      /start, /play, /profile, /garage, /cars, /armory, /daily, /crates, /ops,
      /mutator, /leaderboard, /city, /squad, /invite, /backup, /myid, /help, /paysupport
"""
import asyncio
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Set

from dotenv import load_dotenv
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, MenuButtonWebApp, Update, WebAppInfo
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))
sys.path.insert(0, str(PROJECT_ROOT / "bot"))

from auth import create_magic_link_token, generate_transfer_code  # noqa: E402
from campaign_loader import CampaignStore  # noqa: E402
from database import ADMIN_GIFT_CAPS, CRATE_TABLE, CURRENCIES, Database  # noqa: E402
import anti_bot  # noqa: E402
import ui_cards  # noqa: E402

load_dotenv(PROJECT_ROOT / "backend" / ".env")
load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8000").rstrip("/")
SUDO_IDS: Set[str] = {s.strip() for s in os.getenv("SUDO_IDS", "").split(",") if s.strip()}

db = Database()
campaign = CampaignStore()


# ===========================================================================
# Helpers: Role Resolution, Guards, Formatting & Photo UI Sender
# ===========================================================================
def get_role(tg_id: int) -> str:
    return db.resolve_role(str(tg_id), SUDO_IDS)


def is_sudo(tg_id: int) -> bool:
    return get_role(tg_id) == "sudo"


def is_admin_or_sudo(tg_id: int) -> bool:
    return get_role(tg_id) in ("sudo", "admin")


def get_or_create_tg_user(tg_user, ref_code=None):
    tg_id = str(tg_user.id)
    ident = db.find_identity("telegram", tg_id)
    if ident:
        return db.get_user_bundle(ident["user_id"])
    name = tg_user.first_name or tg_user.username or "RogueRunner"
    return db.create_user(
        runner_name=name,
        provider="telegram",
        provider_user_id=tg_id,
        referral_code_used=ref_code,
    )


def check_access_block(bundle: dict, tg_id: int) -> str:
    """Returns a blocking message if user is banned, muted, or maintenance is ON. Sudo bypasses."""
    if is_sudo(tg_id):
        return ""
    cfg = db.get_remote_config()
    if cfg.get("maintenance_mode"):
        return "🔧 **Redline Rogues is currently under quick maintenance.** Check back in a few minutes!"
    u = bundle["user"]
    if u.get("is_banned"):
        return f"🚫 **Your account is suspended.** Reason: {u.get('ban_reason') or 'Policy violation'}."
    muted_until = u.get("muted_until")
    if muted_until and muted_until > datetime.now(timezone.utc).isoformat():
        return f"🔇 **You are temporarily muted** until `{muted_until[:16]} UTC`."
    return ""


def format_pouch(u: dict) -> str:
    return (
        f"🪙 {u['coins']} | ⚙️ {u['scrap']} | ⚡ {u['nitro_cores']} | "
        f"🔑 {u['cipher_keys']} | ♦️ {u['syndicate_chips']} | 📜 {u['blueprints']}"
    )


def format_rewards_line(r: dict) -> str:
    icons = {"coins": "🪙", "scrap": "⚙️", "nitro_cores": "⚡", "cipher_keys": "🔑", "syndicate_chips": "♦️", "blueprints": "📜"}
    return "  ".join(f"+{v} {icons.get(k, k)}" for k, v in r.items() if v)


def is_https_frontend() -> bool:
    return FRONTEND_URL.lower().startswith("https://")


def dual_launch_rows(url: str, mini_label: str = "📱 Play Inside Telegram (Mini App)", browser_label: str = "🌐 Open Complete 3D Web (Browser)"):
    """Gives every player the choice: native fullscreen Telegram Mini App OR full Chrome/Safari Browser!"""
    rows = []
    if is_https_frontend():
        rows.append([InlineKeyboardButton(mini_label, web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(browser_label, url=url)])
    return rows


def _active_chapter_stage_part(bundle: dict):
    g_pow = db.get_garage_power(bundle)
    u_rep = int(bundle["user"].get("rep_points", 0))
    for cid in campaign.chapter_ids:
        ch = campaign.chapters_by_id[cid]
        if cid > 1 and g_pow < int(ch.get("min_garage_power", 5)) and u_rep < int(ch.get("min_rep", 0)):
            break
        n_st = campaign.get_stage_count(cid)
        for sid in range(1, n_st + 1):
            st = campaign.get_stage(cid, sid)
            if not st:
                continue
            done = [p["part_id"] for p in bundle["completed_parts"] if p["chapter_id"] == cid and p["stage_id"] == sid]
            if len(done) < st["total_parts"]:
                return cid, sid, campaign.get_next_part_id(done, cid, sid), len(done), st["total_parts"]
    last_st = campaign.get_stage(1, 5)
    return 1, 5, last_st["total_parts"], last_st["total_parts"], last_st["total_parts"]


def _active_stage_and_part(bundle: dict):
    _, sid, pid, done_cnt, tot = _active_chapter_stage_part(bundle)
    return sid, pid, done_cnt, tot


async def send_ui_card(target, photo_buf, caption: str, reply_markup=None, is_callback: bool = False):
    """Sends a new photo UI card on commands or smoothly edits media in-place on callbacks."""
    safe_cap = caption[:1015]
    try:
        if is_callback:
            media = InputMediaPhoto(media=photo_buf, caption=safe_cap, parse_mode="Markdown")
            await target.edit_message_media(media=media, reply_markup=reply_markup)
        else:
            await target.reply_photo(photo=photo_buf, caption=safe_cap, reply_markup=reply_markup, parse_mode="Markdown")
    except Exception:
        # Clean fallback if message was text-only or unchanged
        if is_callback:
            try:
                await target.edit_message_caption(caption=safe_cap, reply_markup=reply_markup, parse_mode="Markdown")
                return
            except Exception:
                pass
            await target.message.reply_photo(photo=photo_buf, caption=safe_cap, reply_markup=reply_markup, parse_mode="Markdown")
        else:
            await target.reply_text(safe_cap, reply_markup=reply_markup, parse_mode="Markdown")


def build_home_payload(bundle: dict, tg_id: int):
    u = bundle["user"]
    role = get_role(tg_id)
    chapter_id, stage_id, next_pid, done_cnt, total_cnt = _active_chapter_stage_part(bundle)
    ch_meta = campaign.chapters_by_id[chapter_id]
    part = campaign.get_part(next_pid, chapter_id, stage_id)
    mut = campaign.get_today_mutator()

    img = ui_cards.render_home_card(bundle, stage_id, part, done_cnt, total_cnt, mut, role=role, chapter_id=chapter_id)
    magic = create_magic_link_token(u["user_id"], target_part=next_pid, target_stage=stage_id, target_chapter=chapter_id)
    web_url = f"{FRONTEND_URL}/?token={magic}&chapter={chapter_id}&stage={stage_id}&part={next_pid}"

    caption = (
        f"🔥 **REDLINE ROGUES v9.0 — 50-Chapter Grand Saga**\n"
        f"🗺️ **Ch.{chapter_id}: {ch_meta['title']}** ({ch_meta['realm']})\n"
        f"📍 Next: **S{stage_id} P{next_pid} — {part['title']}**\n"
        f"⚡ Power: **{db.get_garage_power(bundle)}/250** • 🎒 {format_pouch(u)}"
    )

    rows = []
    if part["play_mode"] == "HYBRID":
        rows.append([InlineKeyboardButton(f"▶ Play Ch.{chapter_id} S{stage_id} P{next_pid} in Bot", callback_data=f"playc:{chapter_id}:{stage_id}:{next_pid}")])
        rows.extend(dual_launch_rows(web_url, "📱 Open 3D Mini App (In-Telegram)", "🌐 Open Complete 3D Web (Browser)"))
    else:
        rows.extend(dual_launch_rows(web_url, f"📱 Play 3D Ch.{chapter_id} S{stage_id} P{next_pid} (Mini App)", f"🌐 Open Full 3D Web (Browser)"))
        rows.append([InlineKeyboardButton("🔄 Refresh Progress", callback_data="home")])
    rows.append([
        InlineKeyboardButton("🗺️ 50 Chapters", callback_data="chapters:1"),
        InlineKeyboardButton("📋 Daily Ops", callback_data="dailyops"),
        InlineKeyboardButton("🏆 104W Pass", callback_data="season"),
    ])

    rows.append([
        InlineKeyboardButton("🎁 Daily", callback_data="daily"),
        InlineKeyboardButton("🔧 Garage", callback_data="garage"),
        InlineKeyboardButton("📦 Crates", callback_data="crates"),
    ])
    rows.append([
        InlineKeyboardButton("🏎️ Cars", callback_data="cars"),
        InlineKeyboardButton("🔫 Armory", callback_data="armory"),
        InlineKeyboardButton("🏆 Ranks", callback_data="leaderboard"),
    ])
    rows.append([
        InlineKeyboardButton("🤝 Co-Op", callback_data="squad"),
        InlineKeyboardButton("👥 Crew", callback_data="referral"),
        InlineKeyboardButton("☁️ Backup", callback_data="transfer"),
    ])
    if role == "sudo":
        rows.append([InlineKeyboardButton("👑 SUDO OWNER CONSOLE", callback_data="sudo_panel")])
    elif role == "admin":
        rows.append([InlineKeyboardButton("🛡️ ADMIN MOD CONSOLE", callback_data="admin_panel")])
    return img, caption, InlineKeyboardMarkup(rows)


# ===========================================================================
# ALL USER COMMANDS (18 Commands)
# ===========================================================================
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ref_code = None
    if context.args and context.args[0].startswith("ref_"):
        ref_code = context.args[0].replace("ref_", "", 1)
    bundle = get_or_create_tg_user(update.effective_user, ref_code=ref_code)
    blk = check_access_block(bundle, update.effective_user.id)
    if blk:
        await update.message.reply_text(blk, parse_mode="Markdown")
        return
    img, cap, kb = build_home_payload(bundle, update.effective_user.id)
    await send_ui_card(update.message, img, cap, kb, is_callback=False)


async def cmd_play(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    blk = check_access_block(bundle, update.effective_user.id)
    if blk:
        await update.message.reply_text(blk, parse_mode="Markdown")
        return
    chapter_id, stage_id, next_pid, _, _ = _active_chapter_stage_part(bundle)
    part = campaign.get_part(next_pid, chapter_id, stage_id)
    img = ui_cards.render_mission_card(stage_id, part, chapter_id=chapter_id)
    magic = create_magic_link_token(bundle["user"]["user_id"], target_part=next_pid, target_stage=stage_id, target_chapter=chapter_id)
    url = f"{FRONTEND_URL}/?token={magic}&chapter={chapter_id}&stage={stage_id}&part={next_pid}"
    if part["play_mode"] == "HYBRID":
        rows = [[InlineKeyboardButton(c["label"], callback_data=f"choosec:{chapter_id}:{stage_id}:{next_pid}:{c['id']}")] for c in part.get("choices", [])]
        rows.extend(dual_launch_rows(url, "📱 Open 3D Mini App", "🌐 Open Full Browser"))
        rows.append([InlineKeyboardButton("🏠 Command Center", callback_data="home")])
        cap = f"📡 **Ch.{chapter_id} S{stage_id} P{next_pid}: {part['title']}**\n💬 **{part['speaker']}:** «{part['dialogue']}»"
        await send_ui_card(update.message, img, cap, InlineKeyboardMarkup(rows))
    else:
        rows = dual_launch_rows(url, f"📱 Play 3D Ch.{chapter_id} S{stage_id} P{next_pid} (Mini App)", "🌐 Open Complete 3D Web (Browser)")
        rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
        cap = f"🔥 **3D Action Mission — Ch.{chapter_id} S{stage_id} P{next_pid}**\n🎁 {format_rewards_line(part['rewards'])}"
        await send_ui_card(update.message, img, cap, InlineKeyboardMarkup(rows))


async def cmd_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    u = bundle["user"]
    car = campaign.vehicles_by_id.get(u["equipped_car"], campaign.catalog["vehicles"][0])
    wp = campaign.weapons_by_id.get(u["equipped_weapon"], campaign.catalog["weapons"][0])
    img = ui_cards.render_profile_card(bundle, car, wp, role=get_role(update.effective_user.id))
    cap = f"🪪 **Runner License — {u['runner_name']}**\n🎒 {format_pouch(u)}\n🔗 Invite Code: `{u['referral_code']}`"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔧 Garage", callback_data="garage"), InlineKeyboardButton("🏠 Home", callback_data="home")]])
    await send_ui_card(update.message, img, cap, kb)


async def cmd_garage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    u = bundle["user"]
    car = campaign.vehicles_by_id.get(u["equipped_car"], campaign.catalog["vehicles"][0])
    wp = campaign.weapons_by_id.get(u["equipped_weapon"], campaign.catalog["weapons"][0])
    img = ui_cards.render_garage_card(bundle, car, wp)
    g = bundle["garage"]
    cap = (
        f"🔧 **Kiran's Garage** — {car['name']}\n"
        f"Engine Lv.{g['engine_lv']} • Nitro Lv.{g['nitro_lv']} • Armor Lv.{g['armor_lv']} • Tires Lv.{g['tires_lv']} • Scope Lv.{g['scope_lv']}\n"
        f"🎒 {format_pouch(u)}"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⬆️ Engine", callback_data="upg:engine"), InlineKeyboardButton("⬆️ Nitro", callback_data="upg:nitro")],
        [InlineKeyboardButton("⬆️ Armor", callback_data="upg:armor"), InlineKeyboardButton("⬆️ Tires", callback_data="upg:tires")],
        [InlineKeyboardButton("⬆️ Scope", callback_data="upg:scope"), InlineKeyboardButton("🏎️ Cars", callback_data="cars")],
        [InlineKeyboardButton("🔫 Armory", callback_data="armory"), InlineKeyboardButton("🏠 Home", callback_data="home")],
    ])
    await send_ui_card(update.message, img, cap, kb)


async def cmd_cars(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    await _send_cars_view(update.message, bundle, is_callback=False)


async def _send_cars_view(target, bundle: dict, is_callback: bool):
    u = bundle["user"]
    owned = bundle["garage"].get("unlocked_cars", ["kestrel_gt"])
    car = campaign.vehicles_by_id.get(u["equipped_car"], campaign.catalog["vehicles"][0])
    wp = campaign.weapons_by_id.get(u["equipped_weapon"], campaign.catalog["weapons"][0])
    img = ui_cards.render_garage_card(bundle, car, wp)
    lines = ["🏎️ **3D Vehicle Showroom** (Zero Real Cash — Coins & Blueprints)"]
    rows = []
    for v in campaign.catalog["vehicles"]:
        is_own = v["car_id"] in owned
        is_eq = u["equipped_car"] == v["car_id"]
        status = "✅ EQUIPPED" if is_eq else ("🔓 OWNED" if is_own else "🔒 " + ", ".join(f"{val} {k}" for k, val in v["cost"].items() if val))
        lines.append(f"• **{v['name']}** ({v['class']}) — {status}")
        if not is_eq:
            act = "equip" if is_own else "unlock"
            rows.append([InlineKeyboardButton(f"{'Equip' if is_own else 'Unlock'} {v['name']}", callback_data=f"car:{act}:{v['car_id']}")])
    rows.append([InlineKeyboardButton("🔧 Garage", callback_data="garage"), InlineKeyboardButton("🏠 Home", callback_data="home")])
    await send_ui_card(target, img, "\n".join(lines), InlineKeyboardMarkup(rows), is_callback=is_callback)


async def cmd_armory(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    await _send_armory_view(update.message, bundle, is_callback=False)


async def _send_armory_view(target, bundle: dict, is_callback: bool):
    u = bundle["user"]
    owned = bundle["garage"].get("unlocked_weapons", ["ghost_pistol"])
    car = campaign.vehicles_by_id.get(u["equipped_car"], campaign.catalog["vehicles"][0])
    wp = campaign.weapons_by_id.get(u["equipped_weapon"], campaign.catalog["weapons"][0])
    img = ui_cards.render_garage_card(bundle, car, wp)
    lines = ["🔫 **Tactical Armory** (Sniper & Vehicle Gunner Loadout)"]
    rows = []
    for w in campaign.catalog["weapons"]:
        is_own = w["weapon_id"] in owned
        is_eq = u["equipped_weapon"] == w["weapon_id"]
        status = "✅ EQUIPPED" if is_eq else ("🔓 OWNED" if is_own else "🔒 " + ", ".join(f"{val} {k}" for k, val in w["cost"].items() if val))
        lines.append(f"• **{w['name']}** (DMG {w['stats']['damage']}, Mag {w['stats']['mag_size']}) — {status}")
        if not is_eq:
            act = "equip" if is_own else "unlock"
            rows.append([InlineKeyboardButton(f"{'Equip' if is_own else 'Unlock'} {w['name']}", callback_data=f"wp:{act}:{w['weapon_id']}")])
    rows.append([InlineKeyboardButton("🔧 Garage", callback_data="garage"), InlineKeyboardButton("🏠 Home", callback_data="home")])
    await send_ui_card(target, img, "\n".join(lines), InlineKeyboardMarkup(rows), is_callback=is_callback)


async def cmd_daily(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    img = ui_cards.render_daily_card(bundle["user"]["login_streak"], campaign.catalog["daily_streak_rewards"])
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🎁 Claim Today's Free Loot", callback_data="daily_claim")], [InlineKeyboardButton("🏠 Home", callback_data="home")]])
    await send_ui_card(update.message, img, f"🎁 **7-Day Street Check-In** (Current Streak: Day {bundle['user']['login_streak']})", kb)


async def cmd_crates(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    img = ui_cards.render_crate_card(bundle["user"]["cipher_keys"])
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔓 Open Contraband Crate (1 🔑)", callback_data="crate_open")], [InlineKeyboardButton("🏠 Home", callback_data="home")]])
    await send_ui_card(update.message, img, f"📦 **Harbor Contraband Crate** • You hold **{bundle['user']['cipher_keys']} 🔑 Cipher Keys**.", kb)



async def cmd_heists(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    u = bundle["user"]
    cleared = {h["heist_id"] for h in bundle.get("heist_clears", [])}
    lines = ["🏙️ **GTA Open-City Multi-Phase Adventure Heists** (10–18 mins each):"]
    rows = []
    for h in campaign.adventure_heists["heists"]:
        done_tag = "✅" if h["heist_id"] in cleared else "🔥"
        lines.append(f"• {done_tag} **{h['name']}** ({h['difficulty']}, ~{h['est_minutes']}m) — {format_rewards_line(h['rewards'])}")
        magic = create_magic_link_token(u["user_id"], target_part=1, target_stage=h["stage_req"])
        url = f"{FRONTEND_URL}/?token={magic}&heist={h['heist_id']}"
        rows.append([InlineKeyboardButton(f"📱 {h['name'][:22]}", web_app=WebAppInfo(url=url)), InlineKeyboardButton("🌐 Web", url=url)] if is_https_frontend() else [InlineKeyboardButton(f"🌐 {h['name'][:30]}", url=url)])
    rows.append([InlineKeyboardButton("🏠 Command Center", callback_data="home")])
    await update.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")



async def cmd_browser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    u = bundle["user"]
    cid, sid, pid, _, _ = _active_chapter_stage_part(bundle)
    magic = create_magic_link_token(u["user_id"], target_part=pid, target_stage=sid, target_chapter=cid)
    url = f"{FRONTEND_URL}/?token={magic}&chapter={cid}&stage={sid}&part={pid}"
    rows = dual_launch_rows(url, "📱 Launch Fullscreen Inside Telegram (Mini App)", "🌐 Open Complete 3D Game in Web Browser")
    rows.append([InlineKeyboardButton("🏠 Command Center", callback_data="home")])
    await update.message.reply_text(
        f"🌐 **Choose Your 3D Experience — Redline Rogues v9.0**\n\n"
        f"• **Telegram Mini App:** Instant fullscreen play without leaving Telegram.\n"
        f"• **Full Web Browser (Chrome / Safari / PC):** Wide-screen 60 FPS WebGL with keyboard & mouse support.\n\n"
        f"☁️ Your account (`{u['runner_name']}`), 50 Chapters, 20 Cars & Wallet stay **100% synced live** across both!",
        reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown",
    )


def _chapters_payload(bundle: dict, arc_id: int = 1):
    arc_id = max(1, min(5, arc_id))
    g_pow = db.get_garage_power(bundle)
    u_rep = int(bundle["user"].get("rep_points", 0))
    arc_chs = [c for c in campaign.year1_saga["chapters"] if int(c.get("arc_id", 1)) == arc_id]
    arc_name = arc_chs[0]["arc_name"] if arc_chs else f"Arc {arc_id}"
    lines = [f"🗺️ **50-Chapter Grand Saga — {arc_name}**", f"⚡ Your Garage Power: **{g_pow}/250** • Rep: **🏆 {u_rep}**\n"]
    rows = []
    for c in arc_chs:
        cid = c["chapter_id"]
        ok = cid == 1 or g_pow >= int(c.get("min_garage_power", 5)) or u_rep >= int(c.get("min_rep", 0))
        icon = "🔓" if ok else "🔒"
        haz = str(c.get("signature_mechanic", "")).replace("_", " ").title()
        lines.append(f"{icon} **Ch.{cid}: {c['title']}** ({c['stages']} Stages) — Boss: _{c['boss']}_ • {haz}")
    # Arc navigation row
    rows.append([InlineKeyboardButton(f"{'• ' if a == arc_id else ''}Arc {a}", callback_data=f"chapters:{a}") for a in range(1, 6)])
    first_c = arc_chs[0]["chapter_id"] if arc_chs else 1
    magic = create_magic_link_token(bundle["user"]["user_id"], target_part=1, target_stage=1, target_chapter=first_c)
    url = f"{FRONTEND_URL}/?token={magic}&chapter={first_c}&stage=1&part=1"
    rows.extend(dual_launch_rows(url, f"📱 Launch Arc {arc_id} in Mini App", f"🌐 Open Arc {arc_id} in Full Browser"))
    rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


async def cmd_chapters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    arc = int(context.args[0]) if (context.args and context.args[0].isdigit()) else 1
    txt, kb = _chapters_payload(bundle, arc)
    await update.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")


def _dailyops_payload(bundle: dict):
    st = db.get_daily_ops_status(bundle["user"]["user_id"], campaign.catalog.get("daily_operations", []))
    lines = [f"📋 **Daily Operations Board ({st['date']})** — Complete for +200 Rep & Rare Loot:\n"]
    rows = []
    for op in st["operations"]:
        ico = "✅" if op["claimed"] else ("🎁" if op["ready"] else "⏳")
        lines.append(f"{ico} **{op['title']}** ({op['progress']}/{op['target']}) — _{op['desc']}_\n   Loot: {format_rewards_line(op['rewards'])}")
        if op["ready"]:
            rows.append([InlineKeyboardButton(f"🎁 Claim: {op['title']}", callback_data=f"doclaim:{op['op_key']}")])
    rows.append([InlineKeyboardButton("🔄 Refresh", callback_data="dailyops"), InlineKeyboardButton("🏠 Home", callback_data="home")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


async def cmd_dailyops(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    txt, kb = _dailyops_payload(bundle)
    await update.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")


def _season_payload(bundle: dict):
    rep = int(bundle["user"].get("rep_points", 0))
    claimed = set(bundle.get("season_claims", []))
    weeks = campaign.catalog.get("season_pass_52w", [])
    unlocked = [w for w in weeks if rep >= w["rep_required"]]
    claimable = [w for w in unlocked if w["week"] not in claimed]
    lines = [
        f"🏆 **104-Week (2-Year) Free Mastery Pass**",
        f"Your Rep: **🏆 {rep}** • Unlocked: **{len(unlocked)}/{len(weeks)} Weeks** • Claimed: **{len(claimed)}**\n",
    ]
    rows = []
    for w in claimable[:5]:
        lines.append(f"🎁 **Week {w['week']}: {w['title']}** — {format_rewards_line(w['rewards'])}")
        rows.append([InlineKeyboardButton(f"🎁 Claim Week {w['week']}", callback_data=f"spclaim:{w['week']}")])
    if not claimable:
        nxt = next((w for w in weeks if rep < w["rep_required"]), None)
        if nxt:
            lines.append(f"Next milestone: **Week {nxt['week']} ({nxt['title']})** at **🏆 {nxt['rep_required']} Rep**.")
    rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


async def cmd_season(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    txt, kb = _season_payload(bundle)
    await update.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")


async def cmd_endless(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    u = bundle["user"]
    eb = bundle.get("endless_best") or {}
    magic = create_magic_link_token(u["user_id"], target_part=1, target_stage=1, target_chapter=1)
    url_r = f"{FRONTEND_URL}/?token={magic}&endless=endless_race"
    url_s = f"{FRONTEND_URL}/?token={magic}&endless=endless_siege"
    rows = (
        dual_launch_rows(url_r, "📱 Endless Highway (Mini App)", "🌐 Endless Highway (Full Browser)")
        + dual_launch_rows(url_s, "📱 Endless Siege (Mini App)", "🌐 Endless Siege (Full Browser)")
        + [[InlineKeyboardButton("🏠 Home", callback_data="home")]]
    )
    await update.message.reply_text(
        f"♾️ **Endless Mastery Modes — Unlimited 1–2 Year Grind**\n\n"
        f"🛣️ **Endless Redline Highway** — Your Best: **{eb.get('endless_race', 0)}m**\n"
        f"🎯 **Endless Tactical Siege** — Your Best: **{eb.get('endless_siege', 0)} Waves**\n\n"
        f"Play inside Telegram Mini App or launch in your full Web Browser!",
        reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown",
    )

async def cmd_ops(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    u = bundle["user"]
    magic = create_magic_link_token(u["user_id"], target_part=1, target_stage=1)
    url = f"{FRONTEND_URL}/?token={magic}"
    lines = ["🗺️ **Repeatable Syndicate Ops** (Farm Coins, Scrap & Blueprints in 3D Browser):"]
    for op in campaign.ch01_ops["contracts"]:
        lines.append(f"• **{op['title']}** ({op['web_mode'].upper()}) — {format_rewards_line(op['rewards'])}")
    kb = InlineKeyboardMarkup(dual_launch_rows(url, "📱 Launch Ops (Telegram Mini App)", "🌐 Open Ops in Full Browser") + [[InlineKeyboardButton("🏠 Home", callback_data="home")]])
    await update.message.reply_text("\n".join(lines), reply_markup=kb, parse_mode="Markdown")


async def cmd_mutator(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mut = campaign.get_today_mutator()
    await update.message.reply_text(
        f"⚡ **Today's Global Daily Mutator**\n\n🔥 **{mut['name']}**\n_{mut['desc']}_\n\nApplies automatically to both Telegram Bot & 3D Browser missions!",
        parse_mode="Markdown",
    )


async def cmd_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lb = db.get_leaderboard(15)
    img = ui_cards.render_leaderboard_card(lb)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Refresh", callback_data="leaderboard"), InlineKeyboardButton("🏠 Home", callback_data="home")]])
    await send_ui_card(update.message, img, "🏆 **Redline Rogues Global Rankings** — Top Runners & Top Virtual Cities (by Avg Rep).", kb)


async def cmd_city(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cities = ["Mumbai, IN", "Delhi, IN", "Patna, IN", "São Paulo, BR", "Jakarta, ID", "Istanbul, TR", "Manila, PH", "Tokyo, JP"]
    rows = [[InlineKeyboardButton(c, callback_data=f"setcity:{c}")] for c in cities]
    rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
    await update.message.reply_text("🌍 **Pick Your Virtual City Hub** (Zero real GPS used):", reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")


async def cmd_squad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "RR-" + "".join(random.choice(alphabet) for _ in range(4))
    magic = create_magic_link_token(bundle["user"]["user_id"], target_part=19, target_stage=1)
    url = f"{FRONTEND_URL}/?token={magic}&squad={code}"
    kb = InlineKeyboardMarkup(dual_launch_rows(url, "📱 Enter Squad (Telegram Mini App)", "🌐 Enter Squad in Full Browser") + [[InlineKeyboardButton("🏠 Home", callback_data="home")]])
    await update.message.reply_text(
        f"🤝 **Dual Mode Co-Op Room Created!**\nSquad Code: `{code}`\nShare this code with a friend—one plays **Driver**, one plays **Gunner** live!",
        reply_markup=kb, parse_mode="Markdown",
    )


async def cmd_invite(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    r = bundle["referrals"]
    bot_me = await context.bot.get_me()
    ref_link = f"https://t.me/{bot_me.username}?start=ref_{r['code']}"
    tiers = "\n".join(f"• Tier {t['tier']} ({t['friends_required']} verified): {t['label']} {'✅' if t['tier'] in r['claimed_tiers'] else ''}" for t in campaign.catalog["referral_tiers"])
    rows = [
        [InlineKeyboardButton(f"Claim Tier {t['tier']}", callback_data=f"refclaim:{t['tier']}")]
        for t in campaign.catalog["referral_tiers"]
        if t["tier"] not in r["claimed_tiers"] and r["verified_active"] >= t["friends_required"]
    ]
    rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
    await update.message.reply_text(
        f"👥 **Recruit Your Redline Crew**\n🔗 Your Link: `{ref_link}`\nCode: `{r['code']}`\n"
        f"Invited: **{r['total_invited']}** • Verified Active (3+ parts): **{r['verified_active']}**\n\n{tiers}",
        reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown",
    )


async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    code, exp = generate_transfer_code()
    db.save_transfer_code(bundle["user"]["user_id"], code, exp)
    await update.message.reply_text(
        f"☁️ **Cloud Backup & Play Store Transfer Code**\nCode: `{code}` _(15 mins, 1-time use)_\n"
        f"Use this inside the 3D Browser Account tab or our future Google Play Android app to migrate 100% of your progress!",
        parse_mode="Markdown",
    )


async def cmd_myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    role = get_role(u.id)
    await update.message.reply_text(
        f"🆔 Your Telegram ID: `{u.id}`\nRole: **{role.upper()}**\n_(Owner: add this number to `SUDO_IDS` in `backend/.env` for full Sudo rights.)_",
        parse_mode="Markdown",
    )


async def cmd_paysupport(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🛡️ **Redline Rogues Support & Fair-Play Policy**\n\n"
        "• Free-to-play launch with zero forced ads.\n"
        "• Coins, Scrap, Nitro Cores, Cipher Keys, Syndicate Chips, and Blueprints are strictly virtual items with zero real-money cash value.\n"
        "• Use `/backup` anytime to generate a 1-time Cloud Transfer Code.",
        parse_mode="Markdown",
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    role = get_role(update.effective_user.id)
    txt = (
        "📖 **REDLINE ROGUES — Player Commands**\n"
        "• `/start` — Command Center UI Dashboard\n"
        "• `/play` — Play Next Story Part (Bot or 3D Browser)\n"
        "• `/profile` — Visual Runner License Card\n"
        "• `/garage` — Visual Garage & Stat Upgrades\n"
        "• `/browser` — Open Full 3D Web (Telegram Mini App OR Web Browser)\n• `/chapters` — Browse 50 Chapters across 5 Story Arcs\n• `/dailyops` — 6 Rotating Daily Operations\n• `/season` — 104-Week Mastery Pass\n• `/endless` — Endless Highway & Tactical Siege\n• `/cars` — Unlock & Equip 20 Original 3D Vehicles\n"
        "• `/armory` — Unlock & Equip 15 Tactical Firearms\n"
        "• `/daily` — 7-Day Free Check-In Streak\n"
        "• `/crates` — Open Contraband Crates (Disclosed Odds)\n"
        "• `/ops` — Repeatable 3D Syndicate Ops\n"
        "• `/mutator` — Today's Global Mutator Bonus\n"
        "• `/leaderboard` — Top Runners & Top Virtual Cities\n"
        "• `/city` — Switch Virtual Global Hub (Zero GPS)\n"
        "• `/squad` — Create 2-Player Dual Mode Co-Op Room\n"
        "• `/invite` — Crew Invite Link & Anti-Farm Tiers\n"
        "• `/backup` — Cloud / Play Store Transfer Code\n"
        "• `/myid` — View Your Telegram ID & Role\n"
        "• `/paysupport` — Fair-Play & Support Info"
    )
    if role in ("admin", "sudo"):
        txt += (
            "\n\n🛡️ **ADMIN Commands (Partial Rights)**\n"
            "• `/admin` — Admin Telemetry Panel\n"
            "• `/userinfo <tg_id|name>` — Inspect Player & Ledger\n"
            "• `/gift <tg_id> <currency> <amt>` — Capped Support Gift\n"
            "• `/warn <tg_id> <reason>` — Issue Warning\n"
            "• `/mute <tg_id> <hours>` / `/unmute <tg_id>`\n"
            "• `/auditlog` — View Recent Staff Actions"
        )
    if role == "sudo":
        txt += (
            "\n\n👑 **SUDO Commands (Owner Full Rights)**\n"
            "• `/sudo` — Sudo Owner Console (Visual Panel + Toggles)\n"
            "• `/addadmin <tg_id>` / `/deladmin <tg_id>` / `/listadmins`\n"
            "• `/toggleads` / `/toggleshop` / `/maint <on|off>`\n"
            "• `/grant <tg_id> <cur> <amt>` / `/deduct <tg_id> <cur> <amt>`\n"
            "• `/setstage <tg_id> <stage> <part>` — Jump Player Progress\n"
            "• `/ban <tg_id> [reason]` / `/unban <tg_id>` / `/shadowban <tg_id>`\n"
            "• `/stats` — Live Global Economy & DAU Report\n"
            "• `/broadcast <msg>` — Rate-Limited Global Message\n"
            "• `/exportdb` — Download Live SQLite Backup to DM"
        )
    await update.message.reply_text(txt, parse_mode="Markdown")


# ===========================================================================
# ADMIN COMMANDS (Partial Rights — Accessible by Admin & Sudo)
# ===========================================================================
async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin_or_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    stats = db.get_global_stats()
    img = ui_cards.render_staff_panel_card(stats, "admin")
    caps_str = ", ".join(f"{k}≤{v}" for k, v in ADMIN_GIFT_CAPS.items())
    cap = f"🛡️ **Admin Mod Console (Partial Rights)**\nGift Caps: `{caps_str}`\nUse `/userinfo`, `/gift`, `/warn`, `/mute`, `/unmute`, `/auditlog`."
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📜 Audit Log", callback_data="staff_audit"), InlineKeyboardButton("🔄 Refresh", callback_data="admin_panel")],
        [InlineKeyboardButton("🏠 Home", callback_data="home")],
    ])
    await send_ui_card(update.message, img, cap, kb)


async def cmd_userinfo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin_or_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/userinfo <tg_id | runner_name | ref_code>`", parse_mode="Markdown")
        return
    b = db.find_user_by_tg_or_query(" ".join(context.args))
    if not b:
        await update.message.reply_text("❌ Player not found.")
        return
    u = b["user"]
    ledger_txt = "\n".join(f"  • {l['currency']} {l['delta']:+d} ({l['reason']})" for l in b.get("recent_ledger", [])[:5]) or "  None"
    await update.message.reply_text(
        f"🔎 **Player Inspection — {u['runner_name']}**\n"
        f"UUID: `{u['user_id']}` • Role: **{u['role'].upper()}**\n"
        f"City: {u['home_city']} • Rep: **{u['rep_points']}** • Parts Cleared: **{len(b['completed_parts'])}**\n"
        f"Banned: **{bool(u['is_banned'])}** • Shadowbanned: **{bool(u['is_shadowbanned'])}** • Warnings: **{u['warnings_count']}**\n"
        f"🎒 {format_pouch(u)}\n\n**Recent Ledger:**\n{ledger_txt}",
        parse_mode="Markdown",
    )


async def cmd_gift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    role = get_role(update.effective_user.id)
    if role not in ("admin", "sudo"):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    if len(context.args) < 3:
        await update.message.reply_text(f"Usage: `/gift <tg_id|name> <currency> <amount>`\nCurrencies: `{', '.join(CURRENCIES)}`", parse_mode="Markdown")
        return
    target, cur, amt_s = context.args[0], context.args[1], context.args[2]
    try:
        res = db.staff_adjust_currency(target, cur, int(amt_s), str(update.effective_user.id), role, reason="admin_gift")
        await update.message.reply_text(f"✅ Gifted **{amt_s} {cur}** to **{res['bundle']['user']['runner_name']}**!", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    role = get_role(update.effective_user.id)
    if role not in ("admin", "sudo"):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usage: `/warn <tg_id|name> <reason>`", parse_mode="Markdown")
        return
    try:
        res = db.warn_user(context.args[0], " ".join(context.args[1:]), str(update.effective_user.id), role)
        await update.message.reply_text(f"⚠️ Warned **{res['user']['runner_name']}** (Total Warnings: {res['user']['warnings_count']}).", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    role = get_role(update.effective_user.id)
    if role not in ("admin", "sudo"):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usage: `/mute <tg_id|name> <hours>`", parse_mode="Markdown")
        return
    try:
        hrs = max(1, min(720, int(context.args[1])))
        res = db.mute_user(context.args[0], hrs, str(update.effective_user.id), role)
        await update.message.reply_text(f"🔇 Muted **{res['user']['runner_name']}** for **{hrs}h**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_unmute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    role = get_role(update.effective_user.id)
    if role not in ("admin", "sudo"):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/unmute <tg_id|name>`", parse_mode="Markdown")
        return
    try:
        res = db.mute_user(context.args[0], 0, str(update.effective_user.id), role)
        await update.message.reply_text(f"🔊 Unmuted **{res['user']['runner_name']}**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_auditlog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin_or_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 Admin rights required.")
        return
    logs = db.get_audit_logs(12)
    lines = ["📜 **Recent Staff Audit Log:**"] + [
        f"• `{l['created_at'][:16]}` [{l['actor_role'].upper()}] `{l['action']}` → `{l['target_info']}`"
        for l in logs
    ]
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ===========================================================================
# SUDO COMMANDS (Owner Full Rights Only)
# ===========================================================================
def _sudo_keyboard(stats: dict):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"Ads: {'ON ✅' if stats['ads_enabled'] else 'OFF ❌'}", callback_data="sudo_toggle:ads_enabled"),
            InlineKeyboardButton(f"Shop: {'ON ✅' if stats['shop_enabled'] else 'OFF ❌'}", callback_data="sudo_toggle:shop_enabled"),
        ],
        [
            InlineKeyboardButton(f"Maint: {'ON ⚠️' if stats['maintenance_mode'] else 'OFF ✅'}", callback_data="sudo_toggle:maintenance_mode"),
            InlineKeyboardButton("👥 Staff List", callback_data="sudo_staff"),
        ],
        [
            InlineKeyboardButton("📜 Audit Log", callback_data="staff_audit"),
            InlineKeyboardButton("🔄 Refresh", callback_data="sudo_panel"),
        ],
        [InlineKeyboardButton("🏠 Home", callback_data="home")],
    ])


async def cmd_sudo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 Owner SUDO rights required. Add your `/myid` to `SUDO_IDS` in `backend/.env`.")
        return
    stats = db.get_global_stats()
    img = ui_cards.render_staff_panel_card(stats, "sudo")
    cap = "👑 **SUDO OWNER CONSOLE (Full Rights)**\nTap toggles below or use `/addadmin`, `/grant`, `/deduct`, `/setstage`, `/ban`, `/broadcast`, `/exportdb`."
    await send_ui_card(update.message, img, cap, _sudo_keyboard(stats))


async def cmd_addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/addadmin <telegram_id>`", parse_mode="Markdown")
        return
    try:
        res = db.set_role_by_tg_id(context.args[0], "admin", str(update.effective_user.id))
        await update.message.reply_text(f"🛡️ Promoted **{res['user']['runner_name']}** (`{context.args[0]}`) to **ADMIN** (Partial Rights).", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_deladmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/deladmin <telegram_id>`", parse_mode="Markdown")
        return
    try:
        res = db.set_role_by_tg_id(context.args[0], "user", str(update.effective_user.id))
        await update.message.reply_text(f"⬇️ Demoted **{res['user']['runner_name']}** (`{context.args[0]}`) back to **USER**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_listadmins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    staff = db.list_staff(SUDO_IDS)
    lines = ["👥 **Active Sudo & Admin Staff:**"] + [f"• **{s['role'].upper()}** — {s['runner_name']} (`{s['tg_id']}`)" for s in staff]
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def _toggle_flag_cmd(update: Update, key: str, label: str):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    cfg = db.get_remote_config()
    new_val = not bool(cfg.get(key, False))
    db.set_remote_config(key, new_val)
    db.log_audit(str(update.effective_user.id), "sudo", f"toggle_{key}", "global", {"value": new_val})
    await update.message.reply_text(f"⚡ **{label}** is now **{'ENABLED ✅' if new_val else 'DISABLED ❌'}** globally!", parse_mode="Markdown")


async def cmd_toggleads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _toggle_flag_cmd(update, "ads_enabled", "Rewarded Ads")


async def cmd_toggleshop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _toggle_flag_cmd(update, "shop_enabled", "Web Shop (UPI/PayPal)")


async def cmd_maint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if context.args and context.args[0].lower() in ("on", "off"):
        val = context.args[0].lower() == "on"
        db.set_remote_config("maintenance_mode", val)
        db.log_audit(str(update.effective_user.id), "sudo", "maintenance_mode", "global", {"value": val})
        await update.message.reply_text(f"🔧 **Maintenance Mode** set to **{'ON ⚠️' if val else 'OFF ✅'}**.", parse_mode="Markdown")
    else:
        await _toggle_flag_cmd(update, "maintenance_mode", "Maintenance Mode")


async def cmd_grant(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only (Admins use `/gift`).", parse_mode="Markdown")
        return
    if len(context.args) < 3:
        await update.message.reply_text(f"Usage: `/grant <tg_id|name> <currency> <amount>`\nCurrencies: `{', '.join(CURRENCIES)}`", parse_mode="Markdown")
        return
    try:
        amt = abs(int(context.args[2]))
        res = db.staff_adjust_currency(context.args[0], context.args[1], amt, str(update.effective_user.id), "sudo", reason="sudo_grant")
        await update.message.reply_text(f"👑 Granted **+{amt} {context.args[1]}** to **{res['bundle']['user']['runner_name']}**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_deduct(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if len(context.args) < 3:
        await update.message.reply_text("Usage: `/deduct <tg_id|name> <currency> <amount>`", parse_mode="Markdown")
        return
    try:
        amt = -abs(int(context.args[2]))
        res = db.staff_adjust_currency(context.args[0], context.args[1], amt, str(update.effective_user.id), "sudo", reason="sudo_deduct")
        await update.message.reply_text(f"👑 Deducted **{amt} {context.args[1]}** from **{res['bundle']['user']['runner_name']}**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_setstage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if len(context.args) < 3:
        await update.message.reply_text("Usage: `/setstage <tg_id|name> <stage 1|2> <part 1..65>`", parse_mode="Markdown")
        return
    try:
        res = db.sudo_set_stage_progress(context.args[0], int(context.args[1]), int(context.args[2]), str(update.effective_user.id))
        await update.message.reply_text(f"👑 Jumped **{res['user']['runner_name']}** to **Stage {context.args[1]} Part {context.args[2]}**!", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/ban <tg_id|name> [reason]`", parse_mode="Markdown")
        return
    reason = " ".join(context.args[1:]) or "Cheating / Abuse"
    try:
        res = db.ban_user(context.args[0], True, reason, str(update.effective_user.id), "sudo")
        await update.message.reply_text(f"🚫 Banned **{res['user']['runner_name']}**. Reason: {reason}", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/unban <tg_id|name>`", parse_mode="Markdown")
        return
    try:
        res = db.ban_user(context.args[0], False, "", str(update.effective_user.id), "sudo")
        await update.message.reply_text(f"✅ Unbanned **{res['user']['runner_name']}**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_shadowban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/shadowban <tg_id|name>` (hides player from leaderboards)", parse_mode="Markdown")
        return
    try:
        b = db.find_user_by_tg_or_query(context.args[0])
        if not b:
            raise ValueError("User not found")
        new_sb = not bool(b["user"]["is_shadowbanned"])
        res = db.shadowban_user(context.args[0], new_sb, str(update.effective_user.id))
        await update.message.reply_text(f"👻 Shadowban for **{res['user']['runner_name']}** is now **{'ON' if new_sb else 'OFF'}**.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    stats = db.get_global_stats()
    img = ui_cards.render_staff_panel_card(stats, "sudo")
    await send_ui_card(update.message, img, "📊 **Global Live Telemetry Snapshot**", _sudo_keyboard(stats))


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/broadcast <announcement text>`", parse_mode="Markdown")
        return
    msg_text = "📢 **REDLINE ROGUES ANNOUNCEMENT**\n\n" + " ".join(context.args)
    tg_ids = db.list_all_telegram_ids()
    sent, failed = 0, 0
    await update.message.reply_text(f"📡 Starting rate-limited broadcast to **{len(tg_ids)}** runners...", parse_mode="Markdown")
    for tid in tg_ids:
        try:
            await context.bot.send_message(chat_id=tid, text=msg_text, parse_mode="Markdown")
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)  # 20 msg/s safe cap under Telegram's 30 msg/s broadcast limit
    db.log_audit(str(update.effective_user.id), "sudo", "broadcast", f"{sent}_sent", {"failed": failed})
    await update.message.reply_text(f"✅ Broadcast finished: **{sent} delivered**, **{failed} unreachable**.", parse_mode="Markdown")


async def cmd_exportdb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not os.path.exists(db.db_path):
        await update.message.reply_text("❌ Database file not found.")
        return
    db.log_audit(str(update.effective_user.id), "sudo", "exportdb", db.db_path, {})
    with open(db.db_path, "rb") as f:
        await update.message.reply_document(document=f, filename="redline_rogues_backup.db", caption="🗄️ Live SQLite backup exported by SUDO.")



async def _send_visual_captcha(target, user_id: str, is_callback: bool = False):
    cap = anti_bot.generate_visual_captcha(difficulty=2)
    db.save_captcha_challenge(user_id, cap["challenge_id"], cap["answer"], cap["options"], cap["expires_in_sec"])
    rows = [
        [InlineKeyboardButton(opt, callback_data=f"capans:{cap['challenge_id']}:{opt}") for opt in cap["options"][:2]],
        [InlineKeyboardButton(opt, callback_data=f"capans:{cap['challenge_id']}:{opt}") for opt in cap["options"][2:4]],
        [InlineKeyboardButton("🔄 New Security Plate", callback_data="cap_new")],
    ]
    import io as _io
    await send_ui_card(
        target,
        _io.BytesIO(cap["png_bytes"]),
        "🛡️ **ANTI-BOT VISUAL VERIFICATION**\nRead the distorted 5-character Security Plate and tap the matching code (90s limit, 2 tries):",
        InlineKeyboardMarkup(rows),
        is_callback=is_callback,
    )


async def cmd_verify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bundle = get_or_create_tg_user(update.effective_user)
    await _send_visual_captcha(update.message, bundle["user"]["user_id"], is_callback=False)


async def cmd_forcecaptcha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 SUDO only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/forcecaptcha <tg_id|name>`", parse_mode="Markdown")
        return
    try:
        res = db.set_captcha_required(context.args[0], True, str(update.effective_user.id))
        await update.message.reply_text(
            f"🛡️ Visual CAPTCHA lock forced on **{res['user']['runner_name']}**. They must pass `/verify` before claiming loot.",
            parse_mode="Markdown",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")


async def cmd_antibotlog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin_or_sudo(update.effective_user.id):
        await update.message.reply_text("🚫 Admin/Sudo rights required.")
        return
    logs = db.get_antibot_logs(12)
    lines = ["🛡️ **Recent Anti-Autoscript / CAPTCHA Events:**"] + [
        f"• `{l['created_at'][:16]}` **{l.get('runner_name') or 'User'}** — `{l['event_type']}` (risk {l['risk_delta']:+d}) {l.get('details') or ''}"
        for l in logs
    ]
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ===========================================================================
# INTERACTIVE CALLBACK ROUTER (Visual Photo Card In-Place Edits)
# ===========================================================================
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tg_id = query.from_user.id
    bundle = get_or_create_tg_user(query.from_user)
    blk = check_access_block(bundle, tg_id)
    if blk:
        await query.message.reply_text(blk, parse_mode="Markdown")
        return

    user_id = bundle["user"]["user_id"]
    data = query.data or "home"


    if data == "cap_new":
        await _send_visual_captcha(query, user_id, is_callback=True)
        return

    if data.startswith("capans:"):
        _, cid, guess = data.split(":", 2)
        res = db.verify_captcha_challenge(user_id, cid, guess)
        if res["verified"]:
            bundle = db.get_user_bundle(user_id)
            img, cap_txt, kb = build_home_payload(bundle, tg_id)
            await send_ui_card(query, img, "✅ **Human Verified!** Security lock cleared.\n" + cap_txt, kb, is_callback=True)
        else:
            await query.message.reply_text(f"❌ {res['reason']} Tap `/verify` for a new plate.", parse_mode="Markdown")
        return

    if data == "home":
        img, cap, kb = build_home_payload(bundle, tg_id)
        await send_ui_card(query, img, cap, kb, is_callback=True)
        return


    if data.startswith("chapters:"):
        arc_id = int(data.split(":")[1])
        txt, kb = _chapters_payload(bundle, arc_id)
        await query.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")
        return

    if data == "dailyops":
        txt, kb = _dailyops_payload(bundle)
        await query.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")
        return

    if data.startswith("doclaim:"):
        op_key = data.split(":", 1)[1]
        spec = campaign.daily_ops_by_key.get(op_key)
        try:
            res = db.claim_daily_op(user_id, spec, campaign.catalog.get("daily_operations", []))
            await query.message.reply_text(f"🎉 Daily Op Claimed: {format_rewards_line(res['awarded'])} (+200 Rep)!")
        except ValueError as e:
            await query.message.reply_text(f"❌ {e}")
        return

    if data == "season":
        txt, kb = _season_payload(bundle)
        await query.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")
        return

    if data.startswith("spclaim:"):
        wk = int(data.split(":")[1])
        spec = campaign.season_pass_by_week.get(wk)
        try:
            res = db.claim_season_pass_week(user_id, spec)
            await query.message.reply_text(f"🏆 Week {wk} ({res['title']}) Claimed: {format_rewards_line(res['awarded'])}!")
        except ValueError as e:
            await query.message.reply_text(f"❌ {e}")
        return

    if data.startswith("playc:"):
        _, ch_s, st_s, pid_s = data.split(":")
        ch_id, st_id, pid = int(ch_s), int(st_s), int(pid_s)
        part = campaign.get_part(pid, ch_id, st_id)
        if not part:
            return
        img = ui_cards.render_mission_card(st_id, part, chapter_id=ch_id)
        magic = create_magic_link_token(user_id, target_part=pid, target_stage=st_id, target_chapter=ch_id)
        url = f"{FRONTEND_URL}/?token={magic}&chapter={ch_id}&stage={st_id}&part={pid}"
        if part["play_mode"] != "HYBRID":
            rows = dual_launch_rows(url, f"📱 Play 3D Ch.{ch_id} S{st_id} P{pid} (Mini App)", "🌐 Open Full 3D Web (Browser)") + [[InlineKeyboardButton("🏠 Home", callback_data="home")]]
            await send_ui_card(query, img, f"🔥 **3D Mission — Ch.{ch_id} S{st_id} P{pid}**\n🎁 {format_rewards_line(part['rewards'])}", InlineKeyboardMarkup(rows), is_callback=True)
            return
        rows = [[InlineKeyboardButton(c["label"], callback_data=f"choosec:{ch_id}:{st_id}:{pid}:{c['id']}")] for c in part.get("choices", [])]
        rows.extend(dual_launch_rows(url, "📱 Open Mini App", "🌐 Open Full Browser"))
        rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
        hint = f"\n💡 _{part['hint']}_" if part.get("hint") else ""
        cap = f"📡 **Ch.{ch_id} S{st_id} P{pid}: {part['title']}**\n💬 **{part['speaker']}:** «{part['dialogue']}»{hint}"
        await send_ui_card(query, img, cap, InlineKeyboardMarkup(rows), is_callback=True)
        return

    if data.startswith("choosec:"):
        if bundle["user"].get("captcha_required") and not is_sudo(tg_id):
            await _send_visual_captcha(query, user_id, is_callback=True)
            return
        _, ch_s, st_s, pid_s, cid = data.split(":")
        ch_id, st_id, pid = int(ch_s), int(st_s), int(pid_s)
        rewards, flag_key, outcome = campaign.resolve_part_rewards(pid, cid, ch_id, st_id)
        mut = campaign.get_today_mutator()
        res = db.record_part_completion(
            user_id=user_id, chapter_id=ch_id, stage_id=st_id, part_id=pid,
            rewards=rewards, choice_id=cid, flag_key=flag_key, completed_via="bot",
            rep_multiplier=1.5 if mut["effect"] == "bonus_rep" else 1.0,
        )
        new_bundle = res["bundle"]
        next_ch, next_st, next_pid, done_cnt, total_cnt = _active_chapter_stage_part(new_bundle)
        next_part = campaign.get_part(next_pid, next_ch, next_st)
        img = ui_cards.render_home_card(new_bundle, next_st, next_part, done_cnt, total_cnt, mut, role=get_role(tg_id), chapter_id=next_ch)
        rows = []
        if next_part:
            magic = create_magic_link_token(user_id, target_part=next_pid, target_stage=next_st, target_chapter=next_ch)
            url = f"{FRONTEND_URL}/?token={magic}&chapter={next_ch}&stage={next_st}&part={next_pid}"
            if next_part["play_mode"] == "HYBRID":
                rows.append([InlineKeyboardButton(f"▶ Continue → Ch.{next_ch} S{next_st} P{next_pid}", callback_data=f"playc:{next_ch}:{next_st}:{next_pid}")])
            else:
                rows.extend(dual_launch_rows(url, f"📱 Play 3D Ch.{next_ch} S{next_st} P{next_pid} (Mini App)", "🌐 Open Full 3D Web (Browser)"))
        rows.append([InlineKeyboardButton("🏠 Command Center", callback_data="home")])
        cap = f"✅ **Ch.{ch_id} S{st_id} P{pid} Cleared!** (+{res['rep_gained']} Rep)\n🎭 {outcome}\n🎁 Loot: {format_rewards_line(res['awarded'])}"
        await send_ui_card(query, img, cap, InlineKeyboardMarkup(rows), is_callback=True)
        return

    if data.startswith("play:"):
        _, st_s, pid_s = data.split(":")
        st_id, pid = int(st_s), int(pid_s)
        part = campaign.get_part(pid, 1, st_id)
        if not part:
            return
        img = ui_cards.render_mission_card(st_id, part)
        if part["play_mode"] != "HYBRID":
            magic = create_magic_link_token(user_id, target_part=pid, target_stage=st_id)
            url = f"{FRONTEND_URL}/?token={magic}&stage={st_id}&part={pid}"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"🏎️ Launch 3D S{st_id} P{pid}", url=url)], [InlineKeyboardButton("🏠 Home", callback_data="home")]])
            await send_ui_card(query, img, f"🔥 **3D Mission — S{st_id} P{pid}**\n🎁 {format_rewards_line(part['rewards'])}", kb, is_callback=True)
            return
        rows = [[InlineKeyboardButton(c["label"], callback_data=f"choose:{st_id}:{pid}:{c['id']}")] for c in part.get("choices", [])]
        rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
        hint = f"\n💡 _{part['hint']}_" if part.get("hint") else ""
        cap = f"📡 **Stage {st_id} Part {pid}: {part['title']}**\n💬 **{part['speaker']}:** «{part['dialogue']}»{hint}"
        await send_ui_card(query, img, cap, InlineKeyboardMarkup(rows), is_callback=True)
        return

    if data.startswith("choose:"):
        if bundle["user"].get("captcha_required") and not is_sudo(tg_id):
            await _send_visual_captcha(query, user_id, is_callback=True)
            return
        _, st_s, pid_s, cid = data.split(":")
        st_id, pid = int(st_s), int(pid_s)
        rewards, flag_key, outcome = campaign.resolve_part_rewards(pid, cid, 1, st_id)
        mut = campaign.get_today_mutator()
        res = db.record_part_completion(
            user_id=user_id, chapter_id=1, stage_id=st_id, part_id=pid,
            rewards=rewards, choice_id=cid, flag_key=flag_key, completed_via="bot",
            rep_multiplier=1.5 if mut["effect"] == "bonus_rep" else 1.0,
        )
        new_bundle = res["bundle"]
        next_st, next_pid, done_cnt, total_cnt = _active_stage_and_part(new_bundle)
        next_part = campaign.get_part(next_pid, 1, next_st)
        img = ui_cards.render_home_card(new_bundle, next_st, next_part, done_cnt, total_cnt, mut, role=get_role(tg_id))
        rows = []
        if next_part and (next_st != st_id or next_pid != pid):
            if next_part["play_mode"] == "HYBRID":
                rows.append([InlineKeyboardButton(f"▶ Continue → S{next_st} P{next_pid}: {next_part['title']}", callback_data=f"play:{next_st}:{next_pid}")])
            else:
                magic = create_magic_link_token(user_id, target_part=next_pid, target_stage=next_st)
                url = f"{FRONTEND_URL}/?token={magic}&stage={next_st}&part={next_pid}"
                rows.append([InlineKeyboardButton(f"🏎️ Launch 3D S{next_st} P{next_pid}", url=url)])
        rows.append([InlineKeyboardButton("🏠 Command Center", callback_data="home")])
        cap = f"✅ **S{st_id} P{pid} Cleared!** (+{res['rep_gained']} Rep)\n🎭 {outcome}\n🎁 Loot: {format_rewards_line(res['awarded'])}"
        await send_ui_card(query, img, cap, InlineKeyboardMarkup(rows), is_callback=True)
        return

    if data == "garage":
        u = bundle["user"]
        car = campaign.vehicles_by_id.get(u["equipped_car"], campaign.catalog["vehicles"][0])
        wp = campaign.weapons_by_id.get(u["equipped_weapon"], campaign.catalog["weapons"][0])
        img = ui_cards.render_garage_card(bundle, car, wp)
        g = bundle["garage"]
        cap = (
            f"🔧 **Kiran's Garage** — {car['name']}\n"
            f"• Engine Lv.{g['engine_lv']} ({200*g['engine_lv']**2} 🪙 + {max(1,g['engine_lv'])} ⚡) • Nitro Lv.{g['nitro_lv']}\n"
            f"• Armor Lv.{g['armor_lv']} ({200*g['armor_lv']**2} 🪙 + {max(1,g['armor_lv'])} ⚙️) • Tires Lv.{g['tires_lv']} • Scope Lv.{g['scope_lv']}"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬆️ Engine", callback_data="upg:engine"), InlineKeyboardButton("⬆️ Nitro", callback_data="upg:nitro")],
            [InlineKeyboardButton("⬆️ Armor", callback_data="upg:armor"), InlineKeyboardButton("⬆️ Tires", callback_data="upg:tires")],
            [InlineKeyboardButton("⬆️ Scope", callback_data="upg:scope"), InlineKeyboardButton("🏎️ Cars", callback_data="cars")],
            [InlineKeyboardButton("🔫 Armory", callback_data="armory"), InlineKeyboardButton("🏠 Home", callback_data="home")],
        ])
        await send_ui_card(query, img, cap, kb, is_callback=True)
        return

    if data.startswith("upg:"):
        stat = data.split(":")[1]
        try:
            res = db.upgrade_garage_stat(user_id, stat)
            bundle = res["bundle"]
            note = f"✅ Upgraded **{stat.upper()}** to **Lv.{res['new_level']}**!"
        except ValueError as e:
            note = f"❌ {e}"
        u = bundle["user"]
        car = campaign.vehicles_by_id.get(u["equipped_car"], campaign.catalog["vehicles"][0])
        wp = campaign.weapons_by_id.get(u["equipped_weapon"], campaign.catalog["weapons"][0])
        img = ui_cards.render_garage_card(bundle, car, wp)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬆️ Engine", callback_data="upg:engine"), InlineKeyboardButton("⬆️ Nitro", callback_data="upg:nitro")],
            [InlineKeyboardButton("⬆️ Armor", callback_data="upg:armor"), InlineKeyboardButton("⬆️ Tires", callback_data="upg:tires")],
            [InlineKeyboardButton("⬆️ Scope", callback_data="upg:scope"), InlineKeyboardButton("🏠 Home", callback_data="home")],
        ])
        await send_ui_card(query, img, f"{note}\n🎒 {format_pouch(u)}", kb, is_callback=True)
        return

    if data == "cars":
        await _send_cars_view(query, bundle, is_callback=True)
        return

    if data.startswith("car:"):
        _, act, cid = data.split(":")
        spec = campaign.vehicles_by_id.get(cid)
        try:
            res = db.unlock_or_equip_car(user_id, spec, act)
            bundle = res["bundle"]
        except ValueError as e:
            await query.message.reply_text(f"❌ {e}")
        await _send_cars_view(query, bundle, is_callback=True)
        return

    if data == "armory":
        await _send_armory_view(query, bundle, is_callback=True)
        return

    if data.startswith("wp:"):
        _, act, wid = data.split(":")
        spec = campaign.weapons_by_id.get(wid)
        try:
            res = db.unlock_or_equip_weapon(user_id, spec, act)
            bundle = res["bundle"]
        except ValueError as e:
            await query.message.reply_text(f"❌ {e}")
        await _send_armory_view(query, bundle, is_callback=True)
        return

    if data == "daily":
        img = ui_cards.render_daily_card(bundle["user"]["login_streak"], campaign.catalog["daily_streak_rewards"])
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🎁 Claim Today's Free Loot", callback_data="daily_claim")], [InlineKeyboardButton("🏠 Home", callback_data="home")]])
        await send_ui_card(query, img, f"🎁 **7-Day Street Check-In** (Current Streak: Day {bundle['user']['login_streak']})", kb, is_callback=True)
        return

    if data == "daily_claim":
        try:
            res = db.claim_daily_streak(user_id, campaign.catalog["daily_streak_rewards"])
            bundle = res["bundle"]
            cap = f"🎉 **Day {res['day']} Claimed!** {res['label']}\n🎒 {format_pouch(bundle['user'])}"
        except ValueError as e:
            cap = f"⏳ {e}"
        img = ui_cards.render_daily_card(bundle["user"]["login_streak"], campaign.catalog["daily_streak_rewards"])
        await send_ui_card(query, img, cap, InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Home", callback_data="home")]]), is_callback=True)
        return

    if data == "crates":
        img = ui_cards.render_crate_card(bundle["user"]["cipher_keys"])
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔓 Open 1 Crate (1 🔑)", callback_data="crate_open")], [InlineKeyboardButton("🏠 Home", callback_data="home")]])
        await send_ui_card(query, img, f"📦 **Contraband Crate** • Keys: **{bundle['user']['cipher_keys']} 🔑**", kb, is_callback=True)
        return

    if data == "crate_open":
        last_drop = None
        try:
            res = db.open_contraband_crate(user_id, random.random())
            bundle = res["bundle"]
            last_drop = f"{res['reward_label']} ({res['odds_pct']}%)"
            cap = f"🎉 **CRATE UNLOCKED!** Got **{last_drop}**\n🎒 {format_pouch(bundle['user'])}"
        except ValueError as e:
            cap = f"❌ {e}"
        img = ui_cards.render_crate_card(bundle["user"]["cipher_keys"], last_drop=last_drop)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔓 Open Another", callback_data="crate_open")], [InlineKeyboardButton("🏠 Home", callback_data="home")]])
        await send_ui_card(query, img, cap, kb, is_callback=True)
        return

    if data == "leaderboard":
        lb = db.get_leaderboard(15)
        img = ui_cards.render_leaderboard_card(lb)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Refresh", callback_data="leaderboard"), InlineKeyboardButton("🏠 Home", callback_data="home")]])
        await send_ui_card(query, img, "🏆 **Global Rankings** — Top Runners & Virtual Cities.", kb, is_callback=True)
        return

    if data == "squad":
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        code = "RR-" + "".join(random.choice(alphabet) for _ in range(4))
        magic = create_magic_link_token(user_id, target_part=19, target_stage=1)
        url = f"{FRONTEND_URL}/?token={magic}&squad={code}"
        await query.message.reply_text(
            f"🤝 **Dual Mode Co-Op Room!** Squad Code: `{code}`",
            reply_markup=InlineKeyboardMarkup(dual_launch_rows(url, "📱 Enter Squad (Mini App)", "🌐 Enter Squad (Full Browser)") + [[InlineKeyboardButton("🏠 Home", callback_data="home")]]),
            parse_mode="Markdown",
        )
        return

    if data == "referral":
        r = bundle["referrals"]
        tiers_txt = "\n".join(f"• Tier {t['tier']} ({t['friends_required']} verified): {t['label']} {'✅' if t['tier'] in r['claimed_tiers'] else ''}" for t in campaign.catalog["referral_tiers"])
        rows = [
            [InlineKeyboardButton(f"Claim Tier {t['tier']}", callback_data=f"refclaim:{t['tier']}")]
            for t in campaign.catalog["referral_tiers"]
            if t["tier"] not in r["claimed_tiers"] and r["verified_active"] >= t["friends_required"]
        ]
        rows.append([InlineKeyboardButton("🏠 Home", callback_data="home")])
        await query.message.reply_text(
            f"👥 **Crew Invite Code:** `{r['code']}`\nInvited: **{r['total_invited']}** • Verified: **{r['verified_active']}**\n\n{tiers_txt}",
            reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown",
        )
        return

    if data.startswith("refclaim:"):
        tier_num = int(data.split(":")[1])
        spec = next((t for t in campaign.catalog["referral_tiers"] if t["tier"] == tier_num), None)
        try:
            res = db.claim_referral_tier(user_id, spec)
            await query.message.reply_text(f"🎉 Claimed Referral Tier {tier_num}: {format_rewards_line(res['awarded'])}")
        except ValueError as e:
            await query.message.reply_text(f"❌ {e}")
        return

    if data.startswith("setcity:"):
        city = data.split(":", 1)[1]
        bundle = db.update_profile(user_id, home_city=city)
        img, cap, kb = build_home_payload(bundle, tg_id)
        await send_ui_card(query, img, f"🌍 Hub updated to **{city}**!\n" + cap, kb, is_callback=True)
        return

    if data == "transfer":
        code, exp = generate_transfer_code()
        db.save_transfer_code(user_id, code, exp)
        await query.message.reply_text(
            f"☁️ **Cloud Backup & Play Store Transfer Code:** `{code}` _(15 mins, 1-time use)_",
            parse_mode="Markdown",
        )
        return

    # -------- Staff Callbacks --------
    if data == "sudo_panel" and is_sudo(tg_id):
        stats = db.get_global_stats()
        img = ui_cards.render_staff_panel_card(stats, "sudo")
        await send_ui_card(query, img, "👑 **SUDO OWNER CONSOLE (Full Rights)**", _sudo_keyboard(stats), is_callback=True)
        return

    if data == "admin_panel" and is_admin_or_sudo(tg_id):
        stats = db.get_global_stats()
        img = ui_cards.render_staff_panel_card(stats, "admin")
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📜 Audit Log", callback_data="staff_audit"), InlineKeyboardButton("🏠 Home", callback_data="home")]])
        await send_ui_card(query, img, "🛡️ **ADMIN MOD CONSOLE (Partial Rights)**", kb, is_callback=True)
        return

    if data.startswith("sudo_toggle:") and is_sudo(tg_id):
        key = data.split(":")[1]
        if key in ("ads_enabled", "shop_enabled", "maintenance_mode"):
            cfg = db.get_remote_config()
            new_val = not bool(cfg.get(key, False))
            db.set_remote_config(key, new_val)
            db.log_audit(str(tg_id), "sudo", f"toggle_{key}", "global", {"value": new_val})
        stats = db.get_global_stats()
        img = ui_cards.render_staff_panel_card(stats, "sudo")
        await send_ui_card(query, img, f"⚡ Updated `{key}`!", _sudo_keyboard(stats), is_callback=True)
        return

    if data == "sudo_staff" and is_sudo(tg_id):
        staff = db.list_staff(SUDO_IDS)
        lines = ["👥 **Staff Roster:**"] + [f"• **{s['role'].upper()}** — {s['runner_name']} (`{s['tg_id']}`)" for s in staff]
        await query.message.reply_text("\n".join(lines), parse_mode="Markdown")
        return

    if data == "staff_audit" and is_admin_or_sudo(tg_id):
        logs = db.get_audit_logs(10)
        lines = ["📜 **Audit Log:**"] + [f"• `{l['created_at'][:16]}` [{l['actor_role'].upper()}] `{l['action']}` → `{l['target_info']}`" for l in logs]
        await query.message.reply_text("\n".join(lines), parse_mode="Markdown")
        return


async def post_init(application: Application):
    await application.bot.set_my_commands([
        BotCommand("start", "Open Redline Rogues Command Center"),
        BotCommand("play", "Play next 50-Chapter Story Part"),
        BotCommand("browser", "Open Complete 3D Game (Mini App or Browser)"),
        BotCommand("chapters", "Browse all 50 Chapters across 5 Arcs"),
        BotCommand("dailyops", "View & claim 6 Daily Operations"),
        BotCommand("season", "104-Week (2-Year) Free Mastery Pass"),
        BotCommand("endless", "Endless Highway & Endless Tactical Siege"),
        BotCommand("profile", "View visual Runner License card"),
        BotCommand("garage", "Open 3D Garage & stat upgrades"),
        BotCommand("cars", "Browse, unlock & equip 20 3D cars"),
        BotCommand("armory", "Browse, unlock & equip 15 weapons"),
        BotCommand("daily", "Claim 7-Day free Check-In Streak"),
        BotCommand("crates", "Open Contraband Crates (shown odds)"),
        BotCommand("ops", "View repeatable 3D Syndicate Ops"),
        BotCommand("mutator", "Check today's Global Daily Mutator"),
        BotCommand("leaderboard", "Top Global Runners & Cities"),
        BotCommand("city", "Pick your virtual city hub"),
        BotCommand("squad", "Create 2-Player Dual Co-Op room"),
        BotCommand("invite", "Get crew invite link & rewards"),
        BotCommand("backup", "Generate Cloud / Play Store code"),
        BotCommand("help", "List all available commands"),
        BotCommand("paysupport", "Fair-play economy & support"),
    ])
    if is_https_frontend():
        try:
            await application.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="🏎️ Play 3D", web_app=WebAppInfo(url=FRONTEND_URL))
            )
        except Exception:
            pass


def main():
    if not BOT_TOKEN or "REPLACE_WITH" in BOT_TOKEN:
        print("ERROR: Set TELEGRAM_BOT_TOKEN in backend/.env before starting the bot.")
        sys.exit(1)
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    # User Commands (18)
    for name, fn in [
        ("start", cmd_start), ("play", cmd_play), ("profile", cmd_profile), ("garage", cmd_garage),
        ("cars", cmd_cars), ("armory", cmd_armory), ("daily", cmd_daily), ("crates", cmd_crates),
        ("browser", cmd_browser), ("chapters", cmd_chapters), ("dailyops", cmd_dailyops), ("season", cmd_season), ("endless", cmd_endless), ("heists", cmd_heists), ("ops", cmd_ops), ("mutator", cmd_mutator), ("leaderboard", cmd_leaderboard), ("city", cmd_city),
        ("squad", cmd_squad), ("invite", cmd_invite), ("backup", cmd_backup), ("myid", cmd_myid),
        ("verify", cmd_verify), ("help", cmd_help), ("paysupport", cmd_paysupport),
        # Admin Partial-Rights Commands (7)
        ("admin", cmd_admin), ("userinfo", cmd_userinfo), ("gift", cmd_gift),
        ("warn", cmd_warn), ("mute", cmd_mute), ("unmute", cmd_unmute), ("auditlog", cmd_auditlog),
        # Sudo Owner Full-Rights Commands (16)
        ("sudo", cmd_sudo), ("addadmin", cmd_addadmin), ("deladmin", cmd_deladmin), ("listadmins", cmd_listadmins),
        ("toggleads", cmd_toggleads), ("toggleshop", cmd_toggleshop), ("maint", cmd_maint),
        ("grant", cmd_grant), ("deduct", cmd_deduct), ("setstage", cmd_setstage),
        ("ban", cmd_ban), ("unban", cmd_unban), ("shadowban", cmd_shadowban),
        ("stats", cmd_stats), ("broadcast", cmd_broadcast), ("exportdb", cmd_exportdb),
        ("forcecaptcha", cmd_forcecaptcha), ("antibotlog", cmd_antibotlog),
    ]:
        app.add_handler(CommandHandler(name, fn))

    app.add_handler(CallbackQueryHandler(on_callback))
    print("Redline Rogues v9.0 Telegram Bot (Mini App + Browser Dual-Launch + 50 Chapters) (Visual UI Cards + Sudo/Admin/User RBAC) running...")
    app.run_polling()


if __name__ == "__main__":
    main()
