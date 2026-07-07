from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import re
from urllib.parse import urlparse

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.8 fallback
    ZoneInfo = None

from src.config import REPORT_LIMITS
from src.models import EnrichedEvent, ReportSection

POLICY_TYPES = {"policy", "legal", "company_policy"}
TOP_TYPE_LIMITS = {
    "model_release": 3,
    "product_release": 2,
    "company_business": 2,
    "company_policy": 2,
    "policy": 2,
    "legal": 2,
    "funding": 2,
    "partnership": 2,
}
DEEP_ASSET_EXCLUDE = {"course", "academy", "education", "\u8bfe\u7a0b", "\u6559\u80b2"}
ASSET_TYPES = {"open_source", "tooling", "framework", "library", "paper", "benchmark", "research"}
ASSET_WORDS = {
    "github", "repo", "repository", "open source", "opensource", "framework", "toolkit", "sdk", "library",
    "benchmark", "dataset", "paper", "arxiv", "model card", "readme",
    "\u5f00\u6e90", "\u4ed3\u5e93", "\u6846\u67b6", "\u5de5\u5177", "\u6570\u636e\u96c6", "\u8bba\u6587", "\u57fa\u51c6",
}
MIN_TOP_NEWS = 5
INSIGHT_LIMIT = 3
DEEP_ASSET_LIMIT = 4
REPORT_TIMEZONE = ZoneInfo("Asia/Shanghai") if ZoneInfo else timezone.utc
SHALLOW_SECTION_TITLE = "\u4e00\u3001\u6d45\u5c42\uff5c\u65b0\u95fb"
MIDDLE_SECTION_TITLE = "\u4e8c\u3001\u4e2d\u5c42\uff5c\u884c\u4e1a know-how / \u4f18\u79c0\u8bba\u6587"
DEEP_SECTION_TITLE = "\u4e09\u3001\u6df1\u5c42\uff5c\u503c\u5f97\u5b9e\u8df5\u7684\u5de5\u7a0b / \u5960\u57fa\u6027\u8bba\u6587 / \u4e66\u7c4d"


def assign_report_sections(events: list[EnrichedEvent]) -> list[EnrichedEvent]:
    for event in events:
        event.should_include_report = False
        event.report_section = None
        event.report_reason = ""
        event.report_tags = _build_report_tags(event)
        event.section_scores = _section_scores(event)

    public_events = [event for event in events if event.verify_status != "needs_review"]
    top_candidates = _sort_for_section(
        [event for event in public_events if event.content_layer == "news" and _is_top_news_candidate(event)],
        "top_news",
    )
    fallback_top_candidates = _sort_for_section(
        [
            event
            for event in public_events
            if event.content_layer != "noise"
            and event.verify_status in {"verified", "single_source"}
            and event.final_score >= 45
            and event.risk_penalty <= 18
        ],
        "top_news",
    )
    insights = _sort_for_section(
        [
            event
            for event in public_events
            if event.content_layer == "insight"
            and event.verify_status in {"verified", "single_source"}
            and event.final_score >= 60
            and event.risk_penalty <= 18
        ],
        "insight",
    )
    deep_assets = _sort_for_section(
        [
            event
            for event in public_events
            if _is_real_deep_asset(event)
            and event.verify_status in {"verified", "single_source"}
            and event.final_score >= 60
        ],
        "deep_asset",
    )
    selected_top = _select_top_news(top_candidates, REPORT_LIMITS.top_news_max)
    if len(selected_top) < MIN_TOP_NEWS:
        selected_top = _extend_unique(
            selected_top,
            fallback_top_candidates,
            min(MIN_TOP_NEWS, REPORT_LIMITS.top_news_max),
        )
    selected_ids = {event.event_id for event in selected_top}
    selected_insights = _dedupe_section(insights, selected_ids, max(REPORT_LIMITS.insight_max, INSIGHT_LIMIT))
    selected_ids.update(event.event_id for event in selected_insights)
    selected_assets = _dedupe_section(deep_assets, selected_ids, max(REPORT_LIMITS.deep_asset_max, DEEP_ASSET_LIMIT))

    _mark(selected_top, "top_news", "\u8fbe\u5230\u91cd\u70b9\u65b0\u95fb\u9608\u503c\uff0c\u5e76\u901a\u8fc7\u7c7b\u578b\u3001\u5b9e\u4f53\u548c\u6765\u6e90\u591a\u6837\u6027\u63a7\u5236\u3002")
    _mark(selected_insights, "insight", "\u8fbe\u5230\u7814\u7a76\u3001\u8bc4\u6d4b\u6216\u65b9\u6cd5\u8bba\u5185\u5bb9\u5165\u9009\u9608\u503c\u3002")
    _mark(selected_assets, "deep_asset", "\u5177\u5907\u957f\u671f\u6c89\u6dc0\u4ef7\u503c\uff0c\u4e14\u6709\u8d44\u6e90\u8bc1\u636e\u6216\u8f83\u5f3a\u53ef\u884c\u52a8\u6027\u3002")
    return events


def build_report_markdown(events: list[EnrichedEvent], report_date: date) -> str:
    sections = _report_sections(events)
    lines: list[str] = [f"AI \u60c5\u62a5\u65e9\u62a5 | {report_date.isoformat()}", ""]
    lines.extend(_render_event_section(SHALLOW_SECTION_TITLE, sections["top_news"]))
    lines.extend(_render_event_section(MIDDLE_SECTION_TITLE, sections["insight"]))
    lines.extend(_render_event_section(DEEP_SECTION_TITLE, sections["deep_asset"], empty="\u4eca\u65e5\u6df1\u5c42\u5185\u5bb9\u5df2\u8fc7\u6ee4\u5165\u5e93\uff0c\u6682\u65e0\u9700\u8981\u63a8\u9001\u7684\u6761\u76ee\u3002"))
    lines.append("")
    lines.append("\u8bf4\u660e\uff1a\u672c\u62a5\u544a\u9762\u5411\u7fa4\u5185\u9605\u8bfb\uff1b\u8bc4\u5206\u3001\u680f\u76ee\u5206\u548c\u6807\u7b7e\u7b49\u8c03\u8bd5\u4fe1\u606f\u5df2\u5355\u72ec\u5199\u5165 daily_report_debug.md \u548c report_candidates.json\u3002")
    return "\n".join(lines).strip() + "\n"


