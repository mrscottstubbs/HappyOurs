from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from receipt_parser import parse_receipt_bytes
from supabase_client import supabase

app = FastAPI(title="Split Check Session API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "https://happy-ours-neon.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}


class ParticipantCreate(BaseModel):
    name: str


class AssignmentUpdate(BaseModel):
    item_id: str
    participant_id: str
    assigned: bool = True  # True to add user to item, False to remove


def fetch_and_serialize_session(session_id: str) -> dict:
    session_res = (
        supabase.table("sessions").select("*").eq("id", session_id).execute()
    )
    if not session_res.data:
        raise HTTPException(status_code=404, detail="Session not found or expired")
    session_row = session_res.data[0]

    items_res = (
        supabase.table("items").select("*").eq("session_id", session_id).execute()
    )
    participants_res = (
        supabase.table("participants")
        .select("*")
        .eq("session_id", session_id)
        .execute()
    )
    assignments_res = (
        supabase.table("assignments")
        .select("*")
        .eq("session_id", session_id)
        .execute()
    )

    items = items_res.data or []
    participants = participants_res.data or []

    assignments: dict[str, list[str]] = {item["id"]: [] for item in items}
    for row in assignments_res.data or []:
        if row["item_id"] in assignments:
            assignments[row["item_id"]].append(row["participant_id"])

    participant_count = len(participants)
    totals = {p["id"]: 0.0 for p in participants}
    item_totals = {p["id"]: 0.0 for p in participants}

    # Split each item evenly across everyone assigned to it
    for item in items:
        assignees = assignments.get(item["id"], [])
        if assignees:
            share = float(item["price"]) / len(assignees)
            for pid in assignees:
                if pid in item_totals:
                    item_totals[pid] += share

    subtotal = sum(float(item["price"]) for item in items)
    tax = float(session_row.get("tax") or 0.0)
    tip = float(session_row.get("tip") or 0.0)
    flat_extra_per_person = (tax + tip) / participant_count if participant_count else 0.0

    for p in participants:
        pid = p["id"]
        totals[pid] = round(item_totals[pid] + flat_extra_per_person, 2)

    return {
        "session_id": session_id,
        "merchant": session_row.get("merchant") or "Scanned Receipt",
        "items": [
            {
                "id": item["id"],
                "name": item["name"],
                "price": float(item["price"]),
                "quantity": float(item.get("quantity") or 1.0),
            }
            for item in items
        ],
        "participants": [
            {"id": p["id"], "name": p["name"], "color": p.get("color")}
            for p in participants
        ],
        "assignments": assignments,
        "subtotal": round(subtotal, 2),
        "tax": round(tax, 2),
        "tip": round(tip, 2),
        "flat_tax_tip_per_person": round(flat_extra_per_person, 2),
        "totals_by_participant": totals,
    }


@app.post("/api/sessions/scan")
async def scan_receipt(file: UploadFile = File(...)):
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    mime_type = (file.content_type or "").lower()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"
    if mime_type not in SUPPORTED_MIME_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type '{file.content_type}'. Use JPEG, PNG, or WebP.",
        )

    parsed = parse_receipt_bytes(image_bytes, mime_type)
    session_id = uuid4().hex[:8]
    merchant = getattr(parsed, "merchant", None) or "Scanned Receipt"
    tax = float(parsed.tax or 0.0)
    tip = float(parsed.tip or 0.0)

    # 1. Insert session row
    supabase.table("sessions").insert(
        {
            "id": session_id,
            "merchant": merchant,
            "tax": tax,
            "tip": tip,
        }
    ).execute()

    # 2. Bulk-insert parsed items (Supabase generates UUIDs for each item)
    if parsed.items:
        item_rows = [
            {
                "session_id": session_id,
                "name": item.name,
                "price": float(item.price),
                "quantity": float(item.quantity),
            }
            for item in parsed.items
        ]
        supabase.table("items").insert(item_rows).execute()

    return fetch_and_serialize_session(session_id)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    return fetch_and_serialize_session(session_id)


@app.post("/api/sessions/{session_id}/participants")
def add_participant(session_id: str, payload: ParticipantCreate):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name cannot be empty")

    # Verify session exists
    session_res = (
        supabase.table("sessions").select("id").eq("id", session_id).execute()
    )
    if not session_res.data:
        raise HTTPException(status_code=404, detail="Session not found")

    supabase.table("participants").insert(
        {
            "session_id": session_id,
            "name": name,
        }
    ).execute()

    return fetch_and_serialize_session(session_id)


@app.post("/api/sessions/{session_id}/assignments")
def update_assignment(session_id: str, payload: AssignmentUpdate):
    if payload.assigned:
        supabase.table("assignments").upsert(
            {
                "session_id": session_id,
                "item_id": payload.item_id,
                "participant_id": payload.participant_id,
            },
            on_conflict="item_id,participant_id",
        ).execute()
    else:
        (
            supabase.table("assignments")
            .delete()
            .eq("session_id", session_id)
            .eq("item_id", payload.item_id)
            .eq("participant_id", payload.participant_id)
            .execute()
        )

    return fetch_and_serialize_session(session_id)