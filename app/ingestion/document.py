"""Canonical source identity and section-local word offsets."""

from pydantic import BaseModel, Field

from app.core.util import digest
from app.services.datawork.audit_cli import strings
from app.services.datawork.passages import FIELDS
from app.tools.http import SourceError

SECTIONS = (
    FIELDS
    + """warnings_and_cautions boxed_warning pregnancy nursing_mothers
geriatric_use renal_impairment use_in_specific_populations adverse_reactions
clinical_pharmacology indications_and_usage""".split()
)
META = "generic_name brand_name substance_name manufacturer_name rxcui".split()


class Label(BaseModel):
    id: str = Field(min_length=1, pattern=r"\S")
    set_id: str | None = None
    effective_time: str | None = None
    version: str | int | None = None
    openfda: dict | None = None


def chunks(text, size, overlap):
    if not 0 <= overlap < size:
        raise ValueError("Invalid overlap")
    words = text.split()
    start = 0
    while start < len(words):
        end = min(start + size, len(words))
        if end < len(words):
            for i in range(end, start + max(overlap, size // 2), -1):
                if words[i - 1].endswith((".", "!", "?")):
                    end = i
                    break
        yield start, end, " ".join(words[start:end])
        if end == len(words):
            break
        start = end - overlap


def normalize(names, service, cache):
    result = {}
    for name in dict.fromkeys(names):
        key = name.casefold()
        if key not in cache:
            try:
                cache[key] = service.normalize(name)
            except (
                SourceError,
                AttributeError,
                KeyError,
                TypeError,
                ValueError,
            ) as exc:
                cache[key] = dict(
                    status="unavailable",
                    reason=getattr(exc, "reason", "invalid"),
                    ingredients=[],
                    input=name,
                )
        result[name] = cache[key]
    return result


def build(row, page, n, cfg):
    label = Label.model_validate(row)
    meta = {k: strings((label.openfda or {}).get(k)) or None for k in META}
    doc = digest(
        ["openFDA", "set", label.set_id]
        if label.set_id
        else ["openFDA", "label", label.id]
    )
    content = digest(row)
    vid = digest([doc, content, "words-v1", cfg["size"], cfg["overlap"]])
    parts = []
    duplicates = 0
    # Some FDA labels expose a medication guide only. Keep its true field name.
    fields = (
        SECTIONS
        if any(strings(row.get(k)) for k in SECTIONS)
        else [*SECTIONS, "spl_medguide"]
    )
    for section in fields:
        raw = row.get(section)
        seen = set()
        for pos, paragraph in enumerate(raw if isinstance(raw, list) else [raw]):
            if paragraph is None:
                continue
            if not isinstance(paragraph, str):
                raise ValueError("Invalid section type")
            for start, end, text in chunks(paragraph, cfg["size"], cfg["overlap"]):
                checksum = digest(text)
                if checksum in seen:
                    duplicates += 1
                    # Retain repeated context and offsets in the source.
                seen.add(checksum)
                parts.append(
                    dict(
                        pid=digest([vid, section, pos, start, end, checksum]),
                        section=section,
                        paragraph=pos,
                        first_word=start,
                        last_word=end,
                        body=text,
                        checksum=checksum,
                    )
                )
    if not parts:
        raise ValueError("No usable sections")
    return dict(
        doc=doc,
        vid=vid,
        content=content,
        label=label.id,
        set_id=label.set_id,
        effective=label.effective_time,
        revision=str(label.version) if label.version is not None else None,
        meta=meta,
        url="https://api.fda.gov/drug/label.json?search=id:" + label.id,
        raw_path=page["path"],
        raw_sha=page["sha256"],
        ordinal=n,
        retrieved=page["retrieved"],
        parts=parts,
        duplicates=duplicates,
    )