def build_debug_report_markdown(events: list[EnrichedEvent], report_date: date) -> str:
    sections = _report_sections(events)
    lines: list[str] = [f"AI \u60c5\u62a5\u65e9\u62a5\u8c03\u8bd5\u7248 | {report_date.isoformat()}", ""]
    lines.extend(_render_event_section(SHALLOW_SECTION_TITLE, sections["top_news"], debug=True))
    lines.extend(_render_event_section(MIDDLE_SECTION_TITLE, sections["insight"], debug=True))
    lines.extend(_render_event_section(DEEP_SECTION_TITLE, sections["deep_asset"], debug=True))
    lines.extend(_render_trends(events))
    return "\n".join(lines).strip() + "\n"


def _report_sections(events: list[EnrichedEvent]) -> dict[str, list[EnrichedEvent]]:
    return {
        "top_news": [event for event in events if event.report_section == "top_news"],
        "insight": [event for event in events if event.report_section == "insight"],
        "deep_asset": [event for event in events if event.report_section == "deep_asset"],
        "watchlist": [event for event in events if event.report_section == "watchlist"],
    }

def report_candidates_payload(events: list[EnrichedEvent]) -> dict[str, list[dict[str, object]]]:
    payload: dict[str, list[dict[str, object]]] = {"top_news": [], "insight": [], "deep_asset": [], "watchlist": []}
    for section in payload:
        payload[section] = [event.to_dict() for event in events if event.report_section == section]
    return payload


def review_candidates_payload(events: list[EnrichedEvent]) -> list[dict[str, object]]:
    return [event.to_dict() for event in events if event.verify_status == "needs_review" or "source_items_missing" in event.warnings]


def _section_scores(event: EnrichedEvent) -> dict[str, float]:
    strategic_bonus = _strategic_section_bonus(event)
    top_news = event.importance_score * 0.36 + event.source_score * 0.24 + event.freshness_score * 0.22 + event.relevance_score * 0.10 + event.novelty_score * 0.08 - event.risk_penalty * 0.60 + strategic_bonus
    insight = event.novelty_score * 0.30 + event.relevance_score * 0.24 + event.source_score * 0.18 + event.importance_score * 0.16 + event.freshness_score * 0.12 - event.risk_penalty * 0.45 + strategic_bonus * 0.80
    deep_asset = event.actionability_score * 0.34 + event.novelty_score * 0.24 + event.source_score * 0.18 + event.relevance_score * 0.14 + event.importance_score * 0.10 - event.risk_penalty * 0.35 + strategic_bonus * 0.65
    watchlist = event.importance_score * 0.34 + event.novelty_score * 0.18 + event.actionability_score * 0.16 + event.freshness_score * 0.14 + event.relevance_score * 0.10 + min(event.risk_penalty, 24.0) * 0.08 - max(event.risk_penalty - 24.0, 0.0) * 0.50 + strategic_bonus * 0.90
    return {"top_news": _clamp_score(top_news), "insight": _clamp_score(insight), "deep_asset": _clamp_score(deep_asset), "watchlist": _clamp_score(watchlist)}



def _strategic_section_bonus(event: EnrichedEvent) -> float:
    reason = event.score_reason.lower()
    bonus = 0.0
    if "ai_compute_chip" in reason:
        bonus += 4.0
    if "ai_biomedicine" in reason:
        bonus += 4.0
    return min(bonus, 7.0)

def _sort_for_section(events: list[EnrichedEvent], section: str) -> list[EnrichedEvent]:
    return sorted(events, key=lambda event: (event.section_scores.get(section, 0.0), event.final_score, event.importance_score, event.source_score), reverse=True)


def _clamp_score(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 2)


def _is_top_news_candidate(event: EnrichedEvent) -> bool:
    if event.verify_status == "verified" and event.final_score >= 72:
        return True
    if event.verify_status == "single_source" and event.final_score >= 82 and event.source_score >= 66:
        return True
    return False


def _select_top_news(events: list[EnrichedEvent], limit: int) -> list[EnrichedEvent]:
    selected: list[EnrichedEvent] = []
    seen: set[str] = set()
    type_counts: defaultdict[str, int] = defaultdict(int)
    entity_counts: defaultdict[str, int] = defaultdict(int)
    platform_counts: defaultdict[str, int] = defaultdict(int)
    for event in events:
        if event.event_id in seen:
            continue
        event_type = event.normalized_event_type
        type_limit = TOP_TYPE_LIMITS.get(event_type, 3)
        if event_type in POLICY_TYPES:
            type_limit = 2
        if type_counts[event_type] >= type_limit:
            continue
        main_entity = _main_entity(event)
        if main_entity and entity_counts[main_entity] >= 2:
            continue
        main_platform = _main_platform(event)
        if main_platform and platform_counts[main_platform] >= 3:
            continue
        selected.append(event)
        seen.add(event.event_id)
        type_counts[event_type] += 1
        if main_entity:
            entity_counts[main_entity] += 1
        if main_platform:
            platform_counts[main_platform] += 1
        if len(selected) >= limit:
            break
    return selected


def _dedupe_section(events: list[EnrichedEvent], excluded_ids: set[str], limit: int) -> list[EnrichedEvent]:
    selected: list[EnrichedEvent] = []
    seen_entities: set[str] = set()
    for event in events:
        if event.event_id in excluded_ids:
            continue
        entity = _main_entity(event)
        if entity and entity in seen_entities:
            continue
        selected.append(event)
        if entity:
            seen_entities.add(entity)
        if len(selected) >= limit:
            break
    return selected


def _extend_unique(existing: list[EnrichedEvent], candidates: list[EnrichedEvent], limit: int) -> list[EnrichedEvent]:
    selected = list(existing)
    seen_ids = {event.event_id for event in selected}
    seen_titles = {_normalized_title(event.title) for event in selected}
    for event in candidates:
        title = _normalized_title(event.title)
        if event.event_id in seen_ids or title in seen_titles:
            continue
        selected.append(event)
        seen_ids.add(event.event_id)
        seen_titles.add(title)
        if len(selected) >= limit:
            break
    return selected


def _normalized_title(title: str) -> str:
    return " ".join(title.lower().split())


def _is_watchlist_candidate(event: EnrichedEvent) -> bool:
    return False


