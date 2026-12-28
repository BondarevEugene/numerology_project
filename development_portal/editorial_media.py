"""Bounded editorial attachments. Never fetch or embed remote media."""
from __future__ import annotations

import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from flask import abort
from PIL import Image, ImageOps, UnidentifiedImageError

KINDS = {
    "image": ("image/jpeg", ".jpg", 2_000_000, 1_500_000),
    "video": ("video/mp4", ".mp4", 8_000_000, 8_000_000),
    "pdf": ("application/pdf", ".pdf", 3_000_000, 3_000_000),
    "text": ("text/plain", ".txt", 256_000, 256_000),
}
BY_MIME = {v[0]: key for key,v in KINDS.items()}
MEDIA_LIMIT = 48_000_000
ID = r"[1-9][0-9]{0,9}"
SINGLE = re.compile(rf"^\[(image|video|attachment):({ID})\]$")
ALBUM = re.compile(rf"^\[album:({ID}(?:,{ID}){{1,9}})\]$")
MEDIA_PREFIX = ("[image:", "[video:", "[attachment:", "[album:")


def marker(line, *, strict=True):
    if match := SINGLE.fullmatch(line.strip()):
        return match[1], (int(match[2]),)
    if match := ALBUM.fullmatch(line.strip()):
        ids = tuple(int(value) for value in match[1].split(","))
        if len(set(ids)) != len(ids):
            if strict:
                abort(400, "Повтор изображения в одном альбоме.")
            return None
        return "album", ids
    if strict and line.strip().startswith(MEDIA_PREFIX):
        abort(400, "Неверный маркер медиа.")
    return None


def expected(kind, mime):
    if kind in ("image", "album", "cover"):
        return mime == "image/jpeg"
    if kind == "video":
        return mime == "video/mp4"
    return mime in ("application/pdf", "text/plain")


def asset_row(conn, mid):
    row = conn.execute(
        "SELECT id,title,alt,mime,width,height,bytes FROM num_editorial_media WHERE id=?", (mid,),
    ).fetchone()
    if row is None:
        return None
    return dict(row) | {"kind": BY_MIME.get(row["mime"], "unknown")}


def _image(payload):
    with Image.open(io.BytesIO(payload)) as img:
        if img.format not in {"JPEG", "PNG", "WEBP"} or getattr(img, "n_frames", 1) != 1 or img.width * img.height > 8_000_000:
            raise ValueError("Unsupported image")
        img.load()
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((1600, 1600))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=84, optimize=True)
        return out.getvalue(), img.width, img.height


def _env():
    # Do not propagate application credentials into codecs or the PDF worker.
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C",
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}


def _probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-f", "mov", "-enable_drefs", "0",
         "-protocol_whitelist", "file,pipe", "-show_entries",
         "stream=codec_type,codec_name,width,height:stream_disposition=attached_pic:format=duration",
         "-of", "json", str(path)],
        env=_env(), timeout=6, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    info = json.loads(result.stdout)
    streams = info["streams"]
    visual = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if (len(streams) != len(visual) + len(audio) or len(visual) != 1 or len(audio) > 1
            or visual[0].get("codec_name") != "h264" or visual[0].get("disposition", {}).get("attached_pic")
            or audio and audio[0].get("codec_name") != "aac"):
        raise ValueError("Only H.264/AAC")
    width, height = visual[0]["width"], visual[0]["height"]
    duration = float(info["format"]["duration"])
    if not 0 < min(width,height) <= 720 or max(width,height) > 1280 or not math.isfinite(duration) or not 0 < duration <= 60:
        raise ValueError("Clip limit")
    return width, height


