"""Discover, inspect, and load tabular inputs for SciViz Ledger.

Adapted from the author's prior text-only StatLab source loader.

No assumption is made about where a case stores its table. ``inspect_case``
reports candidate JSON pointers; the analyst then selects one explicitly in the
analysis plan. This module never executes SQL other than read-only queries.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import os
import sqlite3
from pathlib import Path
from typing import Any

class SourceError(ValueError):
    pass


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def json_default(obj: Any) -> Any:
    if isinstance(obj, bytes):
        try:
            return obj.decode("utf-8")
        except UnicodeDecodeError:
            return {"__bytes_base64__": base64.b64encode(obj).decode("ascii")}
    if isinstance(obj, Path):
        return str(obj)
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            pass
    return str(obj)


def sanitize_json(obj: Any) -> Any:
    """Convert non-finite floats to None and tuples/Path to JSON types."""
    if isinstance(obj, dict):
        return {str(k): sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, (str, int, bool)) or obj is None:
        return obj
    if isinstance(obj, bytes):
        try:
            return obj.decode("utf-8")
        except Exception:
            return {"__bytes_base64__": base64.b64encode(obj).decode("ascii")}
    return json_default(obj)


def compact_json(obj: Any, limit: int | None = None) -> str:
    text = json.dumps(sanitize_json(obj), ensure_ascii=False, separators=(",", ":"), default=json_default)
    if limit is not None and len(text) > limit:
        return text[:limit] + f"… [truncated; total {len(text)} chars]"
    return text


def decode_text_bytes(raw: bytes, encoding: str | None = "auto") -> tuple[str, str]:
    if encoding and encoding.lower() != "auto":
        return raw.decode(encoding), encoding
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16"), "utf-16"
    for enc in ("utf-8", "gb18030", "cp1252"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replacement"


def read_json(path: str | Path) -> Any:
    raw = Path(path).read_bytes()
    text, _ = decode_text_bytes(raw, "auto")
    return json.loads(text)


def resolve_path(root: Any, path: str | None) -> Any:
    if path in (None, "", ".", "$"):
        return root
    if path.startswith("$."):
        path = path[2:]
    if path.startswith("/"):
        # Minimal RFC6901 JSON pointer support.
        cur = root
        for raw_part in path.split("/")[1:]:
            part = raw_part.replace("~1", "/").replace("~0", "~")
            if isinstance(cur, list):
                cur = cur[int(part)]
            else:
                cur = cur[part]
        return cur
    cur = root
    parts = path.split(".")
    i = 0
    while i < len(parts):
        if isinstance(cur, dict):
            # Prefer the longest remaining joined key so keys containing dots work.
            found = False
            for j in range(len(parts), i, -1):
                key = ".".join(parts[i:j])
                if key in cur:
                    cur = cur[key]
                    i = j
                    found = True
                    break
            if not found:
                raise SourceError(f"path not found: {path}; missing component {parts[i]!r}; keys here: {list(cur)[:30]}")
        elif isinstance(cur, list):
            try:
                cur = cur[int(parts[i])]
            except Exception as exc:
                raise SourceError(f"path not found or invalid list index in {path}") from exc
            i += 1
        else:
            raise SourceError(f"path not found: {path}; stopped before {parts[i]!r} on a {type(cur).__name__}")
    return cur


def _normalize_columns(cols: Any) -> list[str]:
    out: list[str] = []
    names: list[str] = []
    for c in cols:
        if isinstance(c, dict):
            c = c.get("name") or c.get("column") or c.get("key") or c.get("title")
        if c is None:
            c = "column"
        out.append(str(c))
    seen: dict[str, int] = {}
    for c in out:
        if c in seen:
            seen[c] += 1
            names.append(f"{c}__{seen[c]}")
        else:
            seen[c] = 1
            names.append(c)
    return names


def _rows_from_records(records: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    cols: list[str] = []
    for r in records:
        if not isinstance(r, dict):
            raise SourceError("records must be JSON objects (dictionaries) to use as a table")
        for k in r:
            if str(k) not in cols:
                cols.append(str(k))
    rows = [{c: r.get(c) for c in cols} for r in records]
    return cols, rows


def _coerce_table(value: Any) -> tuple[list[str], list[dict[str, Any]]] | None:
    """Return (columns, records) if value has an unambiguous tabular shape."""
    if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
        return _rows_from_records(value)
    if isinstance(value, dict):
        cols_obj = value.get("columns") or value.get("fields") or value.get("headers")
        rows_obj = value.get("rows") if "rows" in value else value.get("data", value.get("records"))
        if cols_obj is not None and rows_obj is not None and isinstance(cols_obj, list) and isinstance(rows_obj, list):
            cols = _normalize_columns(cols_obj)
            if rows_obj and all(isinstance(r, dict) for r in rows_obj):
                # If the explicit column names differ only in display wording, use them if present as keys.
                if all(all(c in r for c in cols) for r in rows_obj[:5]):
                    return cols, [{c: r.get(c) for c in cols} for r in rows_obj]
                return _rows_from_records(rows_obj)
            if all(isinstance(r, (list, tuple)) for r in rows_obj):
                return cols, [{c: (list(r)[i] if i < len(r) else None) for i, c in enumerate(cols)} for r in rows_obj]
        # dict of equal-length column arrays (at least two atomic columns;
        # metadata objects such as output_contract must not look like a table)
        if len(value) >= 2 and all(isinstance(v, list) for v in value.values()):
            lengths = {len(v) for v in value.values()}
            if (len(lengths) == 1 and next(iter(lengths)) > 0
                    and all(all(not isinstance(x, (dict, list)) for x in v[:100]) for v in value.values())):
                cols = list(value.keys())
                n = len(value[cols[0]])
                return cols, [{c: value[c][i] for c in cols} for i in range(n)]
    return None


def _infer_kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    return type(value).__name__


def _table_profile(value: Any, max_cols: int = 80) -> list[dict[str, Any]]:
    got = _coerce_table(value)
    if not got:
        return []
    cols, rows = got
    out = []
    for c in cols[:max_cols]:
        vals = [r.get(c) for r in rows]
        nonnull = [v for v in vals if v is not None and v != ""]
        kinds: dict[str, int] = {}
        for v in nonnull[:5000]:
            kinds[_infer_kind(v)] = kinds.get(_infer_kind(v), 0) + 1
        sample = []
        for v in nonnull[:3]:
            sample.append(v if not isinstance(v, str) or len(v) <= 100 else v[:100] + "…")
        out.append({"name": c, "nonnull": len(nonnull), "kinds": kinds, "sample": sample})
    return out


def inspect_case(case_path: str | Path) -> dict[str, Any]:
    p = Path(case_path).resolve()
    raw = p.read_bytes()
    case = read_json(p)
    info: dict[str, Any] = {"file": str(p), "bytes": len(raw), "sha256": sha256_bytes(raw),
                            "top_level_type": type(case).__name__,
                            "top_level_keys": list(case) if isinstance(case, dict) else None,
                            "fields": [], "candidate_tables": [], "candidate_files": [], "notes": []}
    base = p.parent

    def add_field(path: str, v: Any, depth: int) -> None:
        typ = _infer_kind(v)
        rec: dict[str, Any] = {"path": path, "type": typ}
        if isinstance(v, str):
            rec["chars"] = len(v)
            rec["preview"] = v[:500] + ("…" if len(v) > 500 else "")
        elif isinstance(v, (int, float, bool)) or v is None:
            rec["value"] = v
        elif isinstance(v, list):
            rec["length"] = len(v)
            if len(v) <= 12 and all(not isinstance(x, (dict, list)) for x in v):
                rec["value"] = v
            elif v:
                rec["first_item_keys"] = list(v[0]) if isinstance(v[0], dict) else None
        elif isinstance(v, dict):
            rec["keys"] = list(v)[:100]
            rec["key_count"] = len(v)
            if len(compact_json(v)) <= 1600:
                rec["value"] = v
        info["fields"].append(rec)

    def maybe_file(s: str) -> None:
        if not s or "\n" in s or len(s) > 500 or len(s) < 3:
            return
        try:
            candidate = (base / s) if not os.path.isabs(s) else Path(s)
            if candidate.exists() and candidate.is_file():
                info["candidate_files"].append({"path": s, "kind": "relative_to_case" if not os.path.isabs(s) else "absolute",
                                                "bytes": candidate.stat().st_size})
        except (OSError, ValueError):
            pass

    def walk(v: Any, path: str, depth: int) -> None:
        if path.count(".") <= 2 or path.split(".")[0] in {"input", "data", "dataset", "datasets", "resource", "resources"}:
            add_field(path, v, depth)
        leaf = path.rsplit(".", 1)[-1].lower()
        metadata_like = any(tok in leaf for tok in ("contract", "requirement", "rubric", "instruction", "schema"))
        table = None if metadata_like else _coerce_table(v)
        if table is not None:
            cols, rows = table
            frac = None
            info["candidate_tables"].append({
                "path": path, "n_rows": len(rows), "n_cols": len(cols),
                "columns_profile": _table_profile(v), "sample_rows": rows[:2],
                "shape": [len(rows), len(cols)]
            })
            return
        if isinstance(v, dict):
            if depth >= 8:
                return
            for k, child in v.items():
                # prevent massive nested output; tolerate unusual JSON keys
                child_path = f"{path}.{k}" if path else str(k)
                try:
                    walk(child, child_path, depth + 1)
                except Exception as exc:
                    info["fields"].append({"path": child_path, "type": _infer_kind(child), "note": f"not expanded: {exc}"})
        elif isinstance(v, list) and depth < 4 and len(v) <= 100:
            for i, child in enumerate(v[:20]):
                if isinstance(child, (dict, list)):
                    walk(child, f"{path}.{i}", depth + 1)
        elif isinstance(v, str):
            maybe_file(v)
            if v.count("\n") >= 2 and ("," in v or "\t" in v or ";" in v) and len(v) < 2_000_000:
                sniff = v[:4000]
                delim = max([",", "\t", ";"], key=lambda d: sniff.count(d))
                if sniff.count(delim) >= len(sniff.splitlines()) - 1 and len(sniff.splitlines()) >= 3:
                    try:
                        reader = csv.reader(io.StringIO(v), delimiter=delim)
                        rows = list(reader)
                        if len(rows) >= 2 and len(rows[0]) >= 2 and len({len(r) for r in rows[:20]}) == 1:
                            info["candidate_tables"].append({
                                "path": path, "kind": "csv_text", "n_rows": len(rows) - 1,
                                "n_cols": len(rows[0]), "columns": rows[0],
                                "sample_rows": rows[1:3]
                            })
                    except Exception:
                        pass
        if isinstance(v, str):
            low_key = path.split(".")[-1].lower()
            if any(t in low_key for t in ("contract", "requirement", "expected", "schema", "question", "prompt", "instruction", "rubric")):
                info.setdefault("instruction_like_fields", []).append({"path": path, "chars": len(v),
                                                                      "preview": v[:4000]})
    walk(case, "", 0)
    # de-dup
    seen_tables: set[str] = set()
    unique_tables = []
    for t in info["candidate_tables"]:
        if t["path"] not in seen_tables:
            seen_tables.add(t["path"])
            unique_tables.append(t)
    info["candidate_tables"] = unique_tables
    seen_files: set[str] = set()
    unique_files = []
    for f in info["candidate_files"]:
        if f["path"] not in seen_files:
            seen_files.add(f["path"])
            unique_files.append(f)
    info["candidate_files"] = unique_files
    if not info["candidate_tables"]:
        info["notes"].append("No inline tabular candidate was auto-detected. Read the case keys/text and any candidate_files directly; source may be a nested JSON string or SQLite database.")
    return info


def _read_csv_table(text: str, delimiter: str | None = None) -> tuple[list[str], list[dict[str, Any]], str]:
    if delimiter is None:
        sample = "\n".join(text.splitlines()[:30])
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    allrows = list(reader)
    if not allrows:
        raise SourceError("CSV text is empty")
    header = _normalize_columns(allrows[0])
    if len(header) < 1:
        raise SourceError("CSV header has no columns")
    rows: list[dict[str, Any]] = []
    for raw in allrows[1:]:
        if not raw or all(x == "" for x in raw):
            continue
        if len(raw) < len(header):
            raw = raw + [None] * (len(header) - len(raw))
        if len(raw) > len(header):
            raise SourceError(f"CSV row has {len(raw)} fields but header has {len(header)}")
        rows.append({h: (v if v != "" else None) for h, v in zip(header, raw)})
    return header, rows, delimiter


def _sqlite_quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def load_source(case: dict[str, Any], case_path: str | Path, spec: dict[str, Any]) -> dict[str, Any]:
    base = Path(case_path).resolve().parent
    spec = spec or {}
    typ = str(spec.get("type", spec.get("kind", "case_json"))).lower()
    warnings: list[str] = []
    if typ in {"case_json", "json", "inline", "json_pointer"}:
        if "rows" in spec and "columns" in spec:
            cols = _normalize_columns(spec["columns"])
            raw_rows = spec["rows"]
            if raw_rows and isinstance(raw_rows[0], dict):
                rows = [{c: r.get(c) for c in cols} for r in raw_rows]
            else:
                rows = [{c: (list(r)[i] if i < len(r) else None) for i, c in enumerate(cols)} for r in raw_rows]
            return {"columns": cols, "rows": rows, "warnings": warnings,
                    "provenance": {"type": "inline", "case_sha256": sha256_bytes(Path(case_path).read_bytes()),
                                   "row_number_base": 1}}
        path = spec.get("path")
        if path is None or path == "":
            raise SourceError("case_json source needs a 'path' to a tabular candidate from inspect output")
        value = resolve_path(case, path)
        got = _coerce_table(value)
        if got is None:
            raise SourceError(f"value at {path!r} is not an unambiguous table; inspect its keys or use CSV/SQLite source")
        cols, rows = got
        return {"columns": cols, "rows": rows, "warnings": warnings,
                "provenance": {"type": "case_json", "json_path": path,
                               "case_file": str(Path(case_path).resolve()),
                               "case_sha256": sha256_bytes(Path(case_path).read_bytes()),
                               "row_number_base": 1}}
    if typ in {"csv_text", "text", "tsv_text"}:
        text = str(spec.get("text", ""))
        cols, rows, delim = _read_csv_table(text, spec.get("delimiter", "\t" if typ == "tsv_text" else None))
        return {"columns": cols, "rows": rows, "warnings": warnings,
                "provenance": {"type": "csv_text", "delimiter": delim, "row_number_base": 1}}
    if typ in {"file", "csv", "tsv", "json_file"}:
        rel = spec.get("path")
        if not rel:
            raise SourceError("file source needs path (relative to case.json directory recommended)")
        fp = Path(rel)
        if not fp.is_absolute():
            fp = base / fp
        if not fp.exists():
            raise SourceError(f"source file not found: {fp}")
        raw = fp.read_bytes()
        prov = {"type": "file", "path": str(fp), "sha256": sha256_bytes(raw), "bytes": len(raw),
                "row_number_base": 1, "encoding": None, "delimiter": None}
        suffix = fp.suffix.lower()
        if suffix in {".sqlite", ".sqlite3", ".db"}:
            return load_source(case, case_path, {"type": "sqlite", **{k: v for k, v in spec.items() if k != "type"}})
        if suffix == ".json":
            value = json.loads(decode_text_bytes(raw, spec.get("encoding", "auto"))[0])
            got = _coerce_table(value)
            if got is None:
                raise SourceError(f"JSON file {fp.name} is not a recognized table shape")
            cols, rows = got
            prov.update({"encoding": "json", "json_path": spec.get("json_path", "")})
            return {"columns": cols, "rows": rows, "warnings": warnings, "provenance": prov}
        text, used_encoding = decode_text_bytes(raw, spec.get("encoding", "auto"))
        cols, rows, delim = _read_csv_table(text, spec.get("delimiter"))
        prov.update({"encoding": used_encoding, "delimiter": delim})
        return {"columns": cols, "rows": rows, "warnings": warnings, "provenance": prov}
    if typ in {"sqlite", "sqlite3", "db"}:
        rel = spec.get("path")
        if not rel:
            raise SourceError("sqlite source needs path")
        fp = Path(rel)
        if not fp.is_absolute():
            fp = base / fp
        if not fp.exists():
            raise SourceError(f"SQLite database not found: {fp}")
        raw = fp.read_bytes()
        con = sqlite3.connect(fp.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            con.execute("PRAGMA query_only = ON")
            con.row_factory = sqlite3.Row
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            table = spec.get("table")
            sql = spec.get("sql")
            if sql:
                sql_text = str(sql).strip().rstrip(";")
                first = sql_text.lstrip().split(None, 1)[0].upper() if sql_text.strip() else ""
                if not (first == "SELECT" or first == "WITH" or first == "PRAGMA"):
                    raise SourceError("only read-only SELECT/WITH query is allowed")
                cur = con.execute(sql_text)
            else:
                if not table:
                    if len(tables) == 1:
                        table = tables[0]
                    else:
                        raise SourceError(f"multiple SQLite tables {tables}; specify table or sql; tables may include metadata, select the research data table explicitly")
                if table not in tables:
                    raise SourceError(f"SQLite table {table!r} not found; available: {tables}")
                sql_text = f"SELECT * FROM {_sqlite_quote(table)}"
                cur = con.execute(sql_text)
            cols = [d[0] for d in cur.description]
            raw_tuples = cur.fetchall()
            rows = [{c: rec[i] for i, c in enumerate(cols)} for rec in raw_tuples]
            schema = []
            for t in tables[:50]:
                try:
                    info = con.execute(f"PRAGMA table_info({_sqlite_quote(t)})").fetchall()
                    schema.append({"name": t, "columns": [{"name": x[1], "declared_type": x[2], "notnull": bool(x[3]),
                                                             "pk": bool(x[5])} for x in info]})
                except Exception:
                    pass
            # Record SQLite storage classes without coercing them in the raw snapshot.
            storage_audit: dict[str, dict[str, int]] = {}
            try:
                if not spec.get("sql") and table:
                    for c in cols:
                        rows_t = con.execute(f"SELECT typeof({_sqlite_quote(c)}) AS storage_class, COUNT(*) AS n FROM {_sqlite_quote(table)} GROUP BY typeof({_sqlite_quote(c)})").fetchall()
                        storage_audit[c] = {str(x[0]): int(x[1]) for x in rows_t}
                else:
                    wrapped = sql_text
                    for c in cols:
                        try:
                            rows_t = con.execute(f"SELECT typeof({_sqlite_quote(c)}) AS storage_class, COUNT(*) AS n FROM ({wrapped}) GROUP BY typeof({_sqlite_quote(c)})").fetchall()
                            storage_audit[c] = {str(x[0]): int(x[1]) for x in rows_t}
                        except Exception:
                            pass
            except Exception:
                storage_audit = {}
            prov = {"type": "sqlite", "path": str(fp), "sha256": sha256_bytes(raw), "bytes": len(raw),
                    "sqlite_version": sqlite3.sqlite_version, "query": sql_text,
                    "tables_available": tables, "table": table, "schema": schema,
                    "storage_class_audit": storage_audit, "read_only": True, "row_number_base": 1}
            return {"columns": cols, "rows": rows, "warnings": warnings, "provenance": prov}
        finally:
            con.close()
    if typ == "sqlite_base64":
        raise SourceError("sqlite_base64 is not accepted directly; decode the database to a runtime file under the work directory, then use type sqlite with its path")
    raise SourceError(f"unknown source type {typ!r}")


def raw_table_sha256(columns: list[str], rows: list[dict[str, Any]]) -> str:
    payload = {"columns": columns, "rows": [[r.get(c) for c in columns] for r in rows]}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=json_default)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_jsonl(path: str | Path, rows: list[Any]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(sanitize_json(row), ensure_ascii=False, separators=(",", ":"), default=json_default) + "\n")