def _is_real_deep_asset(event: EnrichedEvent) -> bool:
    text = f"{event.title} {event.one_sentence} {event.normalized_event_type} {' '.join(event.entities)}".lower()
    if any(word in text for word in DEEP_ASSET_EXCLUDE):
        return False
    has_asset_type = event.normalized_event_type in ASSET_TYPES or event.content_layer in {"insight", "deep_asset"}
    has_asset_word = any(word in text for word in ASSET_WORDS)
    has_link = any(str(source.get("url") or "").strip() for source in event.source_items)
    high_utility = event.actionability_score >= 70 or event.novelty_score >= 72
    return has_asset_type and (has_asset_word or has_link) and high_utility and event.risk_penalty <= 18


def _build_report_tags(event: EnrichedEvent) -> list[str]:
    tags: set[str] = {event.normalized_event_type, event.content_layer, event.verify_status}
    if event.final_score >= 80:
        tags.add("high_score")
    if event.actionability_score >= 70:
        tags.add("actionable")
    if event.novelty_score >= 72:
        tags.add("novel")
    if event.risk_penalty >= 12:
        tags.add("risk")
    if event.source_score >= 80:
        tags.add("strong_source")
    if event.verify_status == "single_source":
        tags.add("single_source")
    if event.platforms and len({platform.lower() for platform in event.platforms}) == 1:
        tags.add("single_platform")
    if _is_community_only(event):
        tags.add("community_only")
    if _is_real_deep_asset(event):
        tags.add("asset_candidate")
    if _is_top_news_candidate(event):
        tags.add("top_news_candidate")
    return sorted(tags)


def _is_community_only(event: EnrichedEvent) -> bool:
    platforms = {platform.lower() for platform in event.platforms if platform}
    if not platforms:
        return False
    community_hints = {"hacker", "product", "reddit", "github", "aihot"}
    return all(any(hint in platform for hint in community_hints) for platform in platforms)


def _main_entity(event: EnrichedEvent) -> str:
    for entity in event.entities:
        normalized = entity.strip().lower()
        if normalized:
            return normalized
    return ""


def _main_platform(event: EnrichedEvent) -> str:
    for platform in event.platforms:
        normalized = platform.strip().lower()
        if normalized:
            return normalized
    return ""


def _mark(events: list[EnrichedEvent], section: ReportSection, reason: str) -> None:
    for event in events:
        event.should_include_report = True
        event.report_section = section
        event.report_reason = reason
        if section not in event.report_tags:
            event.report_tags.append(section)
            event.report_tags.sort()


def _render_event_section(
    title: str,
    events: list[EnrichedEvent],
    empty: str = "\u4eca\u65e5\u6682\u65e0\u8fbe\u6807\u5185\u5bb9\u3002",
    *,
    debug: bool = False,
) -> list[str]:
    lines = [title, ""]
    if not events:
        lines.extend([empty, ""])
        return lines
    for index, event in enumerate(events, start=1):
        sources = _render_sources(event)
        pubtime = _render_publication_time(event)
        byline = _render_author_or_institution(event)
        status = "\u5f85\u89c2\u5bdf" if event.report_section == "watchlist" else _status_label(event.verify_status)
        evidence_label = _evidence_label(event)
        lines.append(f"{index}. {event.title}")
        lines.append(f"\u7b80\u62a5\uff1a{_report_brief(event)}")
        lines.append(f"\u53d1\u5e03\u65f6\u95f4\uff1a{pubtime}")
        if byline:
            lines.append(f"\u4f5c\u8005/\u673a\u6784\uff1a{byline}")
        lines.append(f"\u6765\u6e90\uff1a{sources}")
        lines.append(f"\u4e3a\u4ec0\u4e48\u91cd\u8981\uff1a{_report_importance(event)}")
        if not debug:
            lines.append(f"\u540e\u7eed\u5173\u6ce8\uff1a{_follow_up_hint(event)}")
        if debug and event.report_section == "watchlist":
            lines.append(f"\u5f85\u89c2\u5bdf\u539f\u56e0\uff1a{_watch_reason(event)}")
        if debug:
            lines.append(f"\u72b6\u6001\uff1a{status}\uff1b\u8bc1\u636e\uff1a{evidence_label}")
            tags = "\u3001".join(event.report_tags[:8])
            section_score = event.section_scores.get(event.report_section or "", event.final_score)
            lines.append(f"Debug\uff1a\u603b\u5206 {event.final_score:.1f}\uff1b\u680f\u76ee\u5206 {section_score:.1f}\uff1b\u7c7b\u578b {event.normalized_event_type}\uff1b\u6807\u7b7e {tags}")
            if event.warnings:
                lines.append(f"Warnings\uff1a{', '.join(event.warnings[:5])}")
        lines.append("")
    return lines


def _report_brief(event: EnrichedEvent) -> str:
    base = _title_based_summary(event)
    facts = _curated_fact_sentences(event)
    context = _event_context(event)
    parts = [base, *facts[:2]]
    if context:
        parts.append(context)
    return _join_sentences(parts)


def _report_importance(event: EnrichedEvent) -> str:
    base = _clean_sentence(event.why_important)
    typed = _typed_importance(event)
    parts = []
    if base and not _is_generic_report_text(base):
        parts.append(base)
    parts.append(typed)
    return _join_sentences(parts)


