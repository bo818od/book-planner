import os
import re
import sqlite3
from html import unescape
from pathlib import Path
from datetime import date
from functools import lru_cache
from threading import RLock
from time import time
from uuid import UUID, uuid4
from urllib.parse import urlsplit

import requests
from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent import resume_book, run_turn
from reading_logging import logging_agent
from tools import TOOLS, get_loan_status, library_request, valid_isbn

router = APIRouter()
ROOT = Path(__file__).resolve().parents[2]
session_lock = RLock()


class Turn(BaseModel):
    session_id: UUID
    message: str = Field(min_length=1, max_length=500)


class TurnResult(BaseModel):
    message: str
    plan: dict | None
    libraries: dict | None
    library_message: str | None
    needs_library_region: bool
    selected_isbn: str | None
    choices: list[dict]
    needs_pages: bool
    needs_goal: bool
    run_id: str
    events: list[dict]


class PlaylistTrack(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    artist: str = Field(min_length=1, max_length=140)


@lru_cache(maxsize=128)
def find_youtube_video(title: str, artist: str, hour: int) -> str:
    # The time bucket refreshes cached video IDs, which can become unavailable.
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    try:
        response = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet", "type": "video", "videoEmbeddable": "true",
                "videoSyndicated": "true", "maxResults": 3, "regionCode": "KR",
                "q": f"{title} {artist}",
            },
            headers={"X-Goog-Api-Key": key},
            timeout=8,
        )
        response.raise_for_status()
        for item in response.json().get("items", []):
            video_id = item.get("id", {}).get("videoId", "")
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                return video_id
    except (requests.RequestException, ValueError, AttributeError, TypeError):
        raise HTTPException(503, "YouTube 영상 검색을 사용할 수 없어요.") from None
    raise HTTPException(404, "재생할 수 있는 영상을 찾지 못했어요.")


