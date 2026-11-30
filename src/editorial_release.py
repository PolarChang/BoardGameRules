"""Build the public copy of a reviewed rules manuscript."""
import base64
import binascii
import hashlib
import re
from contextlib import closing
from urllib.parse import urlsplit

from fastapi import HTTPException

from src.editorial_validation import validate_publication


PUBLIC_FIELDS = {
    "文件": ("遊戲", "版本"),
    "來源": ("名稱", "版本", "PDF頁數"),
    "術語": ("中文", "原文", "別名"),
    "規則": ("大項", "標題", "角色", "人數", "擴充", "內容", "條件", "步驟", "成本", "結果", "限制",
           "例外", "相關規則", "來源", "PDF頁碼", "原文", "狀態"),
    "FAQ": ("問題", "答案", "引用", "角色", "人數", "擴充", "狀態"),
    "涵蓋": ("章節", "來源", "PDF頁碼", "規則", "狀態", "說明"),
    "圖片": ("名稱", "別名", "替代文字", "類型", "來源", "PDF頁碼", "資產", "裁切範圍", "相關規則",
           "順序", "公開", "狀態"),
    "流程": ("名稱", "範圍", "起點", "說明", "狀態"),
    "流程節點": ("流程", "標題", "順序", "規則", "角色", "人數", "擴充", "結束", "說明", "狀態"),
    "流程連線": ("流程", "起點", "終點", "條件", "順序", "循環", "狀態"),
}


def project_release(document, approved_source_links):
    """Select reader fields from a reviewed manuscript and explicitly approved links."""
    issues = validate_publication(document)
    if issues:
        raise HTTPException(422, {"message": "整理稿尚不可發布", "issues": issues})

    remaining = dict(approved_source_links)
    blocks = []
    for block in document["blocks"]:
        kind, identifier, fields = block["kind"], block["id"], block["fields"]
        if kind == "圖片" and fields["公開"] != "是":
            continue
        public = {name: fields[name] for name in PUBLIC_FIELDS[kind] if name in fields}
        if kind == "來源" and identifier in remaining:
            url = remaining.pop(identifier)
            try:
                parsed = urlsplit(url)
            except ValueError:
                raise HTTPException(422, "公開來源連結無效") from None
            if (url != fields.get("網址") or parsed.scheme != "https" or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None):
                raise HTTPException(422, "公開來源連結必須與確認版本一致")
            public["網址"] = url
        blocks.append({"kind": kind, "id": identifier, "fields": public})

    if remaining:
        raise HTTPException(422, "公開來源不在確認版本內")

    release = {"blocks": blocks}
    if "chapters" in document:
        rule_ids = {block["id"] for block in blocks if block["kind"] == "規則"}
        release["chapters"] = [
            {
                **{key: chapter[key] for key in ("id", "title", "parent_id", "page") if key in chapter},
                "rule_ids": [identifier for identifier in chapter["rule_ids"] if identifier in rule_ids],
            }
            for chapter in document["chapters"]
        ]
    return release


def init_release_store():
    from src.database import _connect

    with closing(_connect()) as conn:
        conn.cursor().execute(
            "CREATE TABLE IF NOT EXISTS editorial_public_releases ("
            "game_id TEXT PRIMARY KEY, generation INTEGER NOT NULL, version TEXT NOT NULL)"
        )
        conn.cursor().execute(
            "CREATE TABLE IF NOT EXISTS editorial_public_images ("
            "game_id TEXT NOT NULL, version TEXT NOT NULL, asset_id TEXT NOT NULL, "
            "png BYTEA NOT NULL, PRIMARY KEY (game_id, version, asset_id))"
        )
        conn.commit()