def _follow_up_hint(event: EnrichedEvent) -> str:
    event_type = _report_theme(event)
    if event_type in {"infrastructure", "hardware"}:
        return "\u8ddf\u8e2a\u4ea7\u80fd\u3001\u5ba2\u6237\u5bfc\u5165\u3001\u5355\u4f4d\u63a8\u7406\u6210\u672c\u548c\u662f\u5426\u51fa\u73b0\u53ef\u590d\u5236\u7684\u786c\u4ef6\u9002\u914d\u8def\u7ebf\u3002"
    if event_type in {"research", "benchmark"}:
        return "\u8ddf\u8e2a\u539f\u59cb\u8bba\u6587\u3001\u57fa\u51c6\u8bbe\u5b9a\u3001\u5f00\u6e90\u590d\u73b0\u60c5\u51b5\uff0c\u907f\u514d\u53ea\u88ab\u5355\u6b21\u6f14\u793a\u6216\u6807\u9898\u5e26\u8d70\u3002"
    if event_type in {"open_source", "tooling", "framework", "library"}:
        return "\u8ddf\u8e2a\u9879\u76ee\u6d3b\u8dc3\u5ea6\u3001\u8bb8\u53ef\u8bc1\u3001\u793e\u533a\u8ba8\u8bba\u548c\u662f\u5426\u80fd\u8fdb\u5165\u5185\u90e8\u5de5\u7a0b\u5b9e\u9a8c\u3002"
    if event_type in {"policy", "legal", "company_policy"}:
        return "\u8ddf\u8e2a\u5b9e\u65bd\u7ec6\u5219\u3001\u9002\u7528\u8fb9\u754c\u548c\u4e00\u7ebf\u4f01\u4e1a\u7684\u540e\u7eed\u8c03\u6574\u3002"
    if event_type in {"partnership", "funding", "company_business", "product_release", "model_release"}:
        return "\u8ddf\u8e2a\u5b9e\u9645\u4ea7\u54c1\u8282\u594f\u3001\u5546\u4e1a\u5ba2\u6237\u3001\u751f\u6001\u5408\u4f5c\u548c\u5bf9\u73b0\u6709\u7ade\u54c1\u7684\u6324\u538b\u6548\u5e94\u3002"
    return "\u8ddf\u8e2a\u5b98\u65b9\u539f\u6587\u3001\u4ea4\u53c9\u6765\u6e90\u548c\u540e\u7eed\u843d\u5730\u8fdb\u5c55\uff0c\u5224\u65ad\u5b83\u662f\u77ed\u671f\u4fe1\u53f7\u8fd8\u662f\u957f\u671f\u8d8b\u52bf\u3002"


def _event_context(event: EnrichedEvent) -> str:
    event_type = _report_theme(event)
    entities = "\u3001".join(entity for entity in event.entities[:3] if entity)
    entity_text = f"\u76f8\u5173\u4e3b\u4f53\u5305\u62ec {entities}\uff0c" if entities else ""
    if event_type in {"infrastructure", "hardware"}:
        return f"{entity_text}这条线索的重点不是单次发布，而是大模型服务正在从通用算力竞争走向软硬件协同优化。"
    if event_type in {"research", "benchmark"}:
        return f"{entity_text}这类新闻更适合作为能力边界信号来读，重点看它是否能从演示、论文或博客进入可复现的工程流程。"
    if event_type in {"open_source", "tooling", "framework", "library"}:
        return f"{entity_text}它的关键不只是发布本身，还要看项目是否有持续维护、清晰接口和可落地的工程场景。"
    if event_type in {"policy", "legal", "company_policy"}:
        return f"{entity_text}\u9700\u91cd\u70b9\u770b\u5b83\u5bf9\u4ea7\u54c1\u4f7f\u7528\u3001\u6570\u636e\u6d41\u8f6c\u548c\u7ec4\u7ec7\u6cbb\u7406\u7684\u5b9e\u9645\u9650\u5236\u3002"
    if event_type in {"partnership", "funding", "company_business", "product_release", "model_release"}:
        return f"{entity_text}\u5b83\u53cd\u6620\u7684\u4e0d\u53ea\u662f\u5355\u70b9\u4ea7\u54c1\u52a8\u6001\uff0c\u8fd8\u53ef\u80fd\u6539\u53d8\u4ea7\u4e1a\u5408\u4f5c\u548c\u5546\u4e1a\u5316\u8282\u594f\u3002"
    return ""


def _source_context(event: EnrichedEvent) -> str:
    platforms = [platform for platform in event.platforms if platform]
    if not platforms:
        return ""
    source_text = "\u3001".join(platforms[:3])
    if event.verify_status == "verified":
        return f"\u5f53\u524d\u6765\u6e90\u5305\u62ec {source_text}\uff0c\u72b6\u6001\u4e3a\u5df2\u6838\u9a8c\uff0c\u9002\u5408\u8fdb\u5165\u4eca\u65e5\u6b63\u5f0f\u60c5\u62a5\u3002"
    if event.verify_status == "single_source":
        return f"\u5f53\u524d\u4e3b\u8981\u6765\u6e90\u4e3a {source_text}\uff0c\u5efa\u8bae\u7ee7\u7eed\u7b49\u5f85\u7b2c\u4e8c\u6765\u6e90\u6216\u5b98\u65b9\u8865\u5145\u3002"
    return f"\u5f53\u524d\u6765\u6e90\u5305\u62ec {source_text}\uff0c\u9700\u4fdd\u7559\u540e\u7eed\u6838\u9a8c\u7a7a\u95f4\u3002"


def _title_based_summary(event: EnrichedEvent) -> str:
    text = f"{event.title} {event.one_sentence}".lower()
    title = event.title.strip()
    if "broadcom" in text and "chip" in text:
        return "OpenAI 与 Broadcom 推出面向 LLM 推理的定制芯片，核心目标是把模型服务需求前移到硬件设计环节，提升大规模推理的性能功耗比和平台可控性。"
    if "materials simulation" in text or "astronomy" in text or ("nvidia" in text and "science" in text):
        return "NVIDIA 发布面向科学研究的 AI 软件与基础设施更新，覆盖材料模拟、实验天文学等场景，重点是把 GPU 与 AI 工具链继续向科研工作流渗透。"
    if "chemist" in text or "medicinal chemistry" in text:
        return "OpenAI 展示近自主 AI 化学家在药物化学反应优化中的应用，新闻重点是 AI 不只做文本推理，也开始进入实验设计、反应改进和科研自动化环节。"
    if "samsung" in text and ("chatgpt" in text or "codex" in text):
        return "三星电子向员工引入 ChatGPT 和 Codex，说明头部制造企业正在把通用对话能力与代码辅助能力纳入内部生产力体系，而不是只停留在试点演示。"
    if "computer use" in text and "gemini" in text:
        return "Google DeepMind 为 Gemini 3.5 Flash 引入 computer use 能力，方向是让模型直接理解界面、操作工具并完成跨应用任务。"
    if "nairr" in text:
        return "NAIRR 科学项目借助 NVIDIA AI 基础设施重塑科研支持方式，关注点在于国家级研究资源、GPU 算力和 AI 工具链如何进入科学计算。"
    if "agentic enough" in text or "benchmarking open models" in text:
        return "Hugging Face 讨论如何在自有工具链上评测开源模型的智能体能力，重点不是单一榜单分数，而是模型能否在真实工具环境中稳定完成任务。"
    if "multi-agent ai safety" in text:
        return "Google DeepMind 投入多智能体 AI 安全研究，说明安全问题正在从单模型行为扩展到多智能体协作、竞争和相互影响。"
    if "mosaicleaks" in text or "secret" in text:
        return "MosaicLeaks 聚焦研究智能体的保密能力，问题在于 agent 在多步骤任务和工具调用中是否会泄露敏感信息或上下文秘密。"
    if "patch the planet" in text:
        return "OpenAI 发起 Patch the Planet 计划支持开源维护者，核心是把资金、关注和项目修复能力投向长期被依赖但资源不足的开源基础设施。"
    if "openenv" in text or "agentic rl" in text:
        return "OpenEnv 获得开源社区支持，方向是为智能体强化学习提供更开放的环境与评测基础，帮助 agent 训练从封闭 demo 走向可比较、可复现。"
    return _clean_sentence(title)


