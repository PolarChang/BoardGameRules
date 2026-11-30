"""Persist collection sessions separately from Knowledge access."""

import hmac
import os
import re

from fastapi import APIRouter, Header, HTTPException

from src import editorial_sessions

router = APIRouter(prefix="/api/collection/session")
PREFIX = "csession"


def bridge_key(supplied: str) -> str:
    expected = os.getenv("COLLECTION_SESSION_KEY", "")
    if not expected:
        raise HTTPException(503, "Collection sessions are not configured")
    if not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(401, "Unauthorized")
    return expected


@router.post("")
def create(x_collection_session_key: str = Header(default="")):
    return {"token": editorial_sessions.create(bridge_key(x_collection_session_key), PREFIX)}


@router.get("")
def read(x_collection_session_key: str = Header(default=""), x_collection_session: str = Header(default="")):
    key = bridge_key(x_collection_session_key)
    return {"authenticated": editorial_sessions.valid(x_collection_session, key, PREFIX)}


@router.delete("")
def revoke(x_collection_session_key: str = Header(default=""), x_collection_session: str = Header(default="")):
    bridge_key(x_collection_session_key)
    if re.fullmatch(r"csession\.[a-f0-9]{64}", x_collection_session):
        editorial_sessions.revoke(x_collection_session)
    return {"authenticated": False}
