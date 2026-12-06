"""독서 계획 및 소장 도서관 조회 Agent."""

import re
from time import perf_counter
from hashlib import sha256
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from tools import LIBRARY_REGIONS, TOOLS
from reading_events import current_run, events
from reading_intent import normalize_request

MAX_REPLANS = 3
BATCH_SIZE = 2
KST = timezone(timedelta(hours=9))


class State(TypedDict, total=False):
    message: str
    today: str
    conditions: dict
    candidates: list[dict]
    details: dict
    selected: str | None
    previous: str
    plan: list[str]
    results: list[dict]
    excluded: list[dict]
    round: int
    response: str
    schedule: list[dict]
    next_step: str
    library_pending: bool
    library_query: dict | None
    library_result: dict | None
    needs_pages: bool
    needs_goal: bool
    choose_edition: bool
    library_scope: str
    last_library_request: str | None
    library_after_choice: str | None
    library_message: str


# Data4Library district codes used by the first version of location search.
REGION_ALIASES = {
    "충청북도": "충북", "충청남도": "충남", "전라북도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "전북특별자치도": "전북",
}


def province_in(text: str):
    matched = [name for name in (*REGION_ALIASES, *LIBRARY_REGIONS) if re.search(
        rf"(?<![가-힣]){name}(?=$|[^가-힣]|특별시|특별자치|광역시|도(?:에서|에|$)|시(?:에서|에|$)|에서|에|로)", text
    )]
    provinces = {REGION_ALIASES.get(name, name) for name in matched}
    return next(iter(provinces)) if len(provinces) == 1 else None


SEOUL_DISTRICTS = {"마포구": "11140", "종로구": "11010", "강남구": "11230", "송파구": "11240"}


def library_request(state: State, text: str, changes: dict) -> dict:
    explicit = re.match(r"^ISBN (\d{13}) ", text)
    selected = explicit[1] if explicit else state.get("selected")
    if not selected:
        return {**changes, "response": "먼저 찾고 싶은 책의 판본을 선택해주세요. 선택한 다음 도서관을 다시 검색할 수 있어요."}
    district = next((code for name, code in SEOUL_DISTRICTS.items() if name in text), None)
    province = province_in(text)
    nationwide = "전국" in text
    if nationwide:
        region, district = "all", None
    elif district and province in (None, "서울"):
        region = "11"
    elif province:
        region, district = LIBRARY_REGIONS[province], None
    else:
        return {
            **changes, "library_pending": True,
            "response": "조회할 시·도를 알려주세요. 예) 부산, 경기도, 전국",
        }
    scope = "전국" if nationwide else next(
        (name for name, code in SEOUL_DISTRICTS.items() if code == district),
        province or "서울",
    )
    return {
        **changes, "next_step": "library", "plan": ["find_libraries"],
        "library_query": {"isbn13": selected, "region": region, "district": district},
        "library_scope": scope,
        "last_library_request": text[explicit.end():] if explicit else text,
    }


def call_tool(name, **arguments):
    safe_arguments = {key: arguments[key] for key in ("isbn13", "region", "district") if key in arguments}
    if "keyword" in arguments:
        normalized = " ".join(arguments["keyword"].casefold().split())
        safe_arguments["query_signature"] = sha256(normalized.encode()).hexdigest()
    events.publish("tool.started", tool=name, arguments=safe_arguments)
    started = perf_counter()
    result = TOOLS[name].run(**arguments)
    data = result.get("data") or {}
    summary = {key: data[key] for key in ("page_count", "total_found", "failed_regions") if key in data}
    for key in ("items", "libraries"):
        if key in data:
            summary[f"{key}_count"] = len(data[key])
    events.publish(
        "tool.finished", tool=name, ok=result["ok"],
        code=result.get("error", {}).get("code"),
        duration_ms=round((perf_counter() - started) * 1000), summary=summary,
    )
    return result