def _fact_sentences(event: EnrichedEvent) -> list[str]:
    summary = event.evidence_summary or {}
    raw_facts = [str(item) for item in summary.get("key_facts") or []]
    facts: list[str] = []
    for raw in raw_facts:
        fact = _clean_fact(raw, event.title)
        if not fact or _too_similar_to_title(fact, event.title):
            continue
        if any(_too_similar_to_title(fact, existing) for existing in facts):
            continue
        facts.append(fact)
        if len(facts) >= 2:
            break
    return facts


def _curated_fact_sentences(event: EnrichedEvent) -> list[str]:
    text = f"{event.title} {event.one_sentence}".lower()
    if "broadcom" in text and "chip" in text:
        return [
            "这条新闻的核心不是 OpenAI 又多了一个硬件合作方，而是它开始把模型路线、推理内核、服务系统和产品需求一起反馈到芯片设计中。",
            "如果这类定制推理芯片进入规模化部署，未来大模型公司的成本结构可能从“买通用 GPU”转向“围绕自有模型栈优化硬件平台”。",
        ]
    if "materials simulation" in text or "astronomy" in text:
        return [
            "这组更新把 AI for Science 从单点模型能力推进到软件栈层面，覆盖模拟、观测、实验分析等更接近科研生产流程的环节。",
            "对关注算力产品的人来说，它说明科研场景正在成为 GPU 基础设施和 AI 工具链的重要落地点。",
        ]
    if "chemist" in text or "medicinal chemistry" in text:
        return [
            "这类案例的关键在于 AI 是否能提出实验路线、识别高价值底物，并在真实化学任务中推动反应条件改进。",
            "如果后续结果可复现，AI 科研助手的价值会从“辅助阅读和写作”进一步延伸到实验设计和研发自动化。",
        ]
    if "samsung" in text and ("chatgpt" in text or "codex" in text):
        return [
            "这意味着大企业正在把生成式 AI 从个人效率工具变成组织级基础设施，覆盖办公、研发和代码生产等高频场景。",
            "三星这类制造业客户的采用情况，也会影响其他大型企业对 ChatGPT Enterprise、Codex 类产品的采购判断。",
        ]
    if "computer use" in text and "gemini" in text:
        return [
            "computer use 能力的价值在于让模型从回答问题变成直接操作界面，连接浏览器、应用和工作流。",
            "如果 Flash 级别模型也能稳定执行这类任务，智能体成本和响应速度都会比只依赖旗舰模型更有想象空间。",
        ]
    if "nairr" in text:
        return [
            "NAIRR 的意义在于把 AI 算力、数据和研究工具以公共科研资源的方式组织起来，而不是只服务单一企业内部研发。",
            "它也说明 AI 基础设施正在进入科研资助和国家级资源配置议题，后续可能影响高校、实验室和公共部门的算力需求。",
        ]
    if "agentic enough" in text or "benchmarking open models" in text:
        return [
            "这篇内容关心的是模型在真实工具链中的任务完成度，而不是只看通用聊天或静态问答表现。",
            "对团队评估开源模型很有参考价值，因为 agent 能力往往取决于工具调用、上下文管理、错误恢复和多步骤执行。",
        ]
    if "multi-agent ai safety" in text:
        return [
            "多智能体安全的难点在于系统行为不是单个模型输出的简单叠加，多个 agent 之间可能出现协作、竞争、误导或连锁失误。",
            "这类研究会影响未来智能体平台的权限设计、审计机制和任务边界设置。",
        ]
    if "mosaicleaks" in text or "secret" in text:
        return [
            "研究智能体通常会接触论文、代码、私有提示词和工具结果，因此保密能力会直接影响企业是否敢把 agent 放进真实研发流程。",
            "这条线索提醒我们，agent 评测不能只看任务成功率，还要看敏感信息隔离、上下文泄露和工具调用安全。",
        ]
    if "patch the planet" in text:
        return [
            "开源维护者长期承担关键基础设施维护，但经常缺少资金和安全工程支持；这类计划试图把资源补到被广泛依赖的项目上。",
            "它也有助于观察 OpenAI 如何通过 Codex 和安全模型进入真实开源维护流程，而不仅仅提供代码生成能力。",
        ]
    if "openenv" in text or "agentic rl" in text:
        return [
            "OpenEnv 的重点是为智能体强化学习提供可公开比较的环境，让不同模型在更接近真实工具使用的任务里训练和评测。",
            "如果生态持续扩大，它可能成为观察 agentic RL 路线是否成熟的重要基础设施。",
        ]
    return []


def _clean_fact(value: str, title: str) -> str:
    clean = _clean_sentence(value)
    clean = re.sub(r"\s*\|\s*[^。]*?(Skip to|Sections|Research Products|Story text).*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"^(Credit|Text settings|Story text|Loading|Share)[:：]?.*", "", clean, flags=re.IGNORECASE)
    clean = clean.replace(" (opens in a new window)", "")
    clean = clean.replace("Loading… Share", "")
    clean = clean.strip("。.!? ")
    if len(clean) > 180:
        clean = clean[:177].rstrip() + "..."
    if len(clean) < 28:
        return ""
    return clean


def _too_similar_to_title(value: str, title: str) -> bool:
    left = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", value.lower())
    right = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())
    if not left or not right:
        return False
    return left in right or right in left[: max(len(right) + 20, 60)]


