"""On-demand public editorial news from the canonical portal. No subscriptions."""
from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import aiohttp
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    LinkPreviewOptions,
)

ORIGIN="https://numerologyportal-production.up.railway.app"
LANGS=("ru","uk","en")
LABELS={"ru":"📰 Новости","uk":"📰 Новини","en":"📰 News"}
COPY={
    "ru": {"title":"Новости Numerology","empty":"Пока нет опубликованных новостей на этом языке.",
           "unavailable":"Новости временно недоступны. Попробуй чуть позже.","changed":"Версия новости изменилась. Открой её заново.",
           "back":"← К новостям","media":"Фото, видео и файлы","album":"Фотоальбом","other":"Язык новостей",
           "website":"Версия в журнале","previous":"← Предыдущая","next":"Следующая →","file":"Файл",
           "media_error":"Не удалось отправить медиа. Оно доступно по ссылке или в списке вложений.",
           "album_error":"Альбом недоступен целиком. Открой отдельные фотографии.","open":"Открыть медиа"},
    "uk": {"title":"Новини Numerology","empty":"Поки немає опублікованих новин цією мовою.",
           "unavailable":"Новини тимчасово недоступні. Спробуй трохи пізніше.","changed":"Версія новини змінилася. Відкрий її знову.",
           "back":"← До новин","media":"Фото, відео й файли","album":"Фотоальбом","other":"Мова новин",
           "website":"Версія в журналі","previous":"← Попередня","next":"Наступна →","file":"Файл",
           "media_error":"Не вдалося надіслати медіа. Воно доступне за посиланням або у вкладеннях.",
           "album_error":"Альбом недоступний цілком. Відкрий окремі фото.","open":"Відкрити медіа"},
    "en": {"title":"Numerology news","empty":"There is no published news in this language yet.",
           "unavailable":"News is temporarily unavailable. Please try later.","changed":"This news version has changed. Open the news again.",
           "back":"← Back to news","media":"Photos, videos and files","album":"Photo album","other":"News language",
           "website":"Website edition","previous":"← Previous","next":"Next →","file":"File",
           "media_error":"Media could not be sent. Open the link or the attachments list.",
           "album_error":"The album is unavailable as a group. Open individual photographs.","open":"Open media"},
}
# Upper bounds agree with the canonical portal, including sanitized file type.
MIME={"image":("image/jpeg","jpg",1_500_000),"video":("video/mp4","mp4",8_000_000),
      "pdf":("application/pdf","pdf",3_000_000),"text":("text/plain","txt",256_000)}
MAX_JSON=600_000
ALBUM_BYTES=8_000_000
ID=re.compile(r"[1-9][0-9]{0,9}")
REV=re.compile(r"[a-f0-9]{16}")
SLUG=re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def valid_id(value):
    return type(value) is int and 0<value<=9_999_999_999


def string(value, limit):
    return isinstance(value,str) and len(value)<=limit and not any(0xD800 <= ord(c) <= 0xDFFF for c in value)


def basic(row):
    return (type(row) is dict and valid_id(row.get("id")) and row.get("locale") in LANGS
            and string(row.get("title"),160) and bool(row["title"])
            and string(row.get("summary"),500) and bool(row["summary"])
            and string(row.get("published_at"),40)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}T[0-9:.+Z-]+",row["published_at"]))


def validate_list(value, locale):
    if type(value) is not dict or set(value)!={"version","items"} or type(value["version"]) is not int or value["version"]!=1:
        return None
    items=value["items"]
    if not isinstance(items,list) or len(items)>12 or any(not basic(row) or row["locale"]!=locale for row in items):
        return None
    return items