def lookup_libraries(state: State) -> dict:
    events.publish("plan.created", tools=["find_libraries"], reason="loan_location")
    result = call_tool("find_libraries", **state["library_query"])
    if not result["ok"]:
        message = result["error"]["message"]
        if result["error"]["code"] == "NO_DATA":
            message = f"{state['library_scope']}에서 이 판본의 소장 기록을 찾지 못했어요. 같은 책의 다른 출판사 판본도 확인해 보세요."
        return {"library_message": message}
    data = result["data"]
    libraries = data["libraries"]
    partial = f" 일부 조회에 실패한 지역이 {data['failed_regions']}곳 있어요." if data.get("failed_regions") else ""
    return {
        "library_result": data,
        "library_message": f"{state['library_scope']} 소장 도서관 {len(libraries)}곳을 찾았어요. 대출 상태는 전날 기준입니다.{partial}",
    }



def analyze(state: State) -> dict:
    text = state["message"].strip()
    changes = {
        "plan": [], "results": [], "excluded": [], "schedule": [],
        "round": 0, "response": "", "next_step": "plan",
        "library_pending": False, "library_query": None, "library_result": None,
        "library_after_choice": None, "library_message": "",
        "needs_pages": False, "needs_goal": False, "choose_edition": False,
    }
    if text == "판본 바꾸기" and state.get("candidates"):
        return {
            **changes, "library_after_choice": state.get("last_library_request") or state.get("library_after_choice"),
            "response": "읽을 판본 번호를 골라주세요.",
        }
    if text == "판본 바꾸기":
        return {**changes, "response": "판본 목록을 다시 불러오려면 책 제목을 입력해주세요."}
    region_reply = state.get("library_pending") and (
        "전국" in text or province_in(text) or any(name in text for name in SEOUL_DISTRICTS)
    )
    library_intent = re.search(r"도서관|빌릴|빌려|대출", text)
    combined = re.match(r"^(.+?)\s+(\d+\s*(?:주|일))(?=\s|동안|까지|안에|이내)", text) if library_intent else None
    if combined:
        title = re.sub(r"(?:을|를)$", "", combined[1].strip()).strip("《》")
        changes["library_after_choice"] = text
        text = f"《{title}》 {combined[2]} 안에"
    elif region_reply or library_intent:
        return library_request(state, text, changes)
    elif re.fullmatch(r"\d+\s*번(?:으로|으로 해줘|으로 할게)?[.!]?", text):
        changes["library_after_choice"] = state.get("library_after_choice")
    # Explicit ISBNs and numbered choices need no model interpretation.
    shorthand = re.fullmatch(
        r"(.+?)\s+(\d{1,4}\s*(?:주|일))(?:\s*(?:동안|안에|이내))?[.!,; ]+"
        r"(?:총\s*)?(\d{1,5})\s*(쪽|페이지|장)[.!]?",
        text,
    )
    if shorthand:
        title = shorthand[1].strip().strip("《》")
        text = f"《{title}》 {shorthand[2]} 안에 총 {shorthand[3]}{shorthand[4]}"
    short_goal = re.fullmatch(r"(.+?)\s+(\d{1,4}\s*(?:주|일))(?:\s*(?:동안|안에|이내))?[.!]?", text)
    if short_goal and not re.match(r"^(?:하루|매일|주말|평일|같은|이 책|그 책)", short_goal[1]):
        title = short_goal[1].strip().strip("《》")
        text = f"《{title}》 {short_goal[2]} 안에"
    else:
        short_goal = None
    goal_only = re.fullmatch(r"(?:\d{1,4}\s*(?:주|일)\s*안에|하루\s*\d{1,5}\s*(?:쪽|장))", text)
    if not (combined or shorthand or short_goal or goal_only) and not re.fullmatch(r"(?:안녕(?:하세요)?[!?. ]*|도움말|사용법|(?:ISBN\s*[:：]?\s*)?\d{13}|\d+\s*번.*|(?:총\s*)?\d+\s*(?:쪽|페이지|장).*|다른 (?:판본|후보))", text, re.I):
        normalized, status = normalize_request(
            text, state["today"], state.get("conditions", {}).get("keyword")
        )
        if normalized:
            decision = "reading_request"
            reason = "The model extracted explicit reading constraints or a book identifier."
        elif status == "empty":
            decision = "no_explicit_conditions"
            reason = "The model returned no actionable reading conditions."
        else:
            decision = "rule_fallback"
            reason = "Model interpretation was unavailable, so the original request goes to the rule parser."
        events.publish("model.intent", status=status, decision=decision, reason=reason)
        text = normalized or text
    if re.fullmatch(r"(안녕(하세요)?[!?. ]*|도움말|사용법)", text):
        return {**changes, "response": "책 제목과 목표를 알려주세요. 예) 데미안을 2주 안에 읽고 싶어."}

    conditions = dict(state.get("conditions", {}))
    result = {
        **changes, "conditions": conditions,
        "candidates": state.get("candidates", []),
        "details": {
            isbn: detail for isbn, detail in state.get("details", {}).items()
            if detail["ok"] or detail["error"]["code"] in {"NO_PAGE_COUNT", "NOT_FOUND"}
        },
        "selected": state.get("selected"),
    }

    title = re.search(r"《([^》]+)》|「([^」]+)」|[\x22']([^\x22']+)[\x22']", text)
    named = re.match(
        r"^(?:책\s*[:：]\s*)?(.+?)(?:을|를)?\s+(?:(?:\d+\s*(?:주|일)|[0-9]{4}-[0-9]{2}-[0-9]{2})\s*(?:안에|동안|이내|까지)?\s*)?읽고",
        text,
    )
    explicit = re.match(r"^책\s*[:：]\s*(.+)$", text)
    keyword = next((part for part in title.groups() if part), None) if title else None
    if not keyword and named:
        subject = named[1].strip().removeprefix("내가 ").removeprefix("저는 ")
        if subject not in {"이 책", "같은 책", "다른 책", "그 책", "주말 빼고", "평일만"} and not re.match(r"^(?:\d|하루|같은 조건|기간|주말|평일)", subject):
            keyword = subject
    if not keyword and explicit and not named:
        keyword = explicit[1].strip()
    if keyword:
        old_keyword = conditions.get("keyword")
        same_book = bool(old_keyword) and re.sub(r"\s+", "", old_keyword).casefold() == re.sub(r"\s+", "", keyword).casefold()
        retry = state.get("needs_pages") or (
            state.get("selected") and not state.get("details", {}).get(state["selected"], {}).get("ok")
            and not conditions.get("manual_pages")
        )
        if not same_book:
            for key in ("manual_pages", "deadline", "daily_limit"):
                conditions.pop(key, None)
            result["last_library_request"] = None
        if not same_book or retry:
            conditions["keyword"] = keyword
            result.update(candidates=[], details={}, selected=None, choose_edition=bool(retry))

    duration = re.search(r"(\d{1,4})\s*(주|일)\s*(?:안에|이내|동안|로|로만|만|정도|$)", text)
    deadline = re.search(r"\b(\d{4}-\d{2}-\d{2})\s*까지", text)
    no_deadline = re.search(r"기간\s*(?:상관\s*없이|제한\s*없이|없이)|목표일\s*없이|기한\s*없이", text)
    if no_deadline:
        conditions.pop("deadline", None)
    if deadline:
        try:
            conditions["deadline"] = date.fromisoformat(deadline[1]).isoformat()
        except ValueError:
            return {**changes, "response": "유효한 목표일을 YYYY-MM-DD 형식으로 알려주세요."}
    elif duration:
        days = int(duration[1]) * (7 if duration[2] == "주" else 1)
        if not 1 <= days <= 366:
            return {**changes, "response": "1일에서 366일 사이의 기간을 알려주세요."}
        conditions["deadline"] = (date.fromisoformat(state["today"]) + timedelta(days=days - 1)).isoformat()

    daily = re.search(r"(?:하루(?:에)?|매일)\s*(?:최대\s*)?(\d{1,5})\s*(쪽|페이지|장)", text)
    if daily:
        amount = int(daily[1])
        if amount == 0:
            return {**changes, "response": "하루에 읽을 수 있는 분량은 1쪽 이상으로 입력해주세요."}
        conditions["daily_limit"] = amount * 2 if daily[2] == "장" else amount
    if re.search(r"평일만|주말(?:은|에는|에)?\s*(?:빼|제외|못|어려)", text):
        conditions["weekdays_only"] = True
    elif re.search(r"주말(?:도|에도)\s*(?:포함|읽|가능)|매일\s*읽", text):
        conditions["weekdays_only"] = False

    choice = re.fullmatch(r"(\d+)\s*번(?:으로|으로 해줘|으로 할게)?[.!]?", text)
    isbn = re.fullmatch(r"(?:ISBN\s*[:：]?\s*)?(\d{13})", text, re.I)
    if choice:
        index = int(choice[1]) - 1
        if not 0 <= index < len(result["candidates"]):
            return {**changes, "response": "목록에 있는 판본 번호를 선택해주세요."}
        new_isbn = result["candidates"][index]["isbn13"]
        if result["selected"] and result["selected"] != new_isbn:
            conditions.pop("manual_pages", None)
        result["selected"] = new_isbn
    elif isbn:
        if isbn[1] != result["selected"]:
            conditions.pop("manual_pages", None)
        result["selected"] = isbn[1]
    elif re.search(r"다른 (?:판본|후보)", text):
        result["selected"] = None
        conditions.pop("manual_pages", None)
    elif re.search(r"다른 책", text) and not keyword:
        return {**changes, "response": "새로 찾을 책 제목이나 주제를 알려주세요. 예) 책: 추리소설"}

    manual = re.fullmatch(r"(?:총\s*)?(\d{1,5})\s*(쪽|페이지|장)(?:이야|이에요|입니다)?[.!]?", text)
    if not manual:
        manual = re.search(r"(?:^|\s)총\s*(\d{1,5})\s*(쪽|페이지|장)(?:\s|[.!]|$)", text)
    if manual:
        if not (result["selected"] or keyword or result["candidates"]) or int(manual[1]) < 1:
            return {**changes, "response": "판본을 먼저 선택한 다음 총 페이지 수를 알려주세요."}
        conditions["manual_pages"] = int(manual[1]) * (2 if manual[2] == "장" else 1)
    if not any((keyword, duration, deadline, no_deadline, daily, choice, isbn, manual,
                re.search(r"평일|주말|매일 읽|다른 판본|다른 후보", text))):
        return {**changes, "response": "책 제목이나 바꿀 조건을 알려주세요. 예) 데미안을 2주 안에 읽고 싶어."}
    return result


