"""Derive public original pages from the exact PDF selected for a release."""
import base64
import hashlib
import io
from collections import defaultdict

import fitz
from PIL import Image
from fastapi import HTTPException

from src.editorial_validation import pages


def append_source_pages(document, images, source_id, data, digest):
    source = next((b for b in document["blocks"] if b["kind"] == "來源" and b["id"] == source_id), None)
    if not source or not source["fields"].get("網址") or hashlib.sha256(data).hexdigest() != digest:
        raise HTTPException(422, "原書與公開來源不符")
    by_page = defaultdict(list)
    for block in document["blocks"]:
        fields = block["fields"]
        if block["kind"] == "規則" and fields.get("來源") == source_id:
            for number in pages(fields["PDF頁碼"]):
                by_page[number].append(block["id"])
    used = {b["id"] for b in document["blocks"]}
    existing_bytes = sum(len(base64.b64decode(i["png"])) for i in images.values())
    with fitz.open(stream=data) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or len(pdf) != int(source["fields"]["PDF頁數"]):
            raise HTTPException(422, "所選 PDF 與來源頁數不符或無法開啟")
        for number, rule_ids in sorted(by_page.items()):
            page = pdf[number - 1]
            scale = min(2, 1400 / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
            output = io.BytesIO()
            Image.frombytes("RGB", (pix.width, pix.height), pix.samples).quantize(256, method=Image.Quantize.FASTOCTREE).save(output, "PNG")
            png = output.getvalue()
            existing_bytes += len(png)
            if len(png) > 4_000_000 or existing_bytes > 12_000_000 or len(images) >= 100:
                raise HTTPException(413, "引用頁圖超過單次發布容量")
            bounds = "[0,0,1,1]"
            identity = f"{source_id}{digest}{number}{bounds}True"
            asset = hashlib.sha256(identity.encode() + png).hexdigest()
            block_id = "PAGE-" + asset
            if block_id in used:
                raise HTTPException(422, "原書頁面識別碼重複")
            label = f"{source['fields']['名稱']} · 第 {number} 頁"
            document["blocks"].append({"kind": "圖片", "id": block_id, "fields": {
                "名稱": label, "替代文字": label, "類型": "原書頁面", "來源": source_id,
                "PDF頁碼": str(number), "資產": asset, "裁切範圍": bounds,
                "相關規則": ",".join(rule_ids), "順序": str(number), "公開": "是", "狀態": "已確認",
            }})
            images[asset] = {"source_hash": digest, "png": base64.b64encode(png).decode("ascii")}