def validate_detail(value, aid):
    if type(value) is not dict or set(value)!={"version","item"} or type(value["version"]) is not int or value["version"]!=1:
        return None
    row=value["item"]
    if (not basic(row) or row["id"]!=aid or not string(row.get("slug"),80) or not SLUG.fullmatch(row["slug"])
            or not string(row.get("revision"),16) or not REV.fullmatch(row["revision"])
            or not string(row.get("text"),40_000) or type(row.get("website")) is not bool):
        return None
    media=row.get("media")
    albums=row.get("albums")
    if not isinstance(media,list) or len(media)>12 or not isinstance(albums,list) or len(albums)>12:
        return None
    seen={}
    for item in media:
        if (type(item) is not dict or set(item)!={"id","title","alt","kind","mime","bytes"}
                or not valid_id(item.get("id")) or item["id"] in seen or not isinstance(item.get("kind"),str)
                or item["kind"] not in MIME or item["mime"]!=MIME[item["kind"]][0]
                or type(item["bytes"]) is not int or not 0<item["bytes"]<=MIME[item["kind"]][2]
                or not string(item["title"],120) or not string(item["alt"],200)):
            return None
        seen[item["id"]]=item
    for group in albums:
        if (not isinstance(group,list) or not 2<=len(group)<=10 or any(not valid_id(mid) for mid in group)
                or len(set(group))!=len(group) or any(mid not in seen or seen[mid]["kind"]!="image" for mid in group)):
            return None
    return row


@dataclass(frozen=True)
class NewsClient:
    origin: str

    @classmethod
    def from_env(cls):
        origin=os.getenv("NUMEROLOGY_NEWS_ORIGIN",ORIGIN).strip().rstrip("/")
        try:
            parsed=urlsplit(origin)
            if (parsed.scheme!="https" or parsed.username or parsed.password or parsed.path
                    or parsed.query or parsed.fragment or parsed.port not in (None,443)
                    or not re.fullmatch(r"[A-Za-z0-9.-]+",parsed.hostname or "")):
                return None
        except ValueError:
            return None
        return cls(origin)

    async def _read(self,path,maximum, *, mime=None):
        try:
            async with (
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12 if mime else 5),trust_env=False) as session,
                session.get(self.origin+path,allow_redirects=False) as response,
            ):
                if response.status!=200:
                    return None
                content=response.headers.get("Content-Type","").split(";",1)[0].strip()
                if content!=(mime or "application/json"):
                    return None
                result=bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    result.extend(chunk)
                    if len(result)>maximum:
                        return None
                return bytes(result)
        except (aiohttp.ClientError,TimeoutError,ValueError):
            return None

    async def latest(self,locale):
        if locale not in LANGS:
            return None
        raw=await self._read("/api/news/v1?lang="+locale,MAX_JSON)
        try:
            return validate_list(json.loads(raw),locale) if raw else None
        except (ValueError,RecursionError,TypeError):
            return None

    async def detail(self,aid):
        if not valid_id(aid):
            return None
        raw=await self._read(f"/api/news/v1/{aid}",MAX_JSON)
        try:
            return validate_detail(json.loads(raw),aid) if raw else None
        except (ValueError,RecursionError,TypeError):
            return None

    def media_url(self,aid,mid):
        if not valid_id(aid) or not valid_id(mid):
            raise ValueError("Invalid media identity")
        return f"{self.origin}/api/news/v1/{aid}/media/{mid}"

    async def media(self,aid,item):
        if not valid_id(aid) or not valid_id(item.get("id")):
            return None
        data=await self._read(f"/api/news/v1/{aid}/media/{item['id']}",item["bytes"],mime=item["mime"])
        return data if data and len(data)==item["bytes"] else None


