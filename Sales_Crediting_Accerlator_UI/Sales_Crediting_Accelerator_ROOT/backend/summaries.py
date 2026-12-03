"""National / territory summaries and QC checks built from the job output."""

import re

import pandas as pd

_SKIP_WORDS = ("zip", "code", "npi", "flag", "week", "year", "quarter", "month", "date", "split", "rank")


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def detect_columns(df: pd.DataFrame, mapping: dict | None = None) -> dict:
    """
    Product / territory / measure columns of the output. The columns the user
    mapped (PLPD product name, ZTT territory code) are used when the output
    has them; otherwise the output's column names are searched.
    """
    mapping = mapping or {}
    cols = list(df.columns)
    norm = {c: _norm(c) for c in cols}

    def mapped(fid, required):
        name = mapping.get(fid, {}).get(required)
        return name if name in df.columns else None

    def pick(word, prefer=()):
        hits = [c for c in cols if word in norm[c]]
        for p in prefer:
            for c in hits:
                if p in norm[c]:
                    return c
        return hits[0] if hits else None

    measures = [
        c for c in cols
        if pd.api.types.is_numeric_dtype(df[c])
        and not any(w in norm[c] for w in _SKIP_WORDS)
        and not norm[c].endswith("id")
    ]
    return {
        "product": mapped("plpd", "Product Name") or pick("product", prefer=("name",)),
        "territory": mapped("ztt", "Territory Code") or pick("territory", prefer=("name", "code")),
        "measures": measures[:6],
    }


def _summary(df: pd.DataFrame, key: str, measures: list) -> pd.DataFrame:
    out = df.groupby(key, dropna=False).agg(**{"Rows": (key, "size")}, **{m: (m, "sum") for m in measures})
    out = out.reset_index().sort_values(measures[0] if measures else "Rows", ascending=False)
    return out


def find_npi_column(df: pd.DataFrame, mapping: dict | None = None):
    """The NPI column of the output: the mapped PLPD NPI column if present, else a column named like it."""
    mapped = ((mapping or {}).get("plpd") or {}).get("NPI ID")
    if mapped in df.columns:
        return mapped
    norm = {c: _norm(c) for c in df.columns}
    for wanted in ("npi", "npiid", "npinumber", "hcpid", "hcp"):
        for c, n in norm.items():
            if n == wanted:
                return c
    for c, n in norm.items():
        if "npi" in n:
            return c
    return None


def _as_text(series: pd.Series) -> pd.Series:
    """NPI values as plain text, so they are not shown as 1,851,978,522 or 1851978522.0."""
    if pd.api.types.is_numeric_dtype(series):
        try:
            series = series.astype("Int64")
        except (TypeError, ValueError):
            pass
    text = series.astype("string").fillna("").str.strip().astype(str)
    return text.replace("", "(blank)")


def find_trx_column(df: pd.DataFrame, mapping: dict | None = None):
    """The total TRX column of the output (not the open / closed parts)."""
    def numeric(c):
        return c in df.columns and pd.api.types.is_numeric_dtype(df[c])

    mapped = ((mapping or {}).get("plpd") or {}).get("TRX")
    if numeric(mapped):
        return mapped
    for c in df.columns:
        if _norm(c) == "trx" and numeric(c):
            return c
    for c in df.columns:
        n = _norm(c)
        if n.endswith("trx") and not n.startswith(("open", "closed")) and numeric(c):
            return c
    return None


def _find_name_column(df: pd.DataFrame, word: str):
    """The 'first' or 'last' name column of the output (npi_first_name, LastName, fname ...)."""
    norm = {c: _norm(c) for c in df.columns}
    for c, n in norm.items():
        if f"{word}name" in n or f"{word}nm" in n:
            return c
    short = f"{word[0]}name"
    for c, n in norm.items():
        if n == short or n.endswith(short):
            return c
    return None