def _video(payload):
    # MP4 only, no network/file references, no codec execution (stream copy).
    if len(payload) < 24 or payload[4:8] != b"ftyp":
        raise ValueError("Not MP4")
    with tempfile.TemporaryDirectory(prefix="num-media-") as folder:
        source, target = Path(folder) / "in.mp4", Path(folder) / "out.mp4"
        source.write_bytes(payload)
        _probe(source)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-f", "mov", "-enable_drefs", "0",
             "-protocol_whitelist", "file,pipe", "-i", str(source),
             "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
             "-c", "copy", "-movflags", "+faststart", "-fs", str(KINDS["video"][3] + 1),
             "-f", "mp4", str(target)],
            env=_env(), timeout=10, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if target.stat().st_size > KINDS["video"][3]:
            abort(413)
        width,height = _probe(target)
        return target.read_bytes(),width,height


def _pdf(payload):
    if not payload.startswith(b"%PDF-"):
        raise ValueError("Not PDF")
    with tempfile.TemporaryDirectory(prefix="num-pdf-") as folder:
        source,target=Path(folder)/"in.pdf",Path(folder)/"out.pdf"
        source.write_bytes(payload)
        # The worker is a fixed module, no shell, and CPU/address-space/file-size caps.
        subprocess.run([sys.executable,str(Path(__file__).resolve()),str(source),str(target)],
                       env=_env(),timeout=8,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if target.stat().st_size > KINDS["pdf"][3]:
            abort(413)
        return target.read_bytes(),0,0


def _text(payload):
    value=payload.decode("utf-8")
    if not value.strip() or any(unicodedata.category(c).startswith("C") and c not in "\r\n\t" for c in value):
        raise ValueError("Not plain text")
    return value.encode("utf-8"),0,0


def sanitize(kind, stream):
    if kind not in KINDS:
        abort(400)
    mime,_,max_input,max_output=KINDS[kind]
    raw=stream.read(max_input+1)
    if len(raw)>max_input:
        abort(413)
    try:
        safe,width,height={"image":_image,"video":_video,"pdf":_pdf,"text":_text}[kind](raw)
    except FileNotFoundError:
        abort(503,"Медиаобработка временно недоступна.")
    except (UnidentifiedImageError,OSError,ValueError,KeyError,TypeError,RecursionError,
            Image.DecompressionBombError,subprocess.SubprocessError):
        abort(400,"Неподдерживаемый или повреждённый медиафайл.")
    if not safe or len(safe)>max_output:
        abort(413)
    return mime,safe,width,height


def safe_pdf_worker(source,target):
    import resource

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

    resource.setrlimit(resource.RLIMIT_CPU,(5,5))
    resource.setrlimit(resource.RLIMIT_AS,(384*1024*1024,384*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE,(3_100_000,3_100_000))
    reader=PdfReader(source,strict=True)
    if reader.is_encrypted or not 1<=len(reader.pages)<=20:
        raise ValueError("Encrypted or oversized PDF")
    # Accept static PDFs only. Reject annotations, forms, actions, embedded files,
    # multimedia and names (which can reference JavaScript). Avoid decoding page streams.
    forbidden={"/AA","/OpenAction","/A","/JavaScript","/JS","/Launch","/RichMedia","/EmbeddedFiles",
               "/EmbeddedFile","/AcroForm","/XFA","/Annots","/Filespec","/FileAttachment","/URI",
               "/SubmitForm","/ImportData","/GoToR","/Rendition","/Movie","/Sound","/3D","/Names"}
    pending=[reader.trailer["/Root"]]
    seen=set()
    count=0
    while pending:
        obj=pending.pop()
        if isinstance(obj,IndirectObject):
            key=(obj.idnum,obj.generation)
            if key in seen:
                continue
            seen.add(key)
            obj=obj.get_object()
        count+=1
        if count>12_000:
            raise ValueError("Object limit")
        if isinstance(obj,DictionaryObject):
            if forbidden.intersection(str(key) for key in obj) or str(obj.get("/Type","")) in ("/Filespec","/EmbeddedFile"):
                raise ValueError("Interactive PDF")
            pending.extend(obj.values())
        elif isinstance(obj,ArrayObject):
            pending.extend(obj)
    writer=PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({"/Producer":"Numerology editorial"})
    with open(target,"wb") as out:
        writer.write(out)


if __name__=="__main__":
    safe_pdf_worker(sys.argv[1],sys.argv[2])
