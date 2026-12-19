"""Read profession-to-skill links from the versioned O*NET 30.3 archive."""

import csv
import io
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

TABLES = ("Occupation Data.txt", "Essential Skills.txt", "Transferable Skills.txt",
          "Software Skills.txt")
SOURCE = "O*NET 30.3"
ARCHIVE = Path(__file__).resolve().parents[1] / "datasets/onet/onet30_3_text.zip"


@dataclass(frozen=True)
class Skill:
    key: str
    name: str
    kind: str


@dataclass(frozen=True)
class Profession:
    key: str
    title: str
    description: str
    skills: tuple[Skill, ...]


def _rows(archive, table, columns, *, max_bytes=32 * 1024 * 1024):
    matches = [e for e in archive.infolist()
               if PurePosixPath(e.filename).name == table and not e.is_dir()]
    if len(matches) != 1 or matches[0].file_size > max_bytes:
        raise ValueError(f"Expected one supported copy of {table}")
    with archive.open(matches[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        if not set(columns).issubset(reader.fieldnames or ()):
            raise ValueError(f"Unexpected columns in {table}")
        yield from reader


def load_catalog(path=ARCHIVE):
    """Build a fresh, deterministic snapshot. Does not extract or write files."""
    with ZipFile(path) as archive:
        records = {}
        for row in _rows(archive, TABLES[0], ("O*NET-SOC Code", "Title", "Description")):
            key = row["O*NET-SOC Code"].strip()
            title = row["Title"].strip()
            if key and title:
                records[key] = (title, row["Description"].strip())
        if not records:
            raise ValueError("Occupation table is empty")

        links = {key: {} for key in records}
        for table in TABLES[1:3]:
            columns = ("O*NET-SOC Code", "Element ID", "Element Name", "Recommend Suppress",
                       "Not Relevant")
            for row in _rows(archive, table, columns):
                relation = links.get(row["O*NET-SOC Code"].strip())
                element, name = row["Element ID"].strip(), row["Element Name"].strip()
                if (relation is None or not element or not name
                        or row["Recommend Suppress"].strip() == "Y"
                        or row["Not Relevant"].strip() == "Y"):
                    continue
                key = f"onet:skill:{element}"
                relation.setdefault(key, Skill(key, name, "skill"))

        for row in _rows(archive, TABLES[3], ("O*NET-SOC Code", "Workplace Example")):
            relation = links.get(row["O*NET-SOC Code"].strip())
            name = " ".join(row["Workplace Example"].split())
            if relation is not None and name:
                key = f"onet:tool:{name.casefold()}"
                relation.setdefault(key, Skill(key, name, "tool"))

    if not any(links.values()):
        raise ValueError("No valid occupation-to-skill links")
    return {
        key: Profession(
            key, title, description,
            tuple(sorted(links[key].values(), key=lambda item: (item.kind, item.name.casefold()))),
        )
        for key, (title, description) in records.items()
    }