def hcp_summary(df: pd.DataFrame, mapping: dict | None = None):
    """
    HCP summary at HCP and product level: HCP ID (NPI), HCP Name (first and last name
    combined), Product Name and Total TRX. HCP Name is left out when the output has
    neither a first nor a last name column.
    """
    npi = find_npi_column(df, mapping)
    product = detect_columns(df, mapping)["product"]
    trx = find_trx_column(df, mapping)
    if not (npi and product and trx) or npi == product:
        return None

    first = _find_name_column(df, "first")
    last = _find_name_column(df, "last")

    def _text(col):
        return df[col].astype("string").fillna("").str.strip()

    work = df.assign(**{npi: _as_text(df[npi])})
    parts = [_text(c) for c in (first, last) if c and c not in (npi, product)]
    has_name = bool(parts)
    if has_name:
        full = parts[0]
        for extra in parts[1:]:
            full = full + " " + extra
        work["__hcp_name"] = full.str.replace(r"\s+", " ", regex=True).str.strip()

    aggs = {}
    if has_name:
        aggs["HCP Name"] = ("__hcp_name", "first")
    aggs["Total TRX"] = (trx, "sum")

    out = work.groupby([npi, product], dropna=False).agg(**aggs).reset_index()
    out = out.rename(columns={npi: "HCP ID", product: "Product Name"})
    order = ["HCP ID"] + (["HCP Name"] if has_name else []) + ["Product Name", "Total TRX"]
    return out[order].sort_values("Total TRX", ascending=False).reset_index(drop=True)


def product_summary(df: pd.DataFrame, mapping: dict | None = None):
    """
    Total TRX by product. Territory columns hold codes, not amounts, so they are not added up,
    and the open / closed parts of TRX are left out.
    """
    d = detect_columns(df, mapping)
    if not d["product"]:
        return None
    measures = [m for m in d["measures"]
                if "terr" not in _norm(m) and not _norm(m).startswith(("open", "closed"))]
    if not measures:
        return _summary(df, d["product"], [])        # nothing to total: show the row count instead
    out = df.groupby(d["product"], dropna=False)[measures].sum().reset_index()
    return out.sort_values(measures[0], ascending=False).reset_index(drop=True)


def _find_first(df: pd.DataFrame, wanted: tuple):
    """The first column whose cleaned name is one of `wanted`."""
    for name in wanted:
        for c in df.columns:
            if _norm(c) == name:
                return c
    return None


def find_territory_columns(df: pd.DataFrame):
    """
    (open territory column, closed territory column) of the output. The pipeline takes the
    open territory from the Open Demographics ZIP and the closed territory from the
    Closed Demographics ZIP, both looked up in the ZTT file. Either can be None.
    """
    return (
        _find_first(df, ("openterr", "openterritory", "openterritorycode")),
        _find_first(df, ("closedterr", "closedterritory", "closedterritorycode")),
    )


def _code_text(series: pd.Series) -> pd.Series:
    """Territory codes as plain text (102046, not 102046.0); blanks stay blank."""
    if pd.api.types.is_numeric_dtype(series):
        try:
            series = series.astype("Int64")
        except (TypeError, ValueError):
            pass
    return series.astype("string").str.strip()


def territory_summary(df: pd.DataFrame, mapping: dict | None = None, names: dict | None = None):
    """
    Credited TRX by territory. The open TRX is credited to the open territory and the
    closed TRX to the closed territory, so each territory gets the open TRX of the rows
    where it is the open territory plus the closed TRX of the rows where it is the
    closed territory. `names` is {territory code: territory name} from the ZTT file.
    """
    open_t, closed_t = find_territory_columns(df)
    open_x = _find_first(df, ("opentrx",))
    closed_x = _find_first(df, ("closedtrx",))
    sides = [(t, x, label) for t, x, label in ((open_t, open_x, "Open TRX"), (closed_t, closed_x, "Closed TRX"))
             if t and x]

    if not sides:                      # an output without open / closed columns: group by any territory column
        d = detect_columns(df, mapping)
        return None if not d["territory"] else _summary(df, d["territory"], d["measures"])

    parts = [df.groupby(_code_text(df[t]))[x].sum().rename(label) for t, x, label in sides]
    out = pd.concat(parts, axis=1).fillna(0)
    out.index.name = "Territory Code"
    out = out.reset_index()

    labels = [label for _, _, label in sides]
    out["Credited TRX"] = out[labels].sum(axis=1)
    for c in labels + ["Credited TRX"]:
        out[c] = out[c].round(2)
    if names:
        out.insert(1, "Territory Name", out["Territory Code"].map(names).fillna(""))
    return out.sort_values("Credited TRX", ascending=False).reset_index(drop=True)


