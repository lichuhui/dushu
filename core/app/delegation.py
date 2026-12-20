"""Deterministic natural-language delegation draft extraction (Step 09).

Parsing is pure and side-effect free: ambiguous assignees/articles/task types never pick
a candidate, and callers must persist only a draft (never a task) until explicit confirmation.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from app.errors import ValidationError

TASK_TYPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "review": ("审阅", "复核", "评审", "校对", "检查"),
    "summarize": ("总结", "摘要", "概括"),
    "revise": ("修改", "修订", "润色", "改写"),
    "analyze": ("分析", "评估"),
    "extract": ("提取", "抽取", "整理"),
    "draft": ("起草", "撰写"),
}
TASK_TYPES: tuple[str, ...] = (*TASK_TYPE_KEYWORDS, "general")

_QUOTED = re.compile("《([^》]+)》")
_DATE_FULL = re.compile(r"(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})\s*日?")
_DATE_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_REL_DAYS = re.compile(r"(\d+)\s*天(?:内|之内)")
_RESULT_DEST = re.compile(
    r"(?:结果|成果|输出|交付|提交)(?:放|提交|输出|发|保存)?(?:到|至|给)\s*([^\s\uff0c,\u3002\uff1b;]+)"
)
_ITEM_LINE = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)\u3001])\s*(.+?)\s*$", re.MULTILINE)
_CONSTRAINT_LINE = re.compile(
    r"^\s*(?:\u7ea6\u675f|\u8981\u6c42|\u9650\u5236|\u6ce8\u610f)[:\uff1a]\s*(.+?)\s*$",
    re.MULTILINE,
)
_SENTENCE_SPLIT = re.compile(r"[\n\u3002\uff1b;]+")
_PERMISSION_PHRASE = re.compile(
    r"(?:\u5141\u8bb8|\u53ef\u4ee5|\u53ef|\u4e0d\u5f97|\u7981\u6b62|\u4e0d\u53ef)?(?:\u4fee\u6539|\u7f16\u8f91)\u539f\u6587"
)


def _ambiguity(
    field: str, reason: str, candidates: list[dict[str, str]], question: str
) -> dict[str, Any]:
    return {"field": field, "reason": reason, "candidates": candidates, "question": question}


def _resolve_member(
    text: str, members: list[dict[str, Any]], ambiguities: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, int | None]:
    lowered = text.lower()
    matched_ids: list[str] = []
    by_id = {str(item["id"]): item for item in members}
    for item in members:
        email = str(item.get("email") or "").lower()
        display = str(item.get("display_name") or "")
        hit = bool(email and email in lowered)
        if display:
            hit = hit or display in text
        if hit and str(item["id"]) not in matched_ids:
            matched_ids.append(str(item["id"]))
    mention = re.search(r"@([^\s\uff0c,\u3002\uff1b;:\uff1a]+)", text)
    if mention:
        token = mention.group(1).lower()
        mention_ids = [
            str(item["id"])
            for item in members
            if str(item.get("display_name") or "").lower() == token
            or str(item.get("email") or "").lower().split("@")[0] == token
        ]
        if len({*matched_ids, *mention_ids}) > 1 and mention_ids:
            matched_ids = sorted({*matched_ids, *mention_ids})

    if not matched_ids:
        ambiguities.append(
            _ambiguity(
                "assignee",
                "missing_assignee",
                [{"id": str(m["id"]), "name": str(m.get("display_name") or "")} for m in members],
                "Please choose who should receive this task.",
            )
        )
        return None, 0
    if len(matched_ids) > 1:
        candidates = []
        for member_id in matched_ids:
            item = by_id[member_id]
            candidates.append(
                {
                    "id": member_id,
                    "name": str(item.get("display_name") or ""),
                    "email": str(item.get("email") or ""),
                }
            )
        same_name = len({candidate["name"] for candidate in candidates}) == 1
        ambiguities.append(
            _ambiguity(
                "assignee",
                "same_name_members" if same_name else "multiple_members",
                candidates,
                "More than one member matches; please choose the assignee.",
            )
        )
        return None, len(candidates)
    chosen = by_id[matched_ids[0]]
    duplicates = [
        item for item in members if str(item.get("display_name")) == str(chosen.get("display_name"))
    ]
    if len(duplicates) > 1:
        candidates = [
            {
                "id": str(item["id"]),
                "name": str(item.get("display_name") or ""),
                "email": str(item.get("email") or ""),
            }
            for item in duplicates
        ]
        ambiguities.append(
            _ambiguity(
                "assignee",
                "same_name_members",
                candidates,
                "Several members share this name; please pick one.",
            )
        )
        return None, len(candidates)
    return chosen, 1


def _instruction_text(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or _ITEM_LINE.match(line):
            continue
        if any(
            stripped.startswith(prefix)
            for prefix in ("\u7ea6\u675f", "\u8981\u6c42", "\u6e05\u5355", "\u6ce8\u610f")
        ):
            continue
        lines.append(stripped)
    return _PERMISSION_PHRASE.sub("", "\n".join(lines))


def _resolve_task_type(text: str, ambiguities: list[dict[str, Any]]) -> str:
    instruction = _instruction_text(text)
    matched = [
        task_type
        for task_type, keywords in TASK_TYPE_KEYWORDS.items()
        if any(keyword in instruction for keyword in keywords)
    ]
    if len(matched) > 1:
        ambiguities.append(
            _ambiguity(
                "task_type",
                "multiple_task_types",
                [{"id": item, "name": item} for item in matched],
                "Several task types match this request; please pick one.",
            )
        )
        return "general"
    return matched[0] if matched else "general"


def _resolve_article(
    text: str,
    task_type: str,
    documents: list[dict[str, Any]],
    ambiguities: list[dict[str, Any]],
) -> dict[str, Any] | None:
    quoted = _QUOTED.findall(text)
    candidate_ids: list[str] = []
    by_id = {str(doc["id"]): doc for doc in documents}
    for quote in quoted:
        hits = [
            str(doc["id"])
            for doc in documents
            if str(doc.get("title") or "") == quote or quote in str(doc.get("title") or "")
        ]
        candidate_ids.extend(hit for hit in hits if hit not in candidate_ids)
    if not candidate_ids:
        for doc in documents:
            title = str(doc.get("title") or "")
            if len(title) >= 2 and title in text and str(doc["id"]) not in candidate_ids:
                candidate_ids.append(str(doc["id"]))
    if not candidate_ids:
        if task_type == "review":
            ambiguities.append(
                _ambiguity(
                    "article",
                    "missing_article",
                    [
                        {"id": str(doc["id"]), "name": str(doc.get("title") or "")}
                        for doc in documents
                    ],
                    "Review tasks need an explicit article.",
                )
            )
            return None
        return None
    if len(candidate_ids) > 1:
        candidates = [
            {"id": doc_id, "name": str(by_id[doc_id].get("title") or "")}
            for doc_id in candidate_ids
        ]
        ambiguities.append(
            _ambiguity(
                "article",
                "multiple_articles"
                if len({c["name"] for c in candidates}) > 1
                else "same_name_articles",
                candidates,
                "More than one article matches; please pick one.",
            )
        )
        return None
    chosen = by_id[candidate_ids[0]]
    same_title = [doc for doc in documents if str(doc.get("title")) == str(chosen.get("title"))]
    if len(same_title) > 1:
        candidates = [
            {"id": str(doc["id"]), "name": str(doc.get("title") or "")} for doc in same_title
        ]
        ambiguities.append(
            _ambiguity(
                "article",
                "same_name_articles",
                candidates,
                "Several articles share this title; please pick one.",
            )
        )
        return None
    return {"id": str(chosen["id"]), "title": str(chosen.get("title") or "")}


def _resolve_deadline(
    text: str, now: datetime, ambiguities: list[dict[str, Any]]
) -> datetime | None:
    found: list[datetime] = []
    invalid = False

    def _date(year: int, month: int, day: int) -> None:
        nonlocal invalid
        try:
            found.append(datetime(year, month, day, 23, 59, 59))
        except ValueError:
            invalid = True

    for year, month, day in _DATE_FULL.findall(text):
        _date(int(year), int(month), int(day))
    full_spans = [match.span() for match in _DATE_FULL.finditer(text)]
    for match in _DATE_MONTH_DAY.finditer(text):
        if any(start <= match.start() < end for start, end in full_spans):
            continue
        _date(now.year, int(match.group(1)), int(match.group(2)))
    for word, offset in (
        ("\u4eca\u5929", 0),
        ("\u660e\u5929", 1),
        ("\u540e\u5929", 2),
        ("\u5927\u540e\u5929", 3),
    ):
        if word in text:
            target = (now + timedelta(days=offset)).date()
            found.append(datetime(target.year, target.month, target.day, 23, 59, 59))
    if "\u4e00\u5468\u5185" in text:
        target = (now + timedelta(days=7)).date()
        found.append(datetime(target.year, target.month, target.day, 23, 59, 59))
    for amount in _REL_DAYS.findall(text):
        target = (now + timedelta(days=int(amount))).date()
        found.append(datetime(target.year, target.month, target.day, 23, 59, 59))

    unique = sorted(set(found))
    if invalid or len(unique) > 1:
        ambiguities.append(
            _ambiguity(
                "deadline",
                "invalid_deadline" if invalid else "multiple_deadlines",
                [],
                "Please provide one valid deadline.",
            )
        )
        return None
    return unique[0] if unique else None


def _resolve_checklist(text: str) -> list[dict[str, Any]]:
    items: list[str] = []
    for match in _ITEM_LINE.finditer(text):
        value = match.group(1).strip()
        if value and value not in items:
            items.append(value[:300])
    inline = re.search(r"(?:\u6e05\u5355|\u68c0\u67e5\u9879)[:\uff1a][ \t]*([^\n]+)", text)
    if inline:
        for part in re.split(r"[\uff1b;]", inline.group(1)):
            value = part.strip()
            if value and value not in items:
                items.append(value[:300])
    return [
        {"id": f"item-{index + 1}", "text": value, "done": False}
        for index, value in enumerate(items[:20])
    ]


def _resolve_constraints(text: str) -> list[str]:
    constraints: list[str] = []

    def _add(value: str) -> None:
        clean = value.strip()[:300]
        if clean and clean not in constraints:
            constraints.append(clean)

    for match in _CONSTRAINT_LINE.finditer(text):
        _add(match.group(1))
    for sentence in _SENTENCE_SPLIT.split(text):
        value = sentence.strip()
        if any(
            token in value
            for token in (
                "\u5fc5\u987b",
                "\u4e0d\u8981",
                "\u4e0d\u5f97",
                "\u539f\u6587",
                "\u4e0d\u80fd",
            )
        ):
            _add(value)
    return constraints[:10]


def _resolve_result_destination(
    text: str,
    datasets: list[dict[str, Any]],
    preferred_inbox_owner_id: str | None,
    ambiguities: list[dict[str, Any]],
) -> tuple[str | None, str | None]:
    match = _RESULT_DEST.search(text)
    if not match:
        return None, None
    token = match.group(1).strip()
    matched = [
        dataset
        for dataset in datasets
        if str(dataset.get("display_name") or "") == token
        or str(dataset.get("display_name") or "") in token
    ]
    unique_ids = {str(item["id"]) for item in matched}
    if len(unique_ids) > 1:
        ambiguities.append(
            _ambiguity(
                "result_destination",
                "multiple_result_destinations",
                [
                    {"id": str(item["id"]), "name": str(item.get("display_name") or "")}
                    for item in matched
                ],
                "More than one result destination matches; please pick one.",
            )
        )
        return None, None
    if len(unique_ids) == 1:
        chosen = matched[0]
        return token[:200], str(chosen["id"])
    if "\u63d0\u4ea4\u7bb1" in token or "\u6536\u4ef6\u7bb1" in token:
        inboxes = [item for item in datasets if item.get("is_inbox")]
        if preferred_inbox_owner_id:
            preferred = [
                item
                for item in inboxes
                if str(item.get("owner_user_id")) == preferred_inbox_owner_id
            ]
            if len(preferred) == 1:
                return token[:200], str(preferred[0]["id"])
        if len(inboxes) == 1:
            return token[:200], str(inboxes[0]["id"])
    return token[:200], None


def _resolve_flag(
    text: str,
    field: str,
    allow_terms: tuple[str, ...],
    deny_terms: tuple[str, ...],
    ambiguities: list[dict[str, Any]],
) -> bool:
    allow = any(term in text for term in allow_terms)
    deny = any(term in text for term in deny_terms)
    if allow and deny:
        ambiguities.append(
            _ambiguity(
                field, "conflicting_permission", [], "Please clarify this permission explicitly."
            )
        )
        return False
    return allow and not deny


def _title_for(text: str, task_type: str) -> str:
    for line in text.splitlines():
        clean = line.strip(" \t-\u2022")
        if clean:
            return clean[:120]
    return task_type


def parse_delegation(
    text: str,
    *,
    members: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
    now: datetime,
    preferred_inbox_owner_id: str | None = None,
) -> dict[str, Any]:
    """Extract a delegated task draft; never creates a task or silently resolves ambiguity."""

    clean = (text or "").strip()
    if not clean:
        raise ValidationError("task request text is required")
    ambiguities: list[dict[str, Any]] = []
    assignee, assignee_confidence = _resolve_member(clean, members, ambiguities)
    task_type = _resolve_task_type(clean, ambiguities)
    article = _resolve_article(clean, task_type, documents, ambiguities)
    deadline = _resolve_deadline(clean, now, ambiguities)
    destination, destination_id = _resolve_result_destination(
        clean, datasets, preferred_inbox_owner_id, ambiguities
    )
    network = _resolve_flag(
        clean,
        "network_permission",
        (
            "\u5141\u8bb8\u8054\u7f51",
            "\u53ef\u4ee5\u8054\u7f51",
            "\u9700\u8981\u8054\u7f51",
            "\u53ef\u8054\u7f51",
        ),
        ("\u7981\u6b62\u8054\u7f51", "\u4e0d\u53ef\u8054\u7f51", "\u4e0d\u5f97\u8054\u7f51"),
        ambiguities,
    )
    edit_original = _resolve_flag(
        clean,
        "original_edit_permission",
        (
            "\u5141\u8bb8\u4fee\u6539\u539f\u6587",
            "\u53ef\u4ee5\u4fee\u6539\u539f\u6587",
            "\u53ef\u6539\u539f\u6587",
            "\u5141\u8bb8\u7f16\u8f91\u539f\u6587",
        ),
        (
            "\u4e0d\u5f97\u4fee\u6539\u539f\u6587",
            "\u7981\u6b62\u4fee\u6539\u539f\u6587",
            "\u4e0d\u53ef\u4fee\u6539\u539f\u6587",
            "\u539f\u6587\u4e0d\u53d8",
        ),
        ambiguities,
    )
    parsed = {
        "assignee_user_id": str(assignee["id"]) if assignee else None,
        "assignee_display_name": str(assignee.get("display_name") or "") if assignee else None,
        "assignee_confidence": assignee_confidence,
        "task_type": task_type,
        "article_document_id": article["id"] if article else None,
        "article_title": article["title"] if article else None,
        "constraints": _resolve_constraints(clean),
        "checklist": _resolve_checklist(clean),
        "deadline_at": deadline.isoformat() if deadline else None,
        "result_destination": destination,
        "result_dataset_id": destination_id,
        "network_permission": network,
        "original_edit_permission": edit_original,
        "title": _title_for(clean, task_type),
    }
    return {
        "parsed": parsed,
        "ambiguities": ambiguities,
        "needs_clarification": bool(ambiguities),
        "task_created": False,
    }


__all__ = ["TASK_TYPES", "TASK_TYPE_KEYWORDS", "parse_delegation"]
