"""Document transaction, historic snapshots and ordered indexing outbox."""

import json
from datetime import datetime

from sqlalchemy import text

from app.core.database import evidence_engine

from .document import build
from .source import records


def register(engine, run):
    with engine.begin() as c:
        c.execute(
            text("""INSERT INTO corpus.runs VALUES (:rid,:cv,CAST(:data AS jsonb))
            ON CONFLICT(rid) DO UPDATE SET manifest=excluded.manifest"""),
            dict(rid=run["id"], cv=run["corpus_version"], data=json.dumps(run)),
        )


def error(engine, rid, where, reason):
    with engine.begin() as c:
        c.execute(
            text("""INSERT INTO corpus.errors VALUES (:r,:w,:s)
            ON CONFLICT(rid,location) DO UPDATE SET reason=excluded.reason"""),
            dict(r=rid, w=where, s=reason),
        )


def older(d, old):
    for k in ("revision", "effective"):
        a, b = d[k], old[k]
        if a and b and a.isdigit() and b.isdigit() and int(a) != int(b):
            return int(a) < int(b)
    return datetime.fromisoformat(d["retrieved"]) < old["retrieved"]


def persist(c, rid, d):
    args = {**d, "rid": rid, "meta": json.dumps(d["meta"])}

    def sql(query):
        return c.execute(text(query), args)

    sql(
        "INSERT INTO corpus.documents VALUES (:doc,:set_id) ON CONFLICT(doc) DO NOTHING"
    )
    sql("SELECT doc FROM corpus.documents WHERE doc=:doc FOR UPDATE")
    prior = sql(
        "SELECT state,retired FROM corpus.observations WHERE rid=:rid AND vid=:vid"
    ).first()
    if prior:
        return tuple(prior)
    old = (
        sql("SELECT * FROM corpus.versions WHERE doc=:doc AND active")
        .mappings()
        .first()
    )
    known = sql("SELECT active FROM corpus.versions WHERE vid=:vid").scalar()
    retired = 0
    if known is not None:
        state = "UNCHANGED" if known else "SUPERSEDED"
    else:
        state = "NEW" if not old else ("SUPERSEDED" if older(d, old) else "UPDATED")
        args["active"] = state != "SUPERSEDED"
        if state == "UPDATED":
            args["old"] = old["vid"]
            sql("UPDATE corpus.versions SET active=false WHERE vid=:old")
            retired = sql("""INSERT INTO corpus.events(rid,pid,action)
                SELECT :rid,pid,'DEACTIVATE' FROM corpus.passages
                WHERE vid=:old""").rowcount
            sql("UPDATE corpus.passages SET active=false WHERE vid=:old")
        sql("""INSERT INTO corpus.versions VALUES
            (:vid,:doc,:rid,:label,:revision,:effective,:content,CAST(:meta AS jsonb),
             :url,:raw_path,:raw_sha,:ordinal,:retrieved,:active)""")
        c.execute(
            text("""INSERT INTO corpus.passages VALUES
            (:pid,:vid,:section,:paragraph,:first_word,:last_word,:body,:checksum,
             :active)"""),
            [dict(**part, vid=d["vid"], active=args["active"]) for part in d["parts"]],
        )
        if args["active"]:
            args["action"] = "INDEX" if state == "NEW" else "REINDEX"
            sql("""INSERT INTO corpus.events(rid,pid,action)
                SELECT :rid,pid,:action FROM corpus.passages WHERE vid=:vid""")
    for name, result in d.get("terms", {}).items():
        args.update(term=name, status=result["status"], rx=None)
        if result["status"] == "resolved":
            (ingredient,) = result["ingredients"]
            args.update(rx=ingredient["rxcui"], name=ingredient["name"])
            sql("""INSERT INTO corpus.medications VALUES (:rx,:name)
                 ON CONFLICT(rxcui) DO UPDATE SET name=excluded.name""")
            sql("INSERT INTO corpus.terms VALUES (:term,:rx) ON CONFLICT DO NOTHING")
        sql("""INSERT INTO corpus.mentions VALUES (:vid,:term,:status,:rx)
            ON CONFLICT(vid,term) DO UPDATE SET status=excluded.status,
                rxcui=excluded.rxcui
            WHERE excluded.status!='unavailable'""")
    args.update(state=state, retired=retired)
    sql("INSERT INTO corpus.observations VALUES (:rid,:vid,:state,:retired)")
    return state, retired


def validate(root, run):
    """Compare the current snapshot and the first stored source of each version."""
    from app.core.util import digest

    from .source import sha

    checked = {}
    with evidence_engine().connect() as c:
        for row, page, n in records(root, run):
            d = build(row, page, n, run["config"])
            stored = (
                c.execute(
                    text("""SELECT * FROM corpus.versions
                WHERE vid=:vid"""),
                    d,
                )
                .mappings()
                .one()
            )
            raw = (root / stored["raw_path"]).read_bytes()
            source = json.loads(raw)["results"][stored["ordinal"]]
            if sha(raw) != stored["raw_sha"] or digest(source) != d["content"]:
                raise ValueError("Original source mismatch")
            for key in (
                "doc",
                "label",
                "effective",
                "revision",
                "content",
                "meta",
                "url",
            ):
                if stored[key] != d[key]:
                    raise ValueError("Metadata mismatch: " + key)
            actual = (
                c.execute(
                    text("""SELECT pid,section,paragraph,first_word,
                last_word,body,checksum,active FROM corpus.passages
                WHERE vid=:vid"""),
                    d,
                )
                .mappings()
                .all()
            )
            expected = {
                part["pid"]: dict(**part, active=stored["active"])
                for part in d["parts"]
            }
            if {r["pid"]: dict(r) for r in actual} != expected:
                raise ValueError("Passage mismatch: " + d["vid"])
            checked[d["vid"]] = len(actual)
    return dict(versions=len(checked), passages=sum(checked.values()))