def run_checks(output, config, files, mapping, required_files, required_columns, last_run,
               profile=None, freshness=None):
    """List of {status: pass|review|fail|info, title, detail}."""
    checks = []

    def add(status, title, detail):
        checks.append({"status": status, "title": title, "detail": detail})

    # Run status
    if last_run is None:
        add("info", "Latest job run", "No run information available.")
    elif last_run["running"]:
        add("review", "Latest job run", "A run is still in progress.")
    elif "Success" in last_run["status"] or "succe" in last_run["status"].lower():
        add("pass", "Latest job run", f"Run {last_run['run_id']} finished successfully.")
    else:
        add("fail", "Latest job run", f"Run {last_run['run_id']} ended with: {last_run['status']}.")

    # Inputs
    missing = [f["display_name"] for f in required_files if not files.get(f["id"], {}).get("path")]
    add("pass" if not missing else "fail", "Input files",
        "All required files are uploaded." if not missing else "Missing: " + ", ".join(missing))

    unmapped = []
    for fid, spec in required_columns.items():
        m = mapping.get(fid, {})
        gaps = [c for c in spec["required_columns"] if not m.get(c)]
        if gaps:
            unmapped.append(f"{spec['display_name']} ({len(gaps)})")
    add("pass" if not unmapped else "fail", "Column mapping",
        "Every required column is mapped." if not unmapped else "Unmapped columns in: " + ", ".join(unmapped))

    if config.get("territory_rule") == "OR":      # the split is only chosen for double crediting
        total = int(config["open_split"]) + int(config["closed_split"])
        add("pass" if total == 100 else "fail", "Credit allocation",
            f"Open {config['open_split']}% + closed {config['closed_split']}% = {total}%.")
    else:
        add("info", "Credit allocation", "No open/closed split applies to the selected territory rule.")

    # Period against the uploaded data
    profile = profile or {}
    plpd_periods = (profile.get("plpd") or {}).get("periods")
    label = f"{config['year']}-{config['quarter']}"
    if plpd_periods:
        add("pass" if label in plpd_periods else "fail", "Period in data",
            f"PLPD contains data for {label}." if label in plpd_periods
            else f"PLPD has no data for {label}. It covers: {plpd_periods[0]} to {plpd_periods[-1]}.")
    else:
        add("info", "Period in data", "Period coverage could not be checked (PLPD dates not available).")

    # Output
    if output is None:
        add("fail", "Output available", "No output found in output/latest/.")
        return checks

    df = output["df"]
    add("pass" if len(df) else "fail", "Output available", f"{len(df):,} rows, {df.shape[1]} columns.")

    dupes = int(df.duplicated().sum())
    add("pass" if dupes == 0 else "review", "Duplicate rows",
        "No duplicate rows." if dupes == 0 else f"{dupes:,} fully duplicated rows found.")

    d = detect_columns(df, mapping)

    if freshness and freshness.get("stale") is not None:
        add("review" if freshness["stale"] else "pass", "Output is current", freshness["message"])

    # Scope: what the output contains versus the selected filters and the uploaded data
    for label, col, wanted, known in (
        ("Product", d["product"], config.get("products") or [], (profile.get("plpd") or {}).get("products")),
        ("Territory", d["territory"], config.get("territories") or [], (profile.get("ztt") or {}).get("territories")),
    ):
        if not col:
            continue
        present = {str(v).strip() for v in df[col].dropna().unique()}
        if wanted:
            outside = sorted(present - set(wanted))
            add("pass" if not outside else "review", f"{label} filter",
                f"Output only contains the {len(wanted)} selected {label.lower()}(s)." if not outside
                else f"{len(outside)} {label.lower()}(s) in the output were not selected: {', '.join(outside[:5])}.")
        elif known:
            unknown = sorted(present - set(known))
            add("pass" if not unknown else "review", f"{label} values vs uploaded data",
                f"All {len(present)} {label.lower()}(s) in the output exist in the uploaded data." if not unknown
                else f"{len(unknown)} {label.lower()}(s) in the output are not in the uploaded data: "
                     f"{', '.join(unknown[:5])}.")

    for label, col in (("Product", d["product"]), ("Territory", d["territory"])):
        if col:
            n = int(df[col].isna().sum())
            add("pass" if n == 0 else "review", f"{label} coverage",
                f"No blank values in '{col}'." if n == 0 else f"{n:,} rows have a blank '{col}'.")
        else:
            add("info", f"{label} coverage", f"No {label.lower()} column detected in the output.")

    neg = {m: int((df[m] < 0).sum()) for m in d["measures"] if (df[m] < 0).any()}
    add("pass" if not neg else "review", "Negative values",
        "No negative values in numeric columns." if not neg
        else "; ".join(f"'{k}': {v:,} rows" for k, v in neg.items()))

    plpd = files.get("plpd", {}).get("rows")
    if plpd:
        add("info", "Output vs PLPD rows", f"{len(df):,} output rows from {int(plpd):,} PLPD input rows.")
    return checks
