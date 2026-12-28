"""One Russian portrait publication for every delivery channel.

The report's editorial base, extensions, examples and matrix come from a
single catalogue result; an older remote V2 row cannot replace just the base
when the full knowledge publication is unavailable.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date

from numerology_bot.extended_pdf import ReportFacts, render_deep
from numerology_bot.knowledge_store import (
    cases_from_rows,
    enrich_from_rows,
    matrix_reading,
    seed_rows,
)
from numerology_bot.personality_v2 import Personality

LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PortraitReport:
    facts: ReportFacts
    editorial: Personality
    source: str
    rows: dict
    knowledge_source: str
    social: dict
    social_source: str
    patterns: dict | None = None
    patterns_source: str | None = None
    locale: str = "ru"
    localized: object | None = None

    def render(self, *, sample=False, portal_url=None, observations=(), first_step=(), pair=None) -> bytes:
        # The publication is identical across channels; optional self-reported
        # observations and portal link are explicitly separate from its content.
        kwargs = {
            "context_cases": self.localized.cases(self.facts.number) if self.localized else cases_from_rows(self.facts.number, self.rows),
            "matrix_detail": self.localized.matrix(self.facts.counts) if self.localized else matrix_reading(self.facts.counts, self.rows),
            "social": self.social,
            "sample": sample,
            "locale": self.locale,
        }
        if self.patterns is not None:
            kwargs["patterns"] = self.patterns
        if pair is not None:
            kwargs["pair"] = pair
        if portal_url:
            kwargs["portal_url"] = portal_url
        if observations:
            kwargs["observations"] = observations
        if first_step:
            kwargs["first_step"] = first_step
        return render_deep(self.facts, self.editorial, **kwargs)


async def load_report(birth: date, knowledge_catalog, social_catalog, *, patterns_catalog=None, locale="ru", localized_catalog=None) -> PortraitReport:
    facts = ReportFacts.day(birth)
    if locale!="ru":
        from numerology_bot.localized_catalog import LocalizationUnavailable
        if localized_catalog is None:
            raise LocalizationUnavailable("No reviewed translation")
        pub=await localized_catalog.get(locale)
        return PortraitReport(facts,pub.personality(facts.number),pub.source,pub.rows,pub.source,
                              pub.social[facts.number],pub.source,pub.patterns,pub.source,locale,pub)
    try:
        rows, source = await knowledge_catalog.get()
        editorial = enrich_from_rows(facts.number, rows)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        # A corrupted/unwritable local replica is distinct from an explicit,
        # validated local publication; only the former uses the bundled seed.
        LOG.warning("Knowledge catalogue unavailable; using approved embedded release")
        rows, source = seed_rows(), "bundled"
        editorial = enrich_from_rows(facts.number, rows)
    social, social_source = await social_catalog.get(facts.number)
    patterns, patterns_source = (None, None)
    if patterns_catalog is not None:
        patterns, patterns_source = await patterns_catalog.get()
    return PortraitReport(facts, editorial, source, rows, source,
                          social, social_source, patterns, patterns_source)