def make_plan(state: State) -> dict:
    conditions = state["conditions"]
    selected = state.get("selected")
    candidates = state.get("candidates", [])
    if not (selected or conditions.get("keyword")):
        return {"response": "읽고 싶은 책 제목이나 ISBN을 알려주세요."}
    if not selected and not candidates:
        return {"plan": ["search_books", "get_book_details"]}
    if conditions.get("manual_pages") or (selected and selected in state["details"]):
        return {"plan": []}
    return {"plan": ["get_book_details"]}


def execute(state: State) -> dict:
    results = list(state["results"])
    candidates = list(state.get("candidates", []))
    details = dict(state["details"])

    def call(name, **args):
        result = call_tool(name, **args)
        results.append({"tool": name, "input": args, **result})
        return result

    if "search_books" in state["plan"]:
        found = call("search_books", keyword=state["conditions"]["keyword"])
        if not found["ok"]:
            return {"results": results}
        candidates = list({book["isbn13"]: book for book in found["data"]["items"]}.values())

    selected = state.get("selected")
    daily_limit = state["conditions"].get("daily_limit")
    if selected:
        targets = [selected]
    elif state.get("choose_edition"):
        targets = []
    elif len(candidates) == 1:
        selected = candidates[0]["isbn13"]
        targets = [selected]
    elif daily_limit and state["conditions"].get("deadline"):
        targets = [book["isbn13"] for book in candidates]
    else:
        targets = []
    if "get_book_details" in state["plan"] and not state["conditions"].get("manual_pages"):
        pending = [isbn for isbn in targets if isbn not in details]
        for isbn in pending[:BATCH_SIZE]:
            detail = call("get_book_details", isbn13=isbn)
            if not detail["ok"]:
                matches = [book for book in candidates if book["isbn13"] == isbn]
                if not matches:
                    events.publish("plan.created", tools=["search_books"], reason="page_count_fallback")
                    found = call("search_books", keyword=f"isbn:{isbn}")
                    if found["ok"]:
                        matches = [book for book in found["data"]["items"] if book["isbn13"] == isbn]
                if matches and type(matches[0].get("page_count")) is int and matches[0]["page_count"] > 0:
                    detail = {"ok": True, "data": {**matches[0], "source": "Google Books"}}
            details[isbn] = detail
    return {"results": results, "candidates": candidates, "selected": selected, "details": details}