def apply_release(game_id, expected_generation, document, images=None):
    """Change the public head atomically. None withdraws without deleting history."""
    import json
    from datetime import datetime, timezone
    from src.database import _connect

    images = decode_release_images(document, images or {})
    payload = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    identifier = hashlib.sha256(f"{game_id}\n{payload}".encode()).hexdigest() if document else ""
    now = datetime.now(timezone.utc).isoformat()

    with closing(_connect()) as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO editorial_public_releases (game_id,generation,version) "
            "VALUES (?,0,'') ON CONFLICT (game_id) DO NOTHING",
            (game_id,),
        )
        cur.execute(
            "UPDATE editorial_public_releases SET generation=generation+1, version=? "
            "WHERE game_id=? AND generation=? AND version<>?",
            (identifier, game_id, expected_generation, identifier),
        )
        if not cur.rowcount:
            cur.execute("SELECT generation,version FROM editorial_public_releases WHERE game_id=?", (game_id,))
            current = dict(cur.fetchone())
            if current["version"] == identifier and current["generation"] in (expected_generation, expected_generation + 1):
                return current
            raise HTTPException(409, "公開版本已更新，請重新載入")

        if document:
            title = next(block["fields"]["遊戲"] for block in document["blocks"] if block["kind"] == "文件")
            cur.execute(
                "INSERT INTO games (id,name,status,created_at,updated_at) VALUES (?,?,'published',?,?) "
                "ON CONFLICT (id) DO UPDATE SET status='published',updated_at=excluded.updated_at",
                (game_id, title, now, now),
            )
            cur.execute(
                "INSERT INTO editorial_versions (id,game_id,base_version,payload,created_at,published_at) "
                "VALUES (?,?,'',?,?,?) ON CONFLICT (id) DO NOTHING",
                (identifier, game_id, payload, now, now),
            )
            for asset_id, png in images.items():
                cur.execute(
                    "INSERT INTO editorial_public_images (game_id,version,asset_id,png) "
                    "VALUES (?,?,?,?) ON CONFLICT (game_id,version,asset_id) DO NOTHING",
                    (game_id, identifier, asset_id, png),
                )
        else:
            cur.execute("UPDATE games SET status='draft',updated_at=? WHERE id=?", (now, game_id))

        cur.execute(
            "INSERT INTO editorial_heads (game_id,version) VALUES (?,?) "
            "ON CONFLICT (game_id) DO UPDATE SET version=excluded.version",
            (game_id, identifier),
        )
        conn.commit()
        return {"generation": expected_generation + 1, "version": identifier}


def release_status(game_id):
    from src.database import _connect

    with closing(_connect()) as conn:
        cur = conn.cursor()
        cur.execute("SELECT generation,version FROM editorial_public_releases WHERE game_id=?", (game_id,))
        row = cur.fetchone()
        return dict(row) if row else {"generation": 0, "version": ""}


def export_release_images(cur, game_id, document):
    from src.editorial_visuals import asset_path, read_bytes, validate_assets

    validate_assets(cur, game_id, document)
    images = {}
    total = 0
    for block in document["blocks"]:
        if block["kind"] != "圖片":
            continue
        asset_id = block["fields"]["資產"]
        if asset_id in images:
            continue
        cur.execute("SELECT source_hash FROM editorial_visual_assets WHERE game_id=? AND id=?", (game_id, asset_id))
        source_hash = cur.fetchone()["source_hash"]
        png = read_bytes(asset_path(game_id, asset_id))
        total += len(png)
        if total > 12_000_000:
            raise HTTPException(413, "公開裁圖總大小不可超過 12 MB")
        images[asset_id] = {"source_hash": source_hash, "png": base64.b64encode(png).decode("ascii")}
    return images


def decode_release_images(document, images):
    assets = [block["fields"] for block in (document or {}).get("blocks", []) if block["kind"] == "圖片"]
    if {fields["資產"] for fields in assets} != set(images):
        raise HTTPException(422, "公開圖片與版本不一致")
    decoded = {}
    total = 0
    for fields in assets:
        asset_id = fields["資產"]
        item = images[asset_id]
        source_hash, encoded = item.get("source_hash", ""), item.get("png", "")
        if not re.fullmatch(r"[a-f0-9]{64}", source_hash) or len(encoded) > 5_333_336:
            raise HTTPException(422, "公開圖片格式無效")
        try:
            png = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "公開圖片格式無效") from None
        identity = fields["來源"] + source_hash + fields["PDF頁碼"] + fields.get("裁切範圍", "") + "True"
        if not png.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(identity.encode() + png).hexdigest() != asset_id:
            raise HTTPException(422, "公開圖片內容與版本不一致")
        if asset_id not in decoded:
            decoded[asset_id] = png
            total += len(png)
        if total > 12_000_000:
            raise HTTPException(413, "公開裁圖總大小不可超過 12 MB")
    return decoded


def read_release_image(cur, game_id, version, asset_id):
    cur.execute("SELECT version FROM editorial_public_releases WHERE game_id=?", (game_id,))
    managed = cur.fetchone()
    if not managed:
        return None
    if not version or managed["version"] != version:
        raise HTTPException(404, "找不到公開圖片")
    cur.execute(
        "SELECT png FROM editorial_public_images WHERE game_id=? AND version=? AND asset_id=?",
        (game_id, version, asset_id),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, "找不到公開圖片")
    return bytes(row["png"])
