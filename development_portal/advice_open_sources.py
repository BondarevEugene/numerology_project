"""Bounded read-only source adapters for the editorial preview, not a delivery worker.

No personal data is sent. Raw corpora are never persisted. The approved source
selection is cached per process and must be reviewed before any client delivery.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib import parse, request

LOG = logging.getLogger(__name__)
ONET_URL = "https://www.onetcenter.org/dl_files/database/db_31_1_csv/task_statements.csv"
ESCO_URL = "https://ec.europa.eu/esco/api/search"
WIKI_URL = "https://query.wikidata.org/sparql"
FDC_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
ONET_DOC = "https://www.onetcenter.org/dictionary/31.1/csv/task_statements.html"
ONET_LICENSE = "https://www.onetcenter.org/license_db.html"
ESCO_DOC = "https://esco.ec.europa.eu/en/about-esco/faq"
WIKI_DOC = "https://www.wikidata.org/wiki/Wikidata:Licensing"
FDC_DOC = "https://fdc.nal.usda.gov/api-guide/"
WIKI_QUERY = """SELECT DISTINCT ?item ?enLabel ?ruLabel ?ukLabel WHERE {
  { ?item wdt:P31 wd:Q47728. } UNION { ?item wdt:P279 wd:Q47728. }
  ?item rdfs:label ?enLabel. FILTER(LANG(?enLabel)="en")
  OPTIONAL { ?item rdfs:label ?ruLabel. FILTER(LANG(?ruLabel)="ru") }
  OPTIONAL { ?item rdfs:label ?ukLabel. FILTER(LANG(?ukLabel)="uk") }
} ORDER BY ?item LIMIT 300"""
# Explicit editorial themes; never use a birth number to infer professional aptitude.
ROLES = {
1: {"Project Management Specialists":"Управление проектами","Administrative Services Managers":"Организация процессов","Management Analysts":"Аналитика управления","Meeting, Convention, and Event Planners":"Организация событий","Training and Development Managers":"Координация обучения","Public Relations Managers":"Коммуникации"},
2: {"Human Resources Specialists":"Работа с персоналом","Human Resources Assistants, Except Payroll and Timekeeping":"Координация персонала","Customer Service Representatives":"Поддержка клиентов","Meeting, Convention, and Event Planners":"Организация встреч","Librarians and Media Collections Specialists":"Работа с информацией","Training and Development Specialists":"Обучение"},
3: {"Training and Development Specialists":"Обучение","Instructional Coordinators":"Организация занятий","Technical Writers":"Техническая редактура","Editors":"Редактура","Data Scientists":"Анализ данных","Librarians and Media Collections Specialists":"Библиотечная работа"},
4: {"Commercial and Industrial Designers":"Проектирование","Graphic Designers":"Графический дизайн","Web Developers":"Веб-разработка","Management Analysts":"Анализ процессов","Interior Designers":"Проектирование пространств","Project Management Specialists":"Развитие проектов"},
5: {"Market Research Analysts and Marketing Specialists":"Маркетинговые исследования","Public Relations Specialists":"Коммуникации","Writers and Authors":"Письмо","Meeting, Convention, and Event Planners":"Организация событий","Technical Writers":"Объяснение сложного","Customer Service Representatives":"Диалог с клиентами"},
6: {"Graphic Designers":"Визуальное творчество","Interior Designers":"Организация пространства","Photographers":"Фотография","Film and Video Editors":"Монтаж видео","Recreation Workers":"Организация досуга","Customer Service Representatives":"Сервис"},
7: {"Project Management Specialists":"Реализация проектов","Technical Writers":"Техническая редактура","Operations Research Analysts":"Исследование процессов","Web Developers":"Веб-разработка","Logisticians":"Планирование ресурсов","Training and Development Specialists":"Развитие навыков"},
8: {"Management Analysts":"Анализ управления","Budget Analysts":"Планирование бюджета","Business Intelligence Analysts":"Бизнес-аналитика","Project Management Specialists":"Управление проектами","Administrative Services Managers":"Организация процессов","Logisticians":"Логистика"},
9: {"Training and Development Specialists":"Передача знаний","Social and Community Service Managers":"Общественные проекты","Fundraisers":"Организация поддержки","Recreation Workers":"Организация досуга","Instructional Coordinators":"Организация обучения","Project Management Specialists":"Завершение проектов"},
}
ESCO_SEARCH = {
1:"управління командою",2:"спілкування",3:"навчання",4:"планування",5:"комунікація",
6:"творчість",7:"управління часом",8:"управління проєктами",9:"наставництво",
}
# Only explicitly safe illustrated hobby concepts are candidates. Unknown items
# from a public knowledge graph are never automatically sent to a subscriber.
HOBBY_ALLOW = {
"reading","gardening","knitting","crocheting","embroidery","origami","painting",
"drawing","photography","calligraphy","chess","board game","jigsaw puzzle",
"birdwatching","writing","poetry","book collecting","stamp collecting",
"pottery","ceramics","flower arranging","sewing","quilting","dancing",
"singing","playing musical instruments","baking","cooking","chess composition",
"creative writing","3d printing","scrapbooking","model building","woodworking",
"astronomy","amateur astronomy","language learning","yoga","needlework",
}
# Themes guide the choice of a hobby to explore, not a trait assignment.
HOBBY_THEMES = {
    1:{"board game","chess","model building","creative writing","3d printing","photography"},
    2:{"reading","board game","gardening","language learning","knitting","flower arranging"},
    3:{"reading","writing","poetry","creative writing","astronomy","amateur astronomy"},
    4:{"origami","model building","3d printing","pottery","woodworking","jigsaw puzzle","ceramics"},
    5:{"language learning","photography","creative writing","book collecting","board game","writing"},
    6:{"painting","drawing","flower arranging","pottery","ceramics","sewing","baking","singing"},
    7:{"chess","jigsaw puzzle","astronomy","amateur astronomy","birdwatching","language learning","model building"},
    8:{"chess","model building","3d printing","woodworking","stamp collecting","book collecting","origami"},
    9:{"writing","poetry","drawing","reading","singing","gardening","creative writing"},
}
# Exclude regulated, high-risk or sensitive tasks, and tasks mentioning weapons.
UNSAFE = re.compile(
    r"\b(weapon\w*|firearm\w*|missile\w*|ammunition|bomb\w*|explosi\w*|combat|military|"
    r"surveillance|patient\w*|diagnos\w*|medic\w*|prescri\w*|surgery|"
    r"tax\w*|legal|law enforcement|gambl\w*|wager\w*|securit(?:y|ies)|investment\w*|"
    r"personal data|confidential|classified|hazard\w*|fire fighting|chemic\w*|radiation)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Candidate:
    source: str
    id: str
    label: str
    original: str
    language: str
    url: str
    category: str
    license: str
    prompt: str


class SameHostRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old,new=(parse.urlsplit(req.full_url),parse.urlsplit(newurl))
        if new.scheme!="https" or new.hostname!=old.hostname:
            raise ValueError("redirect_blocked")
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(url, *, maximum=2_000_000, accept="application/json"):
    parsed=parse.urlsplit(url)
    if parsed.scheme!="https" or parsed.hostname not in {
        "www.onetcenter.org","ec.europa.eu","query.wikidata.org","api.nal.usda.gov",
    }:
        raise ValueError("source_not_allowed")
    req=request.Request(url,headers={"User-Agent":"Numerology editorial source reader/1.0","Accept":accept})
    with request.build_opener(SameHostRedirect()).open(req,timeout=12) as r:
        raw=r.read(maximum+1)
    if len(raw)>maximum:
        raise ValueError("source_response_too_large")
    return raw


def parse_onet(raw):
    rows=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
    required={"O*NET-SOC Code","Title","Task ID","Task","Task Type"}
    if not rows.fieldnames or not required.issubset(rows.fieldnames):
        raise ValueError("source_schema")
    candidates={n:[] for n in ROLES}
    total=0
    seen=set()
    for row in rows:
        total+=1
        code=row["O*NET-SOC Code"]
        tid=row["Task ID"]
        name=row["Title"]
        task=" ".join(row["Task"].split())
        if not re.fullmatch(r"\d{2}-\d{4}\.\d{2}",code) or not tid.isdigit():
            continue
        if row["Task Type"]!="Core" or not 15<=len(task)<=350 or UNSAFE.search(task):
            continue
        key=(code,tid)
        if key in seen:
            continue
        seen.add(key)
        for number,mapping in ROLES.items():
            if name not in mapping:
                continue
            candidates[number].append(Candidate(
                "onet-31.1",f"{code}:{tid}",mapping[name],task,"en",
                f"https://www.onetonline.org/link/summary/{code}","work","CC BY 4.0",
                "Посмотри, какая часть этой рабочей задачи кажется интересной. Какой безопасный навык можно исследовать на небольшом личном проекте?",
            ))
    if not total or not any(candidates.values()):
        raise ValueError("empty_source")
    return total,{n:tuple(cards) for n,cards in candidates.items()}


def parse_esco(raw):
    data=json.loads(raw)
    out=[]
    for row in data.get("_embedded",{}).get("results",[]):
        uri=row.get("uri","")
        title=row.get("title","")
        if not re.fullmatch(r"https?://data\.europa\.eu/esco/skill/[0-9a-f-]{36}",uri) or not isinstance(title,str) or not 2<=len(title)<=200:
            continue
        # Source label is Ukrainian, not a Russian machine translation.
        out.append(Candidate("esco-v1.2.0",uri, title,title,"uk",uri,"work",
                             "European Commission reuse policy",
                             "Изучи описание навыка и реши, стоит ли попробовать его на собственной задаче."))
    return tuple(out)


def parse_wiki(raw):
    rows=json.loads(raw).get("results",{}).get("bindings",[])
    result=[]
    seen=set()
    for row in rows:
        def val(key):
            return row.get(key,{}).get("value","")
        item=val("item")
        en=val("enLabel")
        if not re.fullmatch(r"https?://www\.wikidata\.org/entity/Q[1-9][0-9]*",item) or en.casefold() not in HOBBY_ALLOW:
            continue
        ident=item.rsplit("/",1)[1]
        if ident in seen:
            continue
        seen.add(ident)
        label=val("ruLabel") or val("ukLabel") or en
        locale="ru" if val("ruLabel") else "uk" if val("ukLabel") else "en"
        if not 1<=len(label)<=150:
            continue
        result.append(Candidate("wikidata",ident,label,en,locale,f"https://www.wikidata.org/wiki/{ident}",
                                "hobby","CC0",
                                "Узнай, что нужно для первого знакомства с этим увлечением. Можно ли попробовать его без покупок и риска?"))
    return len(rows),tuple(result)


def parse_foods(raw):
    result=[]
    for row in json.loads(raw).get("foods",[]):
        ident=row.get("fdcId")
        label=row.get("description")
        if type(ident) is not int or ident<=0 or not isinstance(label,str) or not 2<=len(label)<=200:
            continue
        # Only a neutral reference to a food catalogue, no diet inferred by number.
        result.append(Candidate("usda-fdc",str(ident),label,label,"en",
                                f"https://fdc.nal.usda.gov/food-details/{ident}/nutrients",
                                "nutrition","CC0",
                                "Посмотри на состав продукта с учётом своих предпочтений и ограничений. Это справочник, не назначение рациона."))
    return tuple(result)


def _select(cards,number,day,count=3):
    ordered=sorted(cards,key=lambda c:hashlib.sha256(f"{number}:{c.source}:{c.id}".encode()).digest())
    if not ordered:
        return ()
    start=day.toordinal()%len(ordered)
    return tuple(ordered[(start+i)%len(ordered)] for i in range(min(count,len(ordered))))


class SourcePreview:
    """Process cache only; transient outage or invalid rows never become advice."""
    def __init__(self, *, loader=fetch, clock=time.monotonic):
        self.loader=loader
        self.clock=clock
        self.lock=threading.Lock()
        self.onet=None
        self.wiki=None
        self.esco={}
        self.food=None

    def _load_onet(self):
        return parse_onet(self.loader(ONET_URL,maximum=5_000_000,accept="text/csv"))

    def _load_wiki(self):
        url=WIKI_URL+"?"+parse.urlencode({"query":WIKI_QUERY,"format":"json"})
        return parse_wiki(self.loader(url,accept="application/sparql-results+json"))

    def _load_esco(self,number):
        url=ESCO_URL+"?"+parse.urlencode({"text":ESCO_SEARCH[number],"type":"skill","language":"uk","limit":25,"selectedVersion":"v1.2.0"})
        return parse_esco(self.loader(url))

    def _load_food(self,key):
        url=FDC_URL+"?"+parse.urlencode({"api_key":key,"query":"lentils","pageSize":10,"dataType":"Foundation"})
        return parse_foods(self.loader(url))

    def refresh(self,number,food_key=None):
        if number not in ROLES:
            raise ValueError("invalid number")
        if not self.lock.acquire(blocking=False):
            return
        try:
            now=self.clock()
            todo={}
            # Pinned release: no request per subscriber or every page load.
            if not self.onet or now-self.onet[0]>7*86400:
                todo["onet"]=lambda:self._load_onet()
            if not self.wiki or now-self.wiki[0]>86400:
                todo["wiki"]=lambda:self._load_wiki()
            if number not in self.esco or now-self.esco[number][0]>86400:
                todo["esco"]=lambda:self._load_esco(number)
            if food_key and (not self.food or now-self.food[0]>86400):
                todo["food"]=lambda:self._load_food(food_key)
            if not todo:
                return
            with ThreadPoolExecutor(max_workers=4) as workers:
                jobs={name:workers.submit(loader) for name,loader in todo.items()}
                for name,future in jobs.items():
                    try:
                        result=future.result()
                    except Exception as error:
                        # Do not log URL (may contain an API key), body or arbitrary exception string.
                        LOG.warning("Advice source unavailable: %s (%s)",name,type(error).__name__)
                        continue
                    record=(now,result,datetime.now(UTC).isoformat(timespec="seconds"))
                    if name=="esco":
                        self.esco[number]=record
                    else:
                        setattr(self,name,record)
        finally:
            self.lock.release()

    def overview(self,number,day):
        onet_rows,onet_by=self.onet[1] if self.onet else (0,{})
        work=onet_by.get(number,())
        wiki_rows,hobbies=self.wiki[1] if self.wiki else (0,())
        esco_record=self.esco.get(number)
        esco=esco_record[1] if esco_record else ()
        food=self.food[1] if self.food else ()
        # A source-backed message preview cycles through reviewed candidate references;
        # no real output is authorized or sent. Keep general health separate.
        theme_hobbies=tuple(card for card in hobbies if card.original.casefold() in HOBBY_THEMES[number])
        previews=(*work,*esco,*theme_hobbies)
        source_daily=_select(previews,number,day,count=1)
        return dict(onet_rows=onet_rows,work_candidates=len(work),source_daily=source_daily[0] if source_daily else None,
                    number_counts={n:len(onet_by.get(n,())) for n in ROLES},
                    onet_sample=_select(work,number,day),wiki_rows=wiki_rows,hobby_candidates=len(hobbies),
                    theme_hobby_count=len(theme_hobbies),hobby_sample=_select(theme_hobbies,number,day),esco_count=len(esco),esco_sample=_select(esco,number,day),
                    food_count=len(food),food_sample=_select(food,0,day),
                    checked={k:v[2] for k,v in (("onet",self.onet),("wiki",self.wiki),("esco",esco_record),("food",self.food)) if v})