def summarize_book(book: dict) -> str:
    authors = ", ".join(book.get("authors") or [])
    return " · ".join(part for part in (book["title"], authors, book.get("publisher"), book["isbn13"]) if part)


def plan_by_daily_limit(state: State, isbn: str, limit: int) -> dict:
    detail = state["details"].get(isbn, {})
    manual_pages = state["conditions"].get("manual_pages")
    if not manual_pages and not detail.get("ok"):
        return {"needs_pages": True, "response": "이 판본의 쪽수를 확인하지 못했어요. 아래에서 다른 판본을 고르거나 총 쪽수를 입력해주세요."}
    data = detail.get("data", {})
    book = next((book for book in state["candidates"] if book["isbn13"] == isbn), {})
    title = data.get("title") or book.get("title") or "선택한 판본"
    pages = manual_pages or data["page_count"]
    source = "사용자 입력" if manual_pages else data.get("source", "Open Library")
    day = date.fromisoformat(state["today"])
    schedule = []
    for start in range(1, pages + 1, limit):
        while state["conditions"].get("weekdays_only") and day.weekday() >= 5:
            day += timedelta(days=1)
        schedule.append({"date": day.isoformat(), "from_page": start, "to_page": min(start + limit - 1, pages)})
        day += timedelta(days=1)
    return {
        "schedule": schedule,
        "response": (
            f"《{title}》({isbn}) {pages}쪽 · 출처 {source}\n"
            f"하루 최대 {limit}쪽씩 읽으면 독서일 {len(schedule)}일이 걸려요. "
            f"예상 완독일은 {schedule[-1]['date']}이에요."
        ),
    }


