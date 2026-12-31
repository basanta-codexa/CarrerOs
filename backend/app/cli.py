"""CareerOS command-line interface for scheduled automation.

The main command is ``smart-search``: it runs the same automated flow as
``POST /api/v1/jobs/smart-search`` (Groq-planned titles, catalog seeding,
multi-segment discovery) without needing the HTTP server.

Exit codes:
    0  search completed
    1  unexpected failure
    2  invalid input (missing profile, unknown segment, bad limit)
    3  query planning failed (e.g. Groq unreachable and no titles given)
"""

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database.session import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from app.integrations.job_sources.catalog import ALL_SEGMENTS
from app.logging_config import JsonFormatter
from app.services.query_planner import QueryPlanningError
from app.services.smart_search import (
    MissingProfileError,
    SmartSearchResult,
    SmartSearchService,
    UnknownSegmentError,
)

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_CONFIG_ERROR = 2
EXIT_PLANNING_ERROR = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="careeros",
        description="CareerOS automation commands.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    search = subparsers.add_parser(
        "smart-search",
        help="Plan titles with Groq, seed source catalogs, then discover jobs.",
    )
    search.add_argument(
        "--title",
        action="append",
        default=[],
        metavar="TITLE",
        help="Requested title hint (repeatable, comma-separated allowed).",
    )
    search.add_argument(
        "--location",
        action="append",
        default=[],
        metavar="LOCATION",
        help="Location filter (repeatable, comma-separated allowed).",
    )
    search.add_argument(
        "--remote-only",
        action="store_true",
        help="Only include remote roles.",
    )
    search.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Max listings fetched per source (1-500, default 50).",
    )
    search.add_argument(
        "--segment",
        action="append",
        choices=list(ALL_SEGMENTS),
        default=[],
        metavar="SEGMENT",
        help="Company segment to search (repeatable; default: all segments).",
    )
    search.add_argument(
        "--no-seed",
        action="store_true",
        help="Skip catalog seeding; search already-registered sources only.",
    )
    search.add_argument(
        "--json",
        action="store_true",
        help="Print the full result as JSON (logs go to stderr).",
    )
    return parser


def _flatten(values: Sequence[str]) -> tuple[str, ...]:
    flattened: list[str] = []
    for value in values:
        flattened.extend(part.strip() for part in value.split(",") if part.strip())
    return tuple(flattened)


def result_to_dict(result: SmartSearchResult) -> dict[str, Any]:
    seeds = result.seeds
    report = result.discovery
    unverified = [outcome for outcome in seeds if outcome.status == "unverified"]
    return {
        "profile_version": result.profile_version,
        "query_source": result.plan.source,
        "query_model": result.plan.model,
        "query_note": result.plan.note,
        "titles": list(result.plan.titles),
        "segments": list(result.segments),
        "seed_registered": sum(o.status == "registered" for o in seeds),
        "seed_existing": sum(o.status == "exists" for o in seeds),
        "seed_unverified": len(unverified),
        "unverified_sources": [
            {
                "name": outcome.name,
                "source_type": outcome.source_type,
                "status": outcome.status.value,
                "sample_title": outcome.sample_title,
                "error": outcome.error,
            }
            for outcome in unverified
        ],
        "fetched": report.fetched,
        "new": report.new,
        "existing": report.existing,
        "closed": report.closed,
        "errors": report.errors,
        "per_source": [
            {
                "source_name": stats.source_name,
                "segment": result.source_segments.get(stats.source_name),
                "fetched": stats.fetched,
                "new": stats.new,
                "existing": stats.existing,
                "closed": stats.closed,
                "duplicates_within_run": stats.duplicates_within_run,
                "error": stats.error,
            }
            for stats in report.per_source
        ],
    }


def format_summary(result: SmartSearchResult) -> str:
    data = result_to_dict(result)
    source_label = data["query_source"]
    if data["query_model"]:
        source_label = f"{source_label} ({data['query_model']})"
    lines = [
        f"profile_version={data['profile_version']}",
        f"query_source={source_label}",
        f"titles ({len(data['titles'])}): {', '.join(data['titles'])}",
        f"segments: {', '.join(data['segments'])}",
        (
            f"seeds: registered={data['seed_registered']} "
            f"existing={data['seed_existing']} "
            f"unverified={data['seed_unverified']}"
        ),
        (
            f"discovery: fetched={data['fetched']} new={data['new']} "
            f"existing={data['existing']} closed={data['closed']} "
            f"errors={data['errors']}"
        ),
    ]
    per_segment: dict[str, dict[str, int]] = {}
    for stats in data["per_source"]:
        segment = stats["segment"] or "untagged"
        agg = per_segment.setdefault(
            segment, {"sources": 0, "fetched": 0, "new": 0, "errors": 0}
        )
        agg["sources"] += 1
        agg["fetched"] += stats["fetched"]
        agg["new"] += stats["new"]
        if stats["error"]:
            agg["errors"] += 1
    for segment in sorted(per_segment):
        agg = per_segment[segment]
        lines.append(
            f"  {segment}: sources={agg['sources']} fetched={agg['fetched']} "
            f"new={agg['new']} errors={agg['errors']}"
        )
    return "\n".join(lines)


def _configure_cli_logging(level: str) -> None:
    """Log JSON lines to stderr so stdout stays clean for --json output."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())


def _default_session_factory(
    settings: Settings,
) -> sessionmaker[Session]:
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    return create_session_factory(engine)


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = settings or Settings()
    _configure_cli_logging(settings.log_level)
    factory = session_factory or _default_session_factory(settings)

    if args.command != "smart-search":  # pragma: no cover - argparse enforces
        parser.error(f"unknown command {args.command!r}")
        return EXIT_CONFIG_ERROR

    if not 1 <= args.limit <= 500:
        parser.error("--limit must be between 1 and 500")
        return EXIT_CONFIG_ERROR

    try:
        with session_scope(factory) as session:
            result = SmartSearchService(session, settings).run(
                titles=_flatten(args.title),
                locations=_flatten(args.location),
                remote_only=args.remote_only,
                limit=args.limit,
                segments=args.segment or None,
                seed_sources=not args.no_seed,
            )
    except (MissingProfileError, UnknownSegmentError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    except QueryPlanningError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_PLANNING_ERROR
    except Exception as exc:  # scheduled runs should fail cleanly, not crash
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    if args.json:
        print(json.dumps(result_to_dict(result), indent=2))
    else:
        print(format_summary(result))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