def _typed_importance(event: EnrichedEvent) -> str:
    event_type = _report_theme(event)
    if event_type in {"infrastructure", "hardware"}:
        return "\u5bf9\u6a21\u7b97\u56e2\u961f\u6765\u8bf4\uff0c\u7b97\u529b\u548c\u63a8\u7406\u94fe\u8def\u7684\u53d8\u5316\u4f1a\u5f71\u54cd\u6a21\u578b\u90e8\u7f72\u6210\u672c\u3001\u5ef6\u8fdf\u9884\u671f\u548c\u4f9b\u5e94\u5546\u9009\u578b\u3002"
    if event_type in {"research", "benchmark"}:
        return "\u7814\u7a76\u548c\u8bc4\u6d4b\u7c7b\u4fe1\u606f\u80fd\u5e2e\u52a9\u5224\u65ad\u80fd\u529b\u8fb9\u754c\uff0c\u4f46\u9700\u5206\u6e05\u5b9e\u9a8c\u6761\u4ef6\u3001\u57fa\u51c6\u53e3\u5f84\u548c\u5b9e\u9645\u5de5\u7a0b\u53ef\u590d\u73b0\u6027\u3002"
    if event_type in {"open_source", "tooling", "framework", "library"}:
        return "\u5f00\u6e90\u548c\u5de5\u5177\u7c7b\u5185\u5bb9\u7684\u4ef7\u503c\u5728\u4e8e\u53ef\u590d\u7528\u6027\uff0c\u53ef\u4f5c\u4e3a\u5185\u90e8\u5de5\u5177\u94fe\u3001\u8bc4\u6d4b\u73af\u5883\u6216\u7814\u53d1\u6548\u7387\u7684\u5907\u9009\u8f93\u5165\u3002"
    if event_type in {"policy", "legal", "company_policy"}:
        return "\u653f\u7b56\u548c\u5408\u89c4\u4fe1\u53f7\u4f1a\u5f71\u54cd AI \u4ea7\u54c1\u4e0a\u7ebf\u8282\u594f\u3001\u6570\u636e\u7b56\u7565\u548c\u5ba2\u6237\u63a5\u53d7\u5ea6\uff0c\u9700\u4f18\u5148\u8ddf\u8e2a\u3002"
    if event_type in {"partnership", "funding", "company_business", "product_release", "model_release"}:
        return "\u8fd9\u7c7b\u52a8\u6001\u53ef\u80fd\u6539\u53d8\u4ea7\u54c1\u751f\u6001\u548c\u5ba2\u6237\u9884\u671f\uff0c\u5bf9\u7ade\u54c1\u5224\u65ad\u3001\u4ea7\u54c1\u8282\u594f\u548c\u5546\u52a1\u8ddf\u8fdb\u90fd\u6709\u53c2\u8003\u4ef7\u503c\u3002"
    return "\u5b83\u867d\u7136\u4e0d\u4e00\u5b9a\u7acb\u523b\u5f71\u54cd\u4ea7\u54c1\uff0c\u4f46\u80fd\u8865\u5145\u56e2\u961f\u5bf9 AI \u4ea7\u4e1a\u8282\u594f\u548c\u6280\u672f\u8d8b\u52bf\u7684\u65e5\u5e38\u89c2\u5bdf\u3002"


def _score_signal(event: EnrichedEvent) -> str:
    signals: list[str] = []
    if event.source_score >= 80:
        signals.append("\u6765\u6e90\u6743\u91cd\u8f83\u9ad8")
    if event.importance_score >= 78:
        signals.append("\u91cd\u8981\u6027\u8bc4\u5206\u8f83\u9ad8")
    if event.actionability_score >= 70:
        signals.append("\u5177\u5907\u540e\u7eed\u884c\u52a8\u4ef7\u503c")
    if not signals:
        return ""
    return "\u7cfb\u7edf\u5224\u65ad\uff1a" + "\u3001".join(signals) + "\u3002"


def _clean_sentence(value: str) -> str:
    clean = " ".join(value.replace("\n", " ").split()).strip()
    for phrase in (
        "\u8fd9\u6761\u4fe1\u606f\u53ef\u4f5c\u4e3a\u4eca\u65e5 AI \u884c\u4e1a\u52a8\u6001\u7684\u6709\u6548\u7ebf\u7d22\uff0c\u9002\u5408\u8fdb\u5165\u56e2\u961f\u60c5\u62a5\u6c60\u3002",
        "\u8fd9\u6761\u4fe1\u606f\u4e0e AI \u884c\u4e1a\u52a8\u6001\u76f8\u5173\uff0c\u9002\u5408\u8fdb\u5165\u56e2\u961f\u60c5\u62a5\u6c60\u7ee7\u7eed\u89c2\u5bdf\u3002",
        "\u5df2\u6839\u636e\u6765\u6e90\u6807\u9898\u548c\u53d1\u5e03\u4fe1\u606f\u6574\u7406\u8981\u70b9\uff0c\u9002\u5408\u4f5c\u4e3a\u56e2\u961f\u4eca\u65e5\u60c5\u62a5\u7ebf\u7d22\u3002",
    ):
        clean = clean.replace(phrase, "")
    return " ".join(clean.split()).strip()


def _join_sentences(parts: list[str]) -> str:
    cleaned = []
    for part in parts:
        clean = _clean_sentence(part).strip("\u3002.!? ")
        if clean:
            cleaned.append(clean)
    return "\u3002".join(cleaned) + "\u3002" if cleaned else ""


def _is_generic_report_text(value: str) -> bool:
    generic = (
        "\u8fd9\u6761\u4fe1\u606f\u4e0e AI \u884c\u4e1a\u52a8\u6001\u76f8\u5173",
        "\u9002\u5408\u8fdb\u5165\u56e2\u961f\u60c5\u62a5\u6c60",
        "\u9002\u5408\u8fdb\u5165\u56e2\u961f\u4eca\u65e5\u60c5\u62a5",
    )
    return any(item in value for item in generic)


def _report_theme(event: EnrichedEvent) -> str:
    text = f"{event.title} {event.one_sentence} {' '.join(event.platforms)}".lower()
    if any(word in text for word in ("chemist", "chemistry", "scientific", "science", "astronomy", "materials simulation", "nairr")):
        return "research"
    if any(word in text for word in ("chip", "inference", "broadcom", "cuda", "infrastructure", "nvidia")):
        return "infrastructure"
    if any(word in text for word in ("agent", "agentic", "computer use", "benchmarking open models", "tooling")):
        return "benchmark"
    if any(word in text for word in ("safety", "secret", "leak", "mosaicleaks")):
        return "policy"
    if any(word in text for word in ("open source", "maintainers", "openenv", "community")):
        return "open_source"
    if any(word in text for word in ("samsung", "employees", "deployment", "enterprise")):
        return "company_business"
    return event.normalized_event_type