def judge(state: State) -> dict:
    conditions = state["conditions"]
    candidates = state.get("candidates", [])
    selected = state.get("selected")
    if not candidates and not selected:
        last = state["results"][-1]
        return {"response": f"책 후보를 가져오지 못했어요. {last['error']['message']} ({last['error']['code']})"}
    if not selected and (state.get("choose_edition") or conditions.get("manual_pages") or not (conditions.get("daily_limit") and conditions.get("deadline"))):
        options = "\n".join(f"{i}. {summarize_book(book)}" for i, book in enumerate(candidates, 1))
        return {"response": f"읽을 판본 번호를 골라주세요. 예) 1번\n{options}"}
    limit = conditions.get("daily_limit")
    if not (conditions.get("deadline") or limit):
        return {"needs_goal": True, "response": "읽을 기간이나 하루 분량을 골라주세요."}
    if not conditions.get("deadline"):
        return plan_by_daily_limit(state, selected, limit)

    today = date.fromisoformat(state["today"])
    deadline = date.fromisoformat(conditions["deadline"])
    span = (deadline - today).days + 1
    if not 1 <= span <= 366:
        return {"response": "오늘부터 366일 안의 목표일을 알려주세요."}
    dates = [today + timedelta(days=i) for i in range(span)]
    dates = [day for day in dates if not conditions.get("weekdays_only") or day.weekday() < 5]
    if not dates:
        return {"response": "목표일까지 평일이 없어요. 목표일을 늘리거나 주말도 포함해주세요."}

    limit = conditions.get("daily_limit")
    details = state["details"]
    excluded = []
    by_isbn = {book["isbn13"]: book for book in candidates}
    considered = [selected] if selected else list(by_isbn)
    for isbn in considered:
        detail = details.get(isbn)
        book = by_isbn.get(isbn, {"title": "선택한 판본", "isbn13": isbn})
        if selected and conditions.get("manual_pages"):
            data = {"page_count": conditions["manual_pages"], "source": "사용자 입력"}
        elif not detail:
            continue
        elif not detail["ok"]:
            excluded.append({"isbn13": isbn, "title": book["title"], "reason": detail["error"]["message"]})
            continue
        else:
            data = detail["data"]
        pages = data["page_count"]
        needed = (pages + len(dates) - 1) // len(dates)
        if limit and needed > limit:
            required_days = (pages + limit - 1) // limit
            excluded.append({
                "isbn13": isbn, "title": book["title"],
                "reason": f"{pages}쪽으로 읽을 수 있는 {len(dates) * limit}쪽을 초과해요. 하루 최소 {needed}쪽 또는 독서일 {required_days}일이 필요해요.",
            })
            continue
        schedule = []
        for index, day in enumerate(dates):
            previous = (index * pages + len(dates) - 1) // len(dates)
            end = ((index + 1) * pages + len(dates) - 1) // len(dates)
            if end > previous:
                schedule.append({"date": day.isoformat(), "from_page": previous + 1, "to_page": end})
        source = data.get("source", "Open Library")
        title = data.get("title") or book["title"]
        rule = f"하루 상한 {limit}쪽" if limit else "읽을 수 있는 날에 고르게 배분"
        return {
            "selected": isbn, "schedule": schedule, "excluded": excluded,
            "response": (f"《{title}》({isbn}) {pages}쪽 · 출처 {source}\n"
                         f"목표일 {deadline} · 독서 가능일 {len(dates)}일 · {rule}\n"
                         f"하루 최대 {needed}쪽씩 읽으면 기한 안에 완독할 수 있어요."),
        }
    if not selected and any(isbn not in details for isbn in considered):
        if state["round"] < MAX_REPLANS:
            return {"next_step": "replan", "excluded": excluded}
        return {"excluded": excluded, "response": f"재계획 상한({MAX_REPLANS}회)에 도달했어요. 하루 분량이나 목표일을 바꿔 다시 시도할 수 있어요."}
    if selected and not conditions.get("manual_pages") and not details.get(selected, {}).get("ok"):
        return {"needs_pages": True, "response": "이 판본의 쪽수를 확인하지 못했어요. 아래에서 다른 판본을 고르거나 총 쪽수를 입력해주세요."}
    return {"excluded": excluded, "response": "확인한 후보 중 현재 조건을 충족하는 판본이 없어요. 목표일이나 하루 분량을 바꾸거나 다른 판본을 선택해주세요."}