@router.post("/api/reading/playlist/video")
def playlist_video(track: PlaylistTrack) -> dict[str, str]:
    if not os.getenv("YOUTUBE_API_KEY", "").strip():
        raise HTTPException(503, "YouTube 검색 키 설정이 필요해요.")
    title, artist = track.title.strip(), track.artist.strip()
    if not title or not artist:
        raise HTTPException(422, "곡 제목과 아티스트를 입력해주세요.")
    return {"video_id": find_youtube_video(title, artist, int(time() // 3600))}


class ResumeReading(BaseModel):
    session_id: UUID
    isbn: str = Field(pattern=r"^[0-9]{13}$")
    title: str = Field(min_length=1, max_length=500)
    keyword: str | None = Field(default=None, max_length=500)
    total: int | None = Field(default=None, ge=1, le=99999)
    deadline: date | None = None
    daily_limit: int | None = Field(default=None, ge=1, le=199998)
    weekdays_only: bool = False
    authors: list[str] = Field(default_factory=list, max_length=20)
    publisher: str | None = None
    cover_id: str | None = None
    categories: list[str] = Field(default_factory=list, max_length=30)
    language: str | None = None


@router.post("/api/reading/resume", status_code=204)
def resume_reading(request: ResumeReading):
    conditions = {"keyword": request.keyword or request.title, "weekdays_only": request.weekdays_only}
    if request.deadline:
        conditions["deadline"] = request.deadline.isoformat()
    if request.daily_limit:
        conditions["daily_limit"] = request.daily_limit
    edition = request.model_dump(include={"title", "authors", "publisher", "cover_id", "categories", "language"})
    with session_lock:
        resume_book(str(request.session_id), request.isbn, conditions, edition, request.total)


@router.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "index.html")


@router.get("/assets/fonts/RIDIBatang.otf", include_in_schema=False)
def reading_font():
    return FileResponse(ROOT / "assets" / "fonts" / "RIDIBatang.otf", media_type="font/otf")


@router.get("/assets/study/reading-room.webp", include_in_schema=False)
def study_render():
    return FileResponse(ROOT / "assets" / "study" / "reading-room.webp", media_type="image/webp")


@router.get("/assets/study/book-opening.mp4", include_in_schema=False)
def study_book_motion():
    return FileResponse(ROOT / "assets" / "study" / "book-opening.mp4", media_type="video/mp4")


@router.get("/assets/study/shelf-opening.mp4", include_in_schema=False)
def study_shelf_motion():
    return FileResponse(ROOT / "assets" / "study" / "shelf-opening.mp4", media_type="video/mp4")


@router.get("/assets/study/shelf-opened.webp", include_in_schema=False)
def study_shelf_opened():
    return FileResponse(ROOT / "assets" / "study" / "shelf-opened.webp", media_type="image/webp")


@router.get("/assets/study/book-opened.webp", include_in_schema=False)
def study_book_opened():
    return FileResponse(ROOT / "assets" / "study" / "book-opened.webp", media_type="image/webp")


@router.get("/assets/study/book-opened-page.webp", include_in_schema=False)
def study_book_opened_page():
    return FileResponse(ROOT / "assets" / "study" / "book-opened-page.webp", media_type="image/webp")


@router.post("/api/reading/turn", response_model=TurnResult)
def reading_turn(turn: Turn):
    run_id = uuid4().hex
    with session_lock:
        state = run_turn(turn.message, str(turn.session_id), run_id=run_id)
    try:
        events = logging_agent.session(str(turn.session_id), run_id)
    except sqlite3.Error:
        events = []
    plan = None
    if state["schedule"]:
        isbn = state["selected"]
        detail = state["details"].get(isbn, {}).get("data", {})
        book = next((book for book in state["candidates"] if book["isbn13"] == isbn), detail)
        plan = {
            "isbn": isbn,
            "title": book.get("title") or detail.get("title") or isbn,
            "authors": book.get("authors") or [],
            "publisher": book.get("publisher"),
            "categories": book.get("categories") or [],
            "language": book.get("language"),
            "cover_id": book.get("cover_id"),
            "total": state["schedule"][-1]["to_page"],
            "conditions": state["conditions"],
            "schedule": state["schedule"],
        }
    return {
        "message": state["response"],
        "plan": plan,
        "libraries": state.get("library_result"),
        "library_message": state.get("library_message"),
        "needs_library_region": state.get("library_pending", False),
        "selected_isbn": state.get("selected"),
        "choices": state["candidates"] if state.get("needs_pages") or state["response"].startswith("읽을 판본 번호") else [],
        "needs_pages": state.get("needs_pages", False),
        "needs_goal": state.get("needs_goal", False),
        "run_id": run_id,
        "events": events,
    }


COVER_HOSTS = {"image.aladin.co.kr", "image.yes24.com", "bookthumb-phinf.pstatic.net", "shopping-phinf.pstatic.net"}


def trusted_cover_url(url: str | None):
    if not url:
        return None
    source = urlsplit(url)
    if source.scheme not in {"http", "https"} or source.netloc not in COVER_HOSTS:
        return None
    return source._replace(scheme="https").geturl()


class RecommendationRequest(BaseModel):
    reference_isbn: str | None = Field(default=None, pattern=r"^[0-9]{13}$")
    reference_title: str = Field(default="", max_length=500)
    author: str = Field(default="", max_length=150)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2}$")
    exclude_isbns: list[str] = Field(default_factory=list, max_length=200)
    exclude_titles: list[str] = Field(default_factory=list, max_length=200)


def title_key(title: str):
    return "".join(ch for ch in re.sub(r"\([^)]*\)", "", title.lower()) if ch.isalnum())


@router.post("/api/reading/recommendations")
def recommend_books(request: RecommendationRequest):
    excluded = set(request.exclude_isbns)
    titles = {title_key(title) for title in request.exclude_titles}
    books = []

    def add_book(book: dict, reason: str):
        isbn = book.get("isbn13")
        title = book.get("title")
        if not valid_isbn(isbn) or not title:
            return
        key = title_key(title)
        if not key or isbn in excluded or key in titles:
            return
        excluded.add(isbn)
        titles.add(key)
        books.append({**book, "reason": reason})

    def library_data(endpoint, params):
        try:
            data, _ = library_request(endpoint, params)
            return data or {}
        except (requests.RequestException, ValueError):
            return {}

    def catalog_title(book):
        title = (book.get("bookname") or "").strip()
        return re.sub(r"\s*[:：]\s*[가-힣]+\s+(?:장편소설|소설집|소설)$", "", title)

    def catalog_author(book):
        name = re.sub(r"^(?:지은이|글쓴이|글)\s*:\s*", "", book.get("authors") or "")
        return re.split(r"\s*[;；]|\s*\(지은이\)|\s+지음", name, maxsplit=1)[0].strip()

    def add_related(isbn):
        related = library_data("recommandList", {"isbn13": isbn, "type": "mania"})
        for item in related.get("docs") or []:
            book = item.get("book") or {}
            author = catalog_author(book)
            classification = (book.get("class_nm") or "").split(">")[-1].strip()
            reason = "정보나루 연관 도서" + (f" · {classification}" if classification else "")
            add_book({
                "isbn13": book.get("isbn13"), "title": catalog_title(book),
                "authors": [author] if author else [], "publisher": book.get("publisher"),
                "cover_id": None, "cover_url": trusted_cover_url(book.get("bookImageURL")),
            }, reason)
            if len(books) == 6:
                return

    def has_author(book, author):
        return any(title_key(author) == title_key(name) for name in (book.get("authors") or []))

    author = request.author.strip().replace('"', '')
    title = request.reference_title.strip()
    reference_isbn = request.reference_isbn
    if reference_isbn:
        excluded.add(reference_isbn)
        titles.add(title_key(title))
        add_related(reference_isbn)
        if len(books) == 6:
            return {"books": books}
        if not title or not author:
            exact = TOOLS["search_books"].run(keyword=f"isbn:{reference_isbn}")
            if exact["ok"]:
                reference = next((entry for entry in exact["data"]["items"] if entry["isbn13"] == reference_isbn), {})
                title = title or reference.get("title", "")
                author = author or next(iter(reference.get("authors") or []), "")
        if title and author:
            titles.add(title_key(title))
            search = TOOLS["search_books"].run(keyword=f"{title} {author}")
            if search["ok"]:
                same_author = [entry for entry in search["data"]["items"]
                               if entry["isbn13"] != reference_isbn and has_author(entry,author)]
                for entry in same_author[:4]:
                    alternate = entry["isbn13"]
                    if title_key(entry["title"]) != title_key(title):
                        detail = library_data("srchDtlList", {"isbn13":alternate,"loaninfoYN":"N"})
                        matches = [item.get("book") or {} for item in detail.get("detail") or []]
                        if not any(
                            str(book.get("isbn13")) == alternate
                            and title_key(catalog_title(book)) == title_key(title)
                            and title_key(catalog_author(book)) == title_key(author)
                            for book in matches
                        ):
                            continue
                    excluded.add(alternate)
                    titles.add(title_key(entry["title"]))
                    add_related(alternate)
                    if len(books) == 6:
                        return {"books": books}

    if author and len(books) < 6:
        result = TOOLS["search_books"].run(keyword=f'inauthor:"{author}"', language=request.language)
        if result["ok"]:
            for book in result["data"]["items"]:
                if not has_author(book,author):
                    continue
                if request.language and book.get("language") != request.language:
                    continue
                add_book(book, f"{author}의 다른 책")
                if len(books) == 6:
                    break
    return {"books": books}


@router.get("/api/reading/book-title/{isbn}")
def historic_book_title(isbn: str):
    if not valid_isbn(isbn):
        raise HTTPException(404)
    result = TOOLS["search_books"].run(keyword=f"isbn:{isbn}")
    if not result["ok"]:
        return {"title": None}
    return {"title": next((book["title"] for book in result["data"]["items"] if book["isbn13"] == isbn), None)}


@router.get("/api/reading/synopsis/{isbn}")
def reading_synopsis(isbn: str):
    if not valid_isbn(isbn):
        raise HTTPException(404)
    description = None
    try:
        data, _ = library_request("srchDtlList", {"isbn13": isbn, "loaninfoYN": "N"})
        for entry in (data or {}).get("detail") or []:
            book = entry.get("book") or {}
            if str(book.get("isbn13")) == isbn and book.get("description"):
                description = book["description"]
                break
    except (requests.RequestException, ValueError):
        pass
    if not description:
        result = TOOLS["search_books"].run(keyword=f"isbn:{isbn}", include_description=True)
        if result["ok"]:
            description = next(
                (book["description"] for book in result["data"]["items"]
                 if book["isbn13"] == isbn and book.get("description")),
                None,
            )
    text = " ".join(unescape(re.sub(r"<[^>]+>", " ", description or "")).split())
    if len(text) > 135:
        text = text[:135].rstrip(" ,·") + "…"
    return {"synopsis": text or None}


@router.get("/api/reading/loan/{isbn}/{library_code}")
def loan_status(isbn: str, library_code: str):
    if not valid_isbn(isbn) or not library_code.isascii() or not library_code.isdigit() or len(library_code) > 12:
        raise HTTPException(404)
    return {"loan_available": get_loan_status(isbn, library_code)}


@router.get("/api/reading/cover/{volume_id}")
def reading_cover(volume_id: str):
    if not volume_id or len(volume_id) > 40 or not all(c.isascii() and (c.isalnum() or c in "_-") for c in volume_id):
        raise HTTPException(404)
    try:
        image = requests.get(
            "https://books.google.com/books/content",
            params={"id": volume_id, "printsec": "frontcover", "img": 1, "zoom": 1, "source": "gbs_api"},
            timeout=6,
        )
        image.raise_for_status()
    except requests.RequestException:
        raise HTTPException(404) from None
    mime = image.headers.get("content-type", "").split(";")[0]
    if mime not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
        raise HTTPException(404)
    return Response(image.content, media_type=mime, headers={"Cache-Control": "public, max-age=3600"})

@router.get("/api/reading/isbn-cover/{isbn}")
def isbn_cover(isbn: str):
    if not valid_isbn(isbn):
        raise HTTPException(404)
    try:
        data, error = library_request("srchDtlList", {"isbn13": isbn, "loaninfoYN": "N"})
        if error:
            raise HTTPException(404)
        for entry in data.get("detail") or []:
            book = entry.get("book", {})
            url = book.get("bookImageURL")
            if str(book.get("isbn13")) != isbn or not url:
                continue
            secure_url = trusted_cover_url(url)
            if not secure_url:
                continue
            image = requests.get(secure_url, timeout=6, allow_redirects=False)
            mime = image.headers.get("content-type", "").split(";")[0]
            if image.status_code == 200 and mime in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
                return Response(image.content, media_type=mime, headers={"Cache-Control": "public, max-age=86400"})
    except (requests.RequestException, ValueError):
        raise HTTPException(404) from None
    raise HTTPException(404)