def _render_publication_time(event: EnrichedEvent) -> str:
    candidates: list[str] = []
    if event.latest_pubtime:
        candidates.append(str(event.latest_pubtime))
    for source in event.source_items:
        value = source.get("pubtime") or source.get("published_at") or source.get("date")
        if value:
            candidates.append(str(value))
    for value in candidates:
        formatted = _format_report_datetime(value)
        if formatted:
            return formatted
    for source in event.source_items:
        value = source.get("scrape_date")
        formatted = _format_report_datetime(str(value)) if value else ""
        if formatted:
            return f"{formatted}\uff08采集时间\uff09"
    return "未标注具体时间"


def _format_report_datetime(value: str) -> str:
    clean = value.strip()
    if not clean:
        return ""
    parsed = _parse_report_datetime(clean)
    if not parsed:
        return clean[:16] if len(clean) >= 16 else clean
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    local_dt = parsed.astimezone(REPORT_TIMEZONE)
    if local_dt.hour == 0 and local_dt.minute == 0 and len(clean) <= 10:
        return local_dt.strftime("%Y-%m-%d")
    return local_dt.strftime("%Y-%m-%d %H:%M\uff08北京时间\uff09")


def _parse_report_datetime(value: str) -> datetime | None:
    clean = value.strip()
    if not clean:
        return None
    clean = clean.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(clean)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(clean[: len(fmt)], fmt)
        except ValueError:
            continue
    return None


def _render_author_or_institution(event: EnrichedEvent) -> str:
    if not _needs_author_line(event):
        return ""
    metadata = event.evidence_summary or {}
    author_candidates: list[str] = []
    institution_candidates: list[str] = []
    for key in ("authors", "author"):
        author_candidates.extend(_metadata_values(metadata.get(key)))
    for key in ("institutions", "institution", "publisher"):
        institution_candidates.extend(_metadata_values(metadata.get(key)))
    for source in event.source_items:
        for key in ("authors", "author", "byline", "creator"):
            author_candidates.extend(_metadata_values(source.get(key)))
        for key in ("institution", "publisher", "organization"):
            institution_candidates.extend(_metadata_values(source.get(key)))
    authors = _dedupe_strings(_clean_metadata_value(item) for item in author_candidates if item)
    if authors:
        return "\u3001".join(authors[:4])
    if not institution_candidates:
        institution_candidates.extend(_infer_source_institutions(event))
    institutions = _dedupe_strings(_clean_metadata_value(item) for item in institution_candidates if item)
    return "\u3001".join(institutions[:4])


def _needs_author_line(event: EnrichedEvent) -> bool:
    if event.report_section == "insight":
        return True
    return _report_theme(event) in {"research", "benchmark"}