def replan(state: State) -> dict:
    return {"round": state["round"] + 1, "plan": ["get_book_details"], "next_step": "judge"}


def finish_library_request(state: State) -> dict:
    request = library_request(state, state["library_after_choice"], {"library_after_choice": None})
    if not request.get("library_query"):
        return {**request, "response": state["response"], "library_message": request["response"]}
    return {**request, "plan": [*state["plan"], "find_libraries"], **lookup_libraries({**state, **request})}


def respond(state: State) -> dict:
    response = state["response"] or state.get("library_message", "")
    if state["excluded"]:
        response += "\n\n제외한 후보\n" + "\n".join(
            f"- {book['title']} ({book['isbn13']}) · {book['reason']}" for book in state["excluded"]
        )
    return {"response": response, "previous": response}


def observe_stage(name, handler):
    def run(state: State) -> dict:
        events.publish("stage.started", stage=name)
        started = perf_counter()
        try:
            result = handler(state)
        except Exception:
            events.publish("stage.failed", stage=name, duration_ms=round((perf_counter() - started) * 1000))
            raise
        if name in {"plan", "replan"}:
            events.publish("plan.created", tools=result.get("plan", []), replan=name == "replan")
        if name == "judge":
            events.publish("plan.judged", schedule_days=len(result.get("schedule", [])),
                           excluded_count=len(result.get("excluded", [])), replan=result.get("next_step") == "replan")
        events.publish("stage.finished", stage=name, duration_ms=round((perf_counter() - started) * 1000))
        return result
    return run


