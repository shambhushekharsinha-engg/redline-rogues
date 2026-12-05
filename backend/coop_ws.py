import secrets
from typing import Dict, List
from fastapi import WebSocket


class SquadRoomManager:
    """Manages 2-player Dual Mode (Driver + Gunner) WebSocket rooms."""

    def __init__(self):
        self.rooms: Dict[str, List[Dict]] = {}

    def create_code(self) -> str:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        return "RR-" + "".join(secrets.choice(alphabet) for _ in range(4))

    async def join(self, room_code: str, ws: WebSocket, runner_name: str, role: str):
        await ws.accept()
        room_code = room_code.upper()
        members = self.rooms.setdefault(room_code, [])
        if len(members) >= 2:
            await ws.send_json({"type": "error", "message": "Squad room is full (2/2)."})
            await ws.close()
            return None
        taken_roles = {m["role"] for m in members}
        assigned_role = role if role not in taken_roles else ("gunner" if "driver" in taken_roles else "driver")
        member = {"ws": ws, "runner_name": runner_name, "role": assigned_role}
        members.append(member)
        await self.broadcast(room_code, {
            "type": "squad_state",
            "room_code": room_code,
            "members": [{"runner_name": m["runner_name"], "role": m["role"]} for m in members],
            "ready": len(members) == 2,
        })
        return member

    async def broadcast(self, room_code: str, payload: dict, exclude_ws: WebSocket = None):
        for m in list(self.rooms.get(room_code, [])):
            if m["ws"] is exclude_ws:
                continue
            try:
                await m["ws"].send_json(payload)
            except Exception:
                pass

    async def leave(self, room_code: str, ws: WebSocket):
        room_code = room_code.upper()
        members = self.rooms.get(room_code, [])
        self.rooms[room_code] = [m for m in members if m["ws"] is not ws]
        if not self.rooms[room_code]:
            self.rooms.pop(room_code, None)
        else:
            await self.broadcast(room_code, {
                "type": "squad_state",
                "room_code": room_code,
                "members": [{"runner_name": m["runner_name"], "role": m["role"]} for m in self.rooms[room_code]],
                "ready": False,
            })
