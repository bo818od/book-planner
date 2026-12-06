"""독서 플래너 1일차 외부 API Tool."""
import os
from datetime import date, datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

# ── ① 약속: 성공도 실패도 같은 모양 ──────────────────────────
def ok(data):
    return {"ok": True, "data": data}

def fail(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}

# 실패 코드 — 내 도메인에 꼭 필요하면 하나씩 더한다 (예: 영화의 NO_RUNTIME)
#   BAD_ARGUMENT    입력이 규격과 다르다 (빈 값 · 형식 틀림 · 모르는 인자)
#   INVALID_KEY     키가 없거나 틀렸다
#   NOT_FOUND       찾는 대상이 없다 (없는 식별자)
#   NO_DATA         조회는 됐지만 결과가 비었다
#   UPSTREAM_ERROR  외부 API 가 응답하지 않았다 (시간 초과 · 서버 오류)

# ── ② Tool 명함: 이름 · 설명 · 입력 규격 · 함수 ──────────────
@dataclass
class Tool:
    name: str             # 이름표
    description: str      # 언제 쓰는지 (모델이 읽는다)
    parameters: dict      # 입력 규격 (JSON Schema)
    func: Callable        # 실제로 일하는 함수

    def run(self, **kwargs):
        try:
            return self.func(**kwargs)
        except TypeError:
            return fail("BAD_ARGUMENT", "입력값이 규약과 다릅니다.")
        except Exception:
            return fail("UPSTREAM_ERROR", "Tool 실행 중 오류입니다.")

def fetch_json(url, params):
    response = requests.get(url, params=params, timeout=10)
    if response.status_code in (401, 403):
        return None, fail("INVALID_KEY", "API 인증 또는 접근 권한을 확인하세요.")
    if response.status_code == 429:
        return None, fail("RATE_LIMITED", "API 호출 한도와 키 설정을 확인하세요.")
    response.raise_for_status()
    return response.json(), None


def search_books(keyword: str, language: str | None = None, as_of: str | None = None, *, include_description: bool = False):
    if not isinstance(keyword, str) or not keyword.strip():
        return fail("BAD_ARGUMENT", "검색어를 입력하세요.")
    today = datetime.now(timezone(timedelta(hours=9))).date()
    try:
        requested = date.fromisoformat(as_of) if as_of is not None else today
    except (TypeError, ValueError):
        return fail("BAD_ARGUMENT", "기준일은 YYYY-MM-DD 형식으로 입력하세요.")
    params = {"q": keyword.strip(), "maxResults": 10, "printType": "books"}
    if language:
        params["langRestrict"] = language
    key = os.getenv("GOOGLE_BOOKS_API_KEY")
    if not key or not key.strip():
        return fail("INVALID_KEY", "Google Books API 키 설정을 확인해주세요.")
    params["key"] = key
    body, error = fetch_json("https://www.googleapis.com/books/v1/volumes", params)
    if error:
        return error
    books = []
    for item in body.get("items", []):
        info = item.get("volumeInfo", {})
        isbn = next(
            (entry["identifier"] for entry in info.get("industryIdentifiers", [])
             if entry.get("type") == "ISBN_13" and valid_isbn(entry.get("identifier"))),
            None,
        )
        if isbn and info.get("title"):
            books.append({
                "isbn13": isbn, "title": info["title"], "authors": info.get("authors"),
                "publisher": info.get("publisher"), "page_count": info.get("pageCount"),
                "categories": info.get("categories") or [], "language": info.get("language"),
                **({"description": info.get("description")} if include_description else {}),
                "cover_id": item.get("id") if (info.get("imageLinks") or {}).get("thumbnail") else None,
            })
    if not books:
        return fail("NO_DATA", "ISBN-13이 있는 검색 결과가 없습니다.")
    return ok({
        "items": books, "requested_as_of": requested.isoformat(), "effective_as_of": today.isoformat(),
        "date_notice": None if requested == today else "해당 날짜의 도서 목록을 조회할 수 없어 현재 목록을 사용했어요.",
    })


def valid_isbn(value):
    return isinstance(value, str) and len(value) == 13 and value.isascii() and value.isdigit()


def get_book_details(isbn13: str):
    if not valid_isbn(isbn13):
        return fail("BAD_ARGUMENT", "ISBN-13을 숫자 13자리로 입력하세요.")
    book_key = f"ISBN:{isbn13}"
    body, error = fetch_json(
        "https://openlibrary.org/api/books",
        {"bibkeys": book_key, "jscmd": "data", "format": "json"},
    )
    if error:
        return error
    book = body.get(book_key)
    if not book:
        return fail("NOT_FOUND", "해당 ISBN의 판본을 찾지 못했습니다.")
    pages = book.get("number_of_pages")
    if type(pages) is not int or pages <= 0:
        return fail("NO_PAGE_COUNT", "해당 판본의 페이지 수를 확인할 수 없습니다.")
    return ok({"isbn13": isbn13, "title": book.get("title"), "page_count": pages})


def library_request(endpoint, params):
    key = os.getenv("DATA4LIBRARY_AUTH_KEY")
    if not key:
        return None, fail("INVALID_KEY", "DATA4LIBRARY_AUTH_KEY를 설정하세요.")
    body, error = fetch_json(
        f"https://data4library.kr/api/{endpoint}",
        {**params, "authKey": key, "format": "json"},
    )
    if error:
        return None, error
    response = body.get("response")
    if not isinstance(response, dict):
        return None, fail("UPSTREAM_ERROR", "도서관 정보나루가 요청을 처리하지 못했습니다.")
    message = str(response.get("error") or "")
    if message:
        if "500" in message and "IP 등록" in message:
            return None, fail("RATE_LIMITED", "도서관 정보나루의 하루 500건 한도에 도달했어요. 계속 이용하려면 정보나루에 사용 IP를 등록해야 해요.")
        return None, fail("UPSTREAM_ERROR", "도서관 정보나루가 요청을 처리하지 못했습니다.")
    return response, None