graph = StateGraph(State)
for name, handler in (
    ("analyze", analyze), ("plan", make_plan), ("execute", execute),
    ("judge", judge), ("replan", replan), ("respond", respond), ("library", lookup_libraries),
    ("library_after_plan", finish_library_request),
):
    graph.add_node(name, observe_stage(name, handler), input_schema=State)
graph.add_edge(START, "analyze")
graph.add_conditional_edges(
    "analyze", lambda s: "respond" if s["response"] else s["next_step"], ["respond", "plan", "library"]
)
graph.add_edge("library", "respond")
graph.add_conditional_edges("plan", lambda s: "respond" if s["response"] else "execute", ["respond", "execute"])
graph.add_edge("execute", "judge")
def after_judge(state: State):
    if state["next_step"] == "replan":
        return "replan"
    if state.get("selected") and state.get("library_after_choice"):
        return "library_after_plan"
    return "respond"


graph.add_conditional_edges("judge", after_judge, ["replan", "library_after_plan", "respond"])
graph.add_edge("library_after_plan", "respond")
graph.add_edge("replan", "execute")
graph.add_edge("respond", END)
planner = graph.compile(checkpointer=InMemorySaver())


def resume_book(session_id: str, isbn: str, conditions: dict, edition: dict, total: int | None):
    details = {}
    if total:
        details[isbn] = {
            "ok": True,
            "data": {**edition, "isbn13": isbn, "page_count": total, "source": "저장된 독서 계획"},
        }
    planner.update_state(
        {"configurable": {"thread_id": session_id}},
        {"conditions": conditions, "selected": isbn, "candidates": [], "details": details},
        as_node="respond",
    )


def run_turn(message: str, session_id: str, today: date | None = None, *, run_id: str | None = None) -> State:
    start = today or datetime.now(KST).date()
    token = current_run.set((session_id, run_id or uuid4().hex))
    events.publish("session.start")
    try:
        result = planner.invoke(
            {"message": message, "today": start.isoformat()},
            {"configurable": {"thread_id": session_id}},
        )
    except Exception:
        events.publish("session.failed")
        raise
    else:
        events.publish("session.end", schedule_days=len(result["schedule"]))
        return result
    finally:
        current_run.reset(token)



def main():
    import argparse
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("--events", action="store_true", help="실행 이벤트를 터미널에 표시")
    parser.add_argument("--save-logs", action="store_true", help="실행 로그를 SQLite에 저장")
    args = parser.parse_args()
    if args.save_logs:
        from reading_logging import logging_agent
        events.subscribe(logging_agent.on_event)
    if args.events:
        events.subscribe(lambda event: print(json.dumps(event, ensure_ascii=False)))
    session_id = str(uuid4())
    print("독서 플래너 · 종료하려면 Enter")
    while message := input("\n나 > ").strip():
        state = run_turn(message, session_id)
        print(state["response"])
        if state.get("library_result"):
            for library in state["library_result"]["libraries"]:
                print(f"{library['name']} · {library.get('address') or ''}")
        for row in state["schedule"]:
            print(f"{row['date']} · {row['from_page']}~{row['to_page']}쪽")


if __name__ == "__main__":
    main()