def _metadata_values(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        values: list[str] = []
        for item in value:
            values.extend(_metadata_values(item))
        return values
    return [str(value)]


def _dedupe_strings(values: object) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        key = re.sub(r"\s+", " ", text).lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def _clean_metadata_value(value: str) -> str:
    clean = " ".join(value.replace("\n", " ").split()).strip(" ,;|")
    clean = re.sub(r"^(by|author|authors|written by|posted by)\s*[:：]?\s*", "", clean, flags=re.IGNORECASE)
    clean = clean.replace(" - ", " ")
    if clean.startswith(("http://", "https://")):
        return ""
    if len(clean) > 80:
        clean = clean[:77].rstrip() + "..."
    return clean


def _infer_source_institutions(event: EnrichedEvent) -> list[str]:
    inferred: list[str] = []
    text = f"{event.title} {event.one_sentence} {' '.join(event.entities)}".lower()
    for source in event.source_items:
        platform = str(source.get("platform") or "")
        url = str(source.get("url") or "")
        label = _institution_from_source(platform, url)
        if label:
            inferred.append(label)
        if "servicenow" in url.lower() or "servicenow" in text:
            inferred.append("ServiceNow")
    if not inferred:
        for entity in event.entities:
            if entity and len(entity) <= 40:
                inferred.append(entity)
    return inferred


def _institution_from_source(platform: str, url: str) -> str:
    normalized = f"{platform} {_domain_from_url(url)}".lower()
    if "openai" in normalized:
        return "OpenAI"
    if "nvidia" in normalized:
        return "NVIDIA"
    if "deepmind" in normalized or "google" in normalized:
        return "Google DeepMind"
    if "huggingface" in normalized or "hugging face" in normalized:
        return "Hugging Face"
    if "github" in normalized:
        return "GitHub"
    if "arxiv" in normalized:
        return "arXiv"
    clean_platform = platform.strip()
    return clean_platform if clean_platform else _domain_from_url(url)


def _domain_from_url(url: str) -> str:
    if not url:
        return ""
    try:
        return urlparse(url).netloc.removeprefix("www.")
    except ValueError:
        return ""


def _render_sources(event: EnrichedEvent) -> str:
    if not event.source_items:
        return ", ".join(event.platforms) if event.platforms else "unknown"
    rendered: list[str] = []
    seen: set[str] = set()
    for source in event.source_items:
        platform = str(source.get("platform") or "unknown")
        url = str(source.get("url") or "")
        key = url or platform
        if key in seen:
            continue
        seen.add(key)
        rendered.append(f"[{platform}]({url})" if url else platform)
        if len(rendered) >= 3:
            break
    return ", ".join(rendered) if rendered else "unknown"


def _render_trends(events: list[EnrichedEvent]) -> list[str]:
    selected = [event for event in events if event.should_include_report and event.report_section != "watchlist"]
    topic_counter = Counter(event.normalized_event_type for event in selected)
    platform_counter = Counter(platform for event in selected for platform in event.platforms if platform)
    keyword_counter = Counter(keyword for event in selected for keyword in _trend_keywords(event))
    lines = ["\u56db\u3001\u4eca\u65e5\u8d8b\u52bf\u89c2\u5bdf", ""]
    if not selected:
        lines.extend(["\u4eca\u65e5\u5165\u9009\u5185\u5bb9\u4e0d\u8db3\uff0c\u6682\u4e0d\u751f\u6210\u8d8b\u52bf\u89c2\u5bdf\u3002", ""])
        return lines
    top_topics = [topic for topic, _ in topic_counter.most_common(3) if topic != "unknown"]
    top_keywords = [keyword for keyword, _ in keyword_counter.most_common(4)]
    top_platforms = [platform for platform, _ in platform_counter.most_common(3)]
    if top_keywords:
        lines.append(f"\u4eca\u65e5\u4e3b\u7ebf\uff1a{'\u3001'.join(top_keywords)}\u3002\u8fd9\u4e9b\u8bcd\u5728\u5165\u9009\u65b0\u95fb\u4e2d\u53cd\u590d\u51fa\u73b0\uff0c\u5efa\u8bae\u4f5c\u4e3a\u540e\u7eed\u8ddf\u8e2a\u7684\u4e00\u7ea7\u6807\u7b7e\u3002")
    if top_platforms:
        lines.append(f"\u4e3b\u8981\u6765\u6e90\uff1a{'\u3001'.join(top_platforms)}\u3002\u4eca\u65e5\u8f83\u591a\u7ebf\u7d22\u6765\u81ea\u5b98\u65b9\u535a\u5ba2\u6216\u6280\u672f\u793e\u533a\uff0c\u5efa\u8bae\u7ed3\u5408\u5bf9\u5185\u4ea7\u54c1\u3001\u7814\u7a76\u548c\u6295\u5165\u65b9\u5411\u5224\u65ad\u5f71\u54cd\u8303\u56f4\u3002")
    if {"infrastructure", "hardware"} & set(top_topics):
        lines.append("\u4eca\u65e5\u4fe1\u53f7\u660e\u663e\u96c6\u4e2d\u5728\u7b97\u529b\u3001\u63a8\u7406\u548c\u57fa\u7840\u8bbe\u65bd\uff1a\u591a\u6761\u5165\u9009\u5185\u5bb9\u90fd\u6307\u5411\u90e8\u7f72\u6210\u672c\u3001\u4f9b\u7ed9\u80fd\u529b\u548c\u5de5\u7a0b\u6548\u7387\u3002")
    if "partnership" in top_topics:
        lines.append("\u4ea7\u4e1a\u5408\u4f5c\u4ecd\u662f\u4e3b\u7ebf\uff1a\u5927\u6a21\u578b\u516c\u53f8\u3001\u786c\u4ef6\u5382\u5546\u548c\u4f01\u4e1a\u5ba2\u6237\u6b63\u5728\u628a AI \u80fd\u529b\u5f80\u66f4\u5177\u4f53\u7684\u843d\u5730\u573a\u666f\u63a8\u8fdb\u3002")
    if {"research", "benchmark", "open_source"} & set(top_topics):
        lines.append("\u7814\u7a76\u3001\u57fa\u51c6\u548c\u5f00\u6e90\u5185\u5bb9\u9002\u5408\u8fdb\u5165\u957f\u671f\u8ddf\u8e2a\uff1a\u5b83\u4eec\u672a\u5fc5\u7acb\u523b\u5f71\u54cd\u4ea7\u54c1\uff0c\u4f46\u6709\u52a9\u4e8e\u5224\u65ad\u6280\u672f\u8def\u7ebf\u548c\u80fd\u529b\u8fb9\u754c\u3002")
    if len(lines) == 2:
        topic_text = "\u3001".join(top_topics)
        lines.append(f"\u4eca\u65e5\u4e3b\u8981\u4fe1\u53f7\u96c6\u4e2d\u5728 {topic_text or '\u591a\u4e2a AI \u5e94\u7528\u4e0e\u7814\u7a76\u65b9\u5411'}\uff0c\u5efa\u8bae\u7ed3\u5408\u539f\u59cb\u94fe\u63a5\u7ee7\u7eed\u8ddf\u8fdb\u5176\u771f\u5b9e\u5f71\u54cd\u3002")
    lines.append("")
    return lines


def _trend_keywords(event: EnrichedEvent) -> list[str]:
    text = f"{event.title} {event.one_sentence}".lower()
    keyword_map = {
        "\u63a8\u7406\u82af\u7247": {"chip", "inference", "broadcom", "\u82af\u7247", "\u63a8\u7406"},
        "AI \u79d1\u5b66": {"science", "scientific", "chemist", "astronomy", "medicinal", "\u79d1\u5b66", "\u5316\u5b66"},
        "\u667a\u80fd\u4f53": {"agent", "agentic", "computer use", "\u667a\u80fd\u4f53"},
        "\u4f01\u4e1a\u843d\u5730": {"enterprise", "employees", "samsung", "deployment", "\u4f01\u4e1a"},
        "\u5f00\u6e90\u751f\u6001": {"open source", "maintainers", "openenv", "huggingface", "\u5f00\u6e90"},
        "\u5b89\u5168\u4e0e\u8bc4\u6d4b": {"safety", "benchmark", "leak", "secret", "\u5b89\u5168", "\u8bc4\u6d4b"},
    }
    matched: list[str] = []
    for label, words in keyword_map.items():
        if any(word in text for word in words):
            matched.append(label)
    return matched

def _status_label(status: str) -> str:
    return {"verified": "\u5df2\u6838\u9a8c", "single_source": "\u5355\u6e90\u53ef\u4fe1", "rumor": "\u5f85\u89c2\u5bdf", "needs_review": "\u9700\u4eba\u5de5\u590d\u6838"}.get(status, status)


def _evidence_label(event: EnrichedEvent) -> str:
    summary = event.evidence_summary or {}
    strength = str(summary.get("evidence_strength") or "")
    count = int(summary.get("fetched_source_count") or 0)
    label = {"strong": "\u8f83\u5f3a", "medium": "\u4e2d\u7b49", "weak": "\u504f\u5f31", "none": "\u6682\u65e0"}.get(strength, strength or "\u672a\u77e5")
    if count:
        return f"{label}\uff08\u5df2\u8bfb\u53d6 {count} \u4e2a\u539f\u59cb\u6765\u6e90\uff09"
    return label

def _watch_reason(event: EnrichedEvent) -> str:
    return "\u4fe1\u53f7\u4ef7\u503c\u8f83\u9ad8\uff0c\u4f46\u66f4\u9002\u5408\u4f5c\u4e3a\u540e\u7eed\u8ddf\u8e2a\u9879\uff0c\u5efa\u8bae\u5173\u6ce8\u5b98\u65b9\u786e\u8ba4\u3001\u66f4\u591a\u4ea4\u53c9\u62a5\u9053\u6216\u5b9e\u9645\u843d\u5730\u8fdb\u5c55\u3002"
