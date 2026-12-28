"""Nine sourced profiles, demographic arithmetic and real PDFs."""
import asyncio
import json
from datetime import date
from io import BytesIO

import pytest
from numerology_bot.extended_pdf import ReportFacts, render_deep, render_extended
from numerology_bot.knowledge_store import (
    cases_from_rows,
    enrich_from_rows,
    matrix_reading,
    seed_rows,
)
from numerology_bot.personality_v2 import validate
from numerology_bot.social_knowledge import SocialCatalog, open_social, seed_social
from pypdf import PdfReader


def test_source_data_and_appendix_for_every_number(tmp_path):
    social = open_social(tmp_path/"social.sqlite")
    assert len(social)==9
    assert all(social[n]==seed_social()[n] for n in range(1,10))
    assert sum(social[1]["population"]["counts"])==39722137
    assert social[8]["population"]["counts"][7]==3922046
    assert len({b["name"] for r in social.values() for b in r["bios"]})==18
    base=seed_rows()
    for n,row in social.items():
        facts=ReportFacts.day(date(2000,2,n))
        p=render_deep(facts,enrich_from_rows(n,base),context_cases=cases_from_rows(n,base),
                      matrix_detail=matrix_reading(facts.counts,base),social=row)
        pdf=PdfReader(BytesIO(p))
        assert len(pdf.pages)==17
        appendix=" ".join(" ".join(page.extract_text().split()) for page in pdf.pages[12:])
        for b in row["bios"]:
            assert b["name"] in appendix
        for k in ("social","plus","minus","family_find","family_build"):
            assert " ".join(row[k].split()) in appendix
        for k in ("careers","hobbies","practices"):
            for item in row[k]:
                assert " ".join(item.split()) in appendix
        assert "частота рождения" in appendix
        assert len(PdfReader(BytesIO(render_extended(facts,validate(base[n]["base"],n,"ru"),social=row))).pages)==15


def test_catalog_preference_isolation_and_exact_fallback(tmp_path):
    data=seed_social()
    calls=[]
    async def neon(number,locale):
        calls.append((number,locale))
        return {"records":{str(n):row for n,row in data.items()}}
    cat=SocialCatalog(tmp_path/"social.sqlite",neon)
    assert asyncio.run(cat.get(8))==(data[8],"neon")
    assert asyncio.run(cat.get(1))==(data[1],"neon")
    assert calls==[(1,"ru")]
    async def divergent(number,locale):
        rows=json.loads(json.dumps(data))
        rows["8"]["family_find"]="Изменение только в одной базе"
        return {"records":rows}
    assert asyncio.run(SocialCatalog(tmp_path/"social.sqlite",divergent).get(8))==(data[8],"sqlite")
    with pytest.raises(ValueError):
        asyncio.run(cat.get(10))