LIBRARY_REGIONS = {
    "서울": "11", "부산": "21", "대구": "22", "인천": "23", "광주": "24",
    "대전": "25", "울산": "26", "세종": "29", "경기": "31", "강원": "32",
    "충북": "33", "충남": "34", "전북": "35", "전남": "36", "경북": "37",
    "경남": "38", "제주": "39",
}


def find_libraries(isbn13: str, region: str, district: str | None = None):
    if not valid_isbn(isbn13) or region not in (*LIBRARY_REGIONS.values(), "all"):
        return fail("BAD_ARGUMENT", "ISBN-13과 광역 지역코드를 확인해주세요.")
    params = {"isbn": isbn13, "pageSize": 100 if region == "all" else 5}
    stop_lookup = Event()
    if district is not None:
        if region == "all" or not isinstance(district, str) or not district.isascii() or not district.isdigit() or not district.startswith(region) or len(district) != 5:
            return fail("BAD_ARGUMENT", "광역 지역과 일치하는 다섯 자리 시군구 코드를 입력하세요.")
        params["dtl_region"] = district

    def fetch_region(code):
        entries = {}
        total = 0
        page = 1
        while not stop_lookup.is_set():
            try:
                response, error = library_request("libSrchByBook", {**params, "region": code, "pageNo": page})
            except requests.RequestException:
                response, error = None, fail("UPSTREAM_ERROR", "도서관 정보나루에 연결하지 못했어요.")
            if error:
                if error["error"]["code"] in {"RATE_LIMITED", "INVALID_KEY"}:
                    stop_lookup.set()
                return entries, total, error
            total = int(response.get("numFound") or 0)
            rows = response.get("libs") or []
            before = len(entries)
            for entry in rows:
                library = entry.get("lib") or {}
                if library.get("libCode"):
                    entries[str(library["libCode"])] = library
            if region != "all" or len(entries) >= total:
                return entries, total, None
            if len(entries) == before:
                return entries, total, fail("UPSTREAM_ERROR", "소장 도서관 일부를 가져오지 못했어요.")
            page += 1
        return entries, total, fail("QUERY_STOPPED", "다른 지역 조회가 중단됐어요.")

    if region == "all":
        with ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(pool.map(fetch_region, LIBRARY_REGIONS.values()))
    else:
        responses = [fetch_region(region)]

    holdings = {}
    for entries, _, _ in responses:
        holdings.update(entries)
    failed_regions = sum(error is not None for _, _, error in responses)
    if not holdings:
        error = next((error for _, _, error in responses if error and error["error"]["code"] != "QUERY_STOPPED"), None)
        return error or fail("NO_DATA", "해당 지역에서 이 책을 소장한 도서관을 찾지 못했습니다.")
    libraries = [
        {
            "library_code": code,
            "name": library.get("libName"),
            "address": library.get("address") or None,
            "latitude": library.get("latitude"),
            "longitude": library.get("longitude"),
        }
        for code, library in holdings.items()
    ]
    return ok({
        "isbn13": isbn13, "libraries": libraries,
        "total_found": sum(total for _, total, _ in responses),
        "failed_regions": failed_regions,
    })


def get_loan_status(isbn13: str, library_code: str):
    try:
        response, _ = library_request("bookExist", {"isbn13": isbn13, "libCode": library_code})
    except requests.RequestException:
        return None
    result = (response or {}).get("result") or {}
    return {"Y": True, "N": False}.get(result.get("loanAvailable"))


ISBN = {"type": "string", "pattern": "^[0-9]{13}$"}
TOOLS = {tool.name: tool for tool in [
    Tool("search_books", "주제나 제목으로 읽을 책 후보와 ISBN이 필요할 때 호출한다.",
         {"type": "object", "properties": {"keyword": {"type": "string", "minLength": 1}, "language": {"type": "string"},
          "as_of": {"type": "string", "format": "date"}},
          "required": ["keyword"], "additionalProperties": False}, search_books),
    Tool("get_book_details", "후보 판본의 페이지 수를 확인할 때 호출한다.",
         {"type": "object", "properties": {"isbn13": ISBN},
          "required": ["isbn13"], "additionalProperties": False}, get_book_details),
    Tool("find_libraries", "선택한 책을 소장한 지역 도서관과 위치를 확인할 때 호출한다.",
         {"type": "object", "properties": {
             "isbn13": ISBN,
             "region": {"type": "string", "enum": [*LIBRARY_REGIONS.values(), "all"]},
             "district": {"type": "string", "pattern": "^[0-9]{5}$"},
          }, "required": ["isbn13", "region"], "additionalProperties": False}, find_libraries),
]}


def catalog():
    return [{"name": tool.name, "description": tool.description, "parameters": tool.parameters}
            for tool in TOOLS.values()]


if __name__ == "__main__":
    import json
    import sys

    print(json.dumps(catalog(), ensure_ascii=False, indent=2))
    for tool in TOOLS.values():
        print(tool.name, "필수 입력 누락:", tool.run())
    if len(sys.argv) > 1:
        isbn = sys.argv[1]
        for name, args in (
            ("search_books", {"keyword": f"isbn:{isbn}"}),
            ("get_book_details", {"isbn13": isbn}),
            ("find_libraries", {"isbn13": isbn, "region": "11"}),
        ):
            print(name, TOOLS[name].run(**args))