def keys(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def button(text,callback):
    return InlineKeyboardButton(text=text,callback_data=callback)


def _emit_options():
    return {"parse_mode":None,"link_preview_options":LinkPreviewOptions(is_disabled=True)}


def pages(text):
    # Telegram uses UTF-16 length; keep room for title, summary, date and controls.
    result=[]
    part=[]
    size=0
    for char in text:
        units=2 if ord(char)>0xFFFF else 1
        if size+units>2400:
            result.append("".join(part))
            part=[]
            size=0
        part.append(char)
        size+=units
    result.append("".join(part))
    return result


def page_keyboard(client,item,locale,index,total):
    words=COPY[locale]
    base=f"{item['id']}:{item['revision']}"
    rows=[]
    nav=[]
    if index:
        nav.append(button(words["previous"],f"news:page:{base}:{index-1}"))
    if index+1<total:
        nav.append(button(words["next"],f"news:page:{base}:{index+1}"))
    if nav:
        rows.append(nav)
    if item["media"]:
        rows.append([button(words["media"],f"news:media:{base}")])
    if item["website"]:
        rows.append([InlineKeyboardButton(text=words["website"],url=f"{client.origin}/articles/{item['slug']}")])
    rows.append([button(words["back"],"news:list:"+item["locale"])])
    return keys(rows)


async def show_list(message,client,locale):
    words=COPY[locale]
    items=await client.latest(locale) if client else None
    rows=[[button(row["title"][:52],f"news:item:{row['id']}")] for row in items or []]
    rows.append([button({"ru":"RU","uk":"UK","en":"EN"}[lang],"news:list:"+lang) for lang in LANGS])
    text=words["title"]+"\n\n"+(words["unavailable"] if items is None else words["empty"] if not items else
          "\n\n".join(f"{row['published_at'][:10]} · {row['title']}\n{row['summary'][:180]}" for row in items[:8]))
    # 8 summaries × (160+180 characters) could exceed UTF-16 for all emoji.
    if len(text.encode("utf-16-le"))//2>3600:
        text=words["title"]+"\n\n"+"\n".join(f"{row['published_at'][:10]} · {row['title'][:80]}" for row in items or [])
    await message.answer(text,reply_markup=keys(rows),**_emit_options())


async def show_page(message,client,item,locale,index=0):
    chunks=pages(item["text"])
    if not 0<=index<len(chunks):
        await message.answer(COPY[locale]["changed"],**_emit_options())
        return
    values=[f"{item['title']} · {item['locale'].upper()}",item["published_at"][:10]]
    if index==0:
        values.append(item["summary"])
    if chunks[index]:
        values.append(chunks[index])
    values.append(f"{index+1} / {len(chunks)}")
    await message.answer("\n\n".join(values),reply_markup=page_keyboard(client,item,locale,index,len(chunks)),
                         **_emit_options())


def media_keyboard(item,locale):
    base=f"{item['id']}:{item['revision']}"
    rows=[
        [button(("📷 " if media["kind"]=="image" else "🎬 " if media["kind"]=="video" else "📎 ")+media["title"][:45],
                f"news:file:{base}:{media['id']}")]
        for media in item["media"]
    ]
    rows += [[button(f"🖼 {COPY[locale]['album']} {index+1} ({len(group)})",f"news:album:{base}:{index}")]
             for index,group in enumerate(item["albums"])]
    rows.append([button(COPY[locale]["back"],"news:list:"+item["locale"])])
    return keys(rows)


def _caption(media):
    return media["title"]+("\n"+media["alt"] if media["alt"] else "")


def _downloaded(media,data):
    return BufferedInputFile(data,filename=f"numerology-news-{media['id']}.{MIME[media['kind']][1]}")


async def send_file(message,client,item,media,locale):
    data=await client.media(item["id"],media)
    if data is None:
        await message.answer(COPY[locale]["unavailable"],reply_markup=media_keyboard(item,locale),**_emit_options())
        return
    try:
        file=_downloaded(media,data)
        options={"caption":_caption(media),"parse_mode":None}
        if media["kind"]=="image":
            await message.answer_photo(file,**options)
        elif media["kind"]=="video":
            await message.answer_video(file,supports_streaming=True,**options)
        else:
            await message.answer_document(file,**options)
    except TelegramBadRequest:
        await message.answer(COPY[locale]["media_error"],reply_markup=keys([
            [InlineKeyboardButton(text=COPY[locale]["open"],url=client.media_url(item["id"],media["id"]))],
            [button(COPY[locale]["back"],"news:list:"+item["locale"])],
        ]),**_emit_options())


async def send_album(message,client,item,index,locale):
    words=COPY[locale]
    if not 0<=index<len(item["albums"]):
        await message.answer(words["changed"],**_emit_options())
        return
    media_by_id={media["id"]:media for media in item["media"]}
    group=[media_by_id[mid] for mid in item["albums"][index]]
    if sum(media["bytes"] for media in group)>ALBUM_BYTES:
        await message.answer(words["album_error"],reply_markup=media_keyboard(item,locale),**_emit_options())
        return
    files=[]
    try:
        async with asyncio.timeout(18):
            for media in group:
                data=await client.media(item["id"],media)
                if data is None:
                    raise ValueError("Unavailable photo")
                files.append(InputMediaPhoto(media=_downloaded(media,data),caption=_caption(media),parse_mode=None))
        await message.answer_media_group(files)
    except (TimeoutError,ValueError,TelegramBadRequest):
        await message.answer(words["album_error"],reply_markup=media_keyboard(item,locale),**_emit_options())
