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
        "territory": mapped("ztt", "Territory Name") or pick("territory", prefer=("name", "code")),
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


def _hcp_table(df: pd.DataFrame, mapping, names, total_label: str, reason_col: str | None = None, trx_col: str | None = None,
               territory_col: str | None = None, nrx_col: str | None = None, nrx_label: str = "Total NRx"):
    """
    Shared by the HCP summary and the excluded HCP summary: HCP ID, HCP Name, Product Name [, Territory Name]
    [, reason], total TRX [, total NRX when `nrx_col` is given].
    """
    npi = find_npi_column(df, mapping)
    product = detect_columns(df, mapping)["product"]
    trx = trx_col or find_trx_column(df, mapping)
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
    aggs[total_label] = (trx, "sum")
    if nrx_col:
        aggs[nrx_label] = (nrx_col, "sum")

    keys = [npi, product] + ([territory_col] if territory_col else []) + ([reason_col] if reason_col else [])
    out = work.groupby(keys, dropna=False).agg(**aggs).reset_index()
    if not has_name and names:
        out["HCP Name"] = out[npi].astype(str).str.replace(r"\.0$", "", regex=True).map(names).fillna("")
        has_name = True
    rename = {npi: "HCP ID", product: "Product Name"}
    if territory_col:
        rename[territory_col] = "Territory Name"
    if reason_col:
        rename[reason_col] = "Exclusion Reason"
    out = out.rename(columns=rename)
    if reason_col:
        out["Exclusion Reason"] = out["Exclusion Reason"].fillna("(not specified)")
    order = (["HCP ID"] + (["HCP Name"] if has_name else []) + ["Product Name"]
             + (["Territory Name"] if territory_col else [])
             + (["Exclusion Reason"] if reason_col else []) + [total_label] + ([nrx_label] if nrx_col else []))
    return out[order].sort_values(total_label, ascending=False).reset_index(drop=True)


def credited_columns(df: pd.DataFrame, measure: str = "trx"):
    """(open column, closed column) of a measure ('trx' or 'nrx') in the output, or None when it does not have both."""
    key = measure.lower()
    open_x = _find_first(df, (f"open{key}",))
    closed_x = _find_first(df, (f"closed{key}",))
    return (open_x, closed_x) if open_x and closed_x else None


def allocated_trx(df: pd.DataFrame, measure: str = "trx"):
    """
    open + closed of every row (sales after the territory rule) for a measure ('trx' or 'nrx'), or None without
    both columns. For NRX an output that only has a plain NRX column is used as it is.
    """
    cols = credited_columns(df, measure)
    if cols:
        return pd.to_numeric(df[cols[0]], errors="coerce").fillna(0) + pd.to_numeric(df[cols[1]], errors="coerce").fillna(0)
    if measure.lower() != "trx":
        plain = _find_first(df, (measure.lower(),))
        if plain:
            return pd.to_numeric(df[plain], errors="coerce").fillna(0)
    return None


def eligible_mask(df: pd.DataFrame) -> pd.Series:
    """True for rows whose eligibility_status is 'Eligible' (all rows when the output has no such column)."""
    status = _find_first(df, ("eligibilitystatus",))
    if not status:
        return pd.Series(True, index=df.index)
    return df[status].astype("string").str.strip().str.lower().eq("eligible").fillna(False)


def credited_trx(df: pd.DataFrame, measure: str = "trx"):
    """Credited TRX (or NRX) of every row = open + closed of the Eligible rows (0 for the others); None without both columns."""
    allocated = allocated_trx(df, measure)
    if allocated is None:
        return None
    return allocated.where(eligible_mask(df), 0)


def find_credit_status_column(df: pd.DataFrame):
    """The credit status column of the output (credit_status, else eligibility_status), or None."""
    return _find_first(df, ("creditstatus", "eligibilitystatus"))


def measure_totals(df: pd.DataFrame, measure: str, period=None):
    """
    {"total", "filtered", "credits"} of one measure ('trx' or 'nrx') over the whole output, or None when the
    output has no column for it. "filtered" is None when the output has no eligibility status column.
      total = every row, filtered = the 'Not Credit' rows inside the quarter, credits = the 'Eligible' rows
    """
    total = allocated_trx(df, measure)
    if total is None:
        return None
    rows = _not_credit_rows(df, period)
    return {
        "total": total.sum(),
        "filtered": None if rows is None else total[df.index.isin(rows.index)].sum(),
        "credits": credited_trx(df, measure).sum(),
    }


def hcp_summary(df: pd.DataFrame, mapping: dict | None = None, names: dict | None = None, territory_names: dict | None = None):
    """
    HCP summary: HCP ID (NPI), HCP Name (first and last name combined), Product Name, Territory Name,
    Total TRX and Total NRX (when the output has open / closed NRX). The name comes from the output's first / last
    name columns; when it has none, from `names` ({NPI: name}, read from the PLPD file). HCP Name is left out
    when neither source has names.

    Total TRX / NRX is the credited TRX / NRX (Eligible rows) of the HCP and product in that territory: the open
    figure goes to the open territory and the closed figure to the closed territory, so an HCP whose credit is
    split has one row per territory. Without open / closed columns and territory columns the summary has no territory.
    `territory_names` is an optional {code: name} lookup for output that still holds territory codes.
    """
    columns = credited_columns(df)
    nrx_columns = credited_columns(df, "nrx")
    open_t, closed_t = find_territory_columns(df)
    if columns and open_t and closed_t:
        eligible = df[eligible_mask(df)]
        pieces = []
        for i, terr in enumerate((open_t, closed_t)):
            part = eligible.assign(__terr=_code_text(eligible[terr]),
                                   __credited_trx=pd.to_numeric(eligible[columns[i]], errors="coerce").fillna(0))
            if nrx_columns:
                part["__credited_nrx"] = pd.to_numeric(eligible[nrx_columns[i]], errors="coerce").fillna(0)
                holds = (part["__credited_trx"] != 0) | (part["__credited_nrx"] != 0)
            else:
                holds = part["__credited_trx"] != 0
            pieces.append(part[holds])                 # this side holds none of the row's TRX / NRX
        long = pd.concat(pieces, ignore_index=True)
        if territory_names:
            mapped = long["__terr"].map(territory_names)
            long["__terr"] = mapped.where(mapped.notna() & mapped.astype("string").str.strip().ne(""), long["__terr"])
        long["__terr"] = long["__terr"].astype("string").str.strip().replace("", pd.NA).fillna("(no territory)")
        return _hcp_table(long, mapping, names, "Total TRx", trx_col="__credited_trx", territory_col="__terr",
                          nrx_col="__credited_nrx" if nrx_columns else None)

    credited = credited_trx(df)
    if credited is not None:                      # Total TRX = open TRX + closed TRX of the rows
        credited_nrx = credited_trx(df, "nrx")
        work = df.assign(__credited_trx=credited)
        if credited_nrx is not None:
            work["__credited_nrx"] = credited_nrx
        return _hcp_table(work, mapping, names, "Total TRx", trx_col="__credited_trx",
                          nrx_col="__credited_nrx" if credited_nrx is not None else None)
    return _hcp_table(df, mapping, names, "Total TRx")


def quarter_bounds(year, quarter):
    """(first day, day after the last day) of a calendar quarter, or None when year / quarter are not valid."""
    try:
        q = int(str(quarter).upper().lstrip("Q"))
        start = pd.Timestamp(int(year), 3 * (q - 1) + 1, 1)
        if not 1 <= q <= 4:
            return None
        return start, start + pd.offsets.QuarterEnd(0) + pd.Timedelta(days=1)
    except (TypeError, ValueError):
        return None


def _not_credit_rows(df: pd.DataFrame, period=None):
    """Rows with eligibility_status = 'Not Credit' (inside the quarter when `period` is given), or None without that column."""
    status = _find_first(df, ("eligibilitystatus",))
    if not status:
        return None
    rows = df[df[status].astype("string").str.strip().str.lower() == "not credit"]

    # Sales belong to the quarter of their prescription date. Output saved before this change only has Week.
    week = _find_first(df, ("prescriptiondate", "rxdate", "week", "weekdate"))
    if period and week is not None and len(rows):
        try:   # each value is parsed on its own, so mixed date styles still work
            dates = pd.to_datetime(rows[week], errors="coerce", format="mixed")
        except (TypeError, ValueError):
            dates = pd.to_datetime(rows[week], errors="coerce")
        if dates.notna().any():
            rows = rows[(dates >= period[0]) & (dates < period[1])]
    return rows


def excluded_hcp_summary(df: pd.DataFrame, mapping: dict | None = None, names: dict | None = None, period=None):
    """
    HCPs whose sales were excluded by the inclusion / exclusion parameters (Specialty, Distribution):
    the rows with eligibility_status = 'Not Credit', at HCP and product level, with the exclusion reason
    (when the output has an exclusion_reason column) and the excluded TRX. `period` = quarter_bounds(...)
    keeps only the rows inside the crediting quarter, so sales outside it are not counted as excluded.
    Returns None when the output has no eligibility status column (or no HCP / product / TRX column).
    """
    rows = _not_credit_rows(df, period)
    if rows is None:
        return None

    allocated = allocated_trx(rows)
    if allocated is not None:                         # excluded TRX = open TRX + closed TRX of the Not Credit rows
        return _hcp_table(rows.assign(__allocated_trx=allocated), mapping, names, "Excluded TRx",
                          _find_first(df, ("exclusionreason",)), trx_col="__allocated_trx")
    return _hcp_table(rows, mapping, names, "Excluded TRx", _find_first(df, ("exclusionreason",)))


def metric_names(label: str) -> list:
    """Names of the three figures of a measure: ["Total TRx", "Filtered TRx", "Total Credits (TRx)"]."""
    label = {"TRX": "TRx", "NRX": "NRx"}.get(label, label)          # how the measure is written on screen
    return [f"Total {label}", f"Filtered {label}", f"Total Credits ({label})"]


def product_kpis(df: pd.DataFrame, mapping: dict | None = None, period=None):
    """
    One row per product with three figures for TRX and, when the output has NRX, three for NRX
    (open + closed of each):
      Total TRX / NRX    = every row
      Filtered TRX / NRX = the 'Not Credit' rows inside the quarter (same rows as the Excluded HCP summary)
      Total Credits      = the 'Eligible' rows
    A figure the output cannot give (no eligibility status column) is left empty. None without a product column.
    """
    product = detect_columns(df, mapping)["product"]
    if not product:
        return None
    rows = _not_credit_rows(df, period)

    out = None
    for measure in ("trx", "nrx"):
        sales = allocated_trx(df, measure)
        if sales is None and measure == "trx":         # output without open / closed TRX: plain TRX
            trx = find_trx_column(df, mapping)
            if not trx:
                return None
            sales = pd.to_numeric(df[trx], errors="coerce").fillna(0)
        if sales is None:                              # no NRX in this output
            continue

        work = pd.DataFrame({"p": df[product], "sales": sales})
        if rows is None:
            work["filtered"] = float("nan")
        else:
            work["filtered"] = sales.where(df.index.isin(rows.index), 0)
        credited = credited_trx(df, measure)
        if credited is not None:
            work["credits"] = credited
        elif rows is not None:
            work["credits"] = work["sales"] - work["filtered"]
        else:
            work["credits"] = float("nan")

        part = work.groupby("p", dropna=False)[["sales", "filtered", "credits"]].sum(min_count=1).reset_index()
        part.columns = ["Product Name", *metric_names(measure.upper())]
        for c in part.columns[1:]:
            part[c] = part[c].round(2)
        out = part if out is None else out.merge(part, on="Product Name", how="left")
    if out is None:
        return None
    return out.sort_values("Total TRx", ascending=False).reset_index(drop=True)


def product_summary(df: pd.DataFrame, mapping: dict | None = None):
    """
    Total TRX by product = open TRX + closed TRX of the product's rows (the credited TRX).
    If the output has no open / closed TRX columns, the plain TRX column is totalled instead.
    """
    d = detect_columns(df, mapping)
    if not d["product"]:
        return None
    credited = credited_trx(df)
    if credited is not None:                      # Total TRX = open TRX + closed TRX of the product's rows
        out = credited.groupby(df[d["product"]], dropna=False).sum().rename("Total TRx").reset_index()
        out["Total TRx"] = out["Total TRx"].round(2)
        return out.sort_values("Total TRx", ascending=False).reset_index(drop=True)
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


TERRITORY_METRICS = metric_names("TRX") + metric_names("NRX")
TERRITORY_SEP = " - "          # wide column names look like "Dermacline - Total TRX"


def territory_summary(df: pd.DataFrame, mapping: dict | None = None, names: dict | None = None, period=None):
    """
    Territory summary: one row per territory name; for every product the three TRX figures
    ("<product> - Total TRX", "<product> - Filtered TRX", "<product> - Total Credits (TRX)") and, when the
    output has open / closed NRX, the same three for NRX.

    The open figure is credited to the open territory and the closed figure to the closed territory,
    so a territory gets the open TRX of the rows where it is the open territory plus the closed
    TRX of the rows where it is the closed territory. Same definitions as the product cards:
      Total      = every row
      Filtered   = the 'Not Credit' rows inside the quarter (`period` = quarter_bounds(...))
      Credits    = the 'Eligible' rows
    Filtered is left empty when the output has no eligibility status column.
    The ZTT "Territory Name" column is the territory identifier; `names` is an optional
    {code: name} lookup for output that still holds codes.
    """
    open_t, closed_t = find_territory_columns(df)
    measures = []                                   # [(label, [(territory column, figure column), ...])]
    for key in ("trx", "nrx"):
        cols = credited_columns(df, key)
        if not cols:
            continue
        sides = [(t, x) for t, x in ((open_t, cols[0]), (closed_t, cols[1])) if t and x]
        if sides:
            measures.append((key.upper(), sides))

    if not measures or measures[0][0] != "TRX":     # an output without open / closed columns: group by any territory column
        d = detect_columns(df, mapping)
        return None if not d["territory"] else _summary(df, d["territory"], d["measures"])

    def by_territory(rows: pd.DataFrame, sides: list) -> pd.Series:
        """Open figure by open territory + closed figure by closed territory, for the given rows."""
        parts = [rows.groupby(_code_text(rows[t]))[x].sum() for t, x in sides]
        return pd.concat(parts, axis=1).fillna(0).sum(axis=1)

    has_status = _not_credit_rows(df, period) is not None
    wanted = [name for label, _ in measures for name in metric_names(label)]

    def figures(sub: pd.DataFrame) -> pd.DataFrame:
        parts = []
        for label, sides in measures:
            total, filtered, credits = metric_names(label)
            parts.append(by_territory(sub, sides).rename(total))
            if has_status:
                parts.append(by_territory(_not_credit_rows(sub, period), sides).rename(filtered))
            parts.append(by_territory(sub[eligible_mask(sub)], sides).rename(credits))
        res = pd.concat(parts, axis=1)
        for name in wanted:
            if name not in res.columns:             # no eligibility status column: Filtered is empty
                res[name] = float("nan")
        return res[wanted]

    product = detect_columns(df, mapping)["product"]
    if product:
        products = sorted(df[product].dropna().unique(), key=str)
        groups = [(str(p), df[df[product] == p]) for p in products]
    else:
        groups = [("All products", df)]

    frames = []
    for label, sub in groups:
        res = figures(sub)
        res.columns = [f"{label}{TERRITORY_SEP}{m}" for m in wanted]
        frames.append(res)
    wide = pd.concat(frames, axis=1)
    for c in wide.columns:             # a territory with no rows for a product has 0, not blank
        if has_status or (TERRITORY_SEP + "Filtered ") not in c:
            wide[c] = wide[c].fillna(0)
    wide.index.name = "Territory Code"
    out = wide.reset_index()
    value_cols = list(wide.columns)

    if names:                          # optional {code: name} lookup (older runs that hold territory codes)
        name = out["Territory Code"].map(names)
        out["Territory Code"] = name.where(name.notna() & name.astype(str).str.strip().ne(""), out["Territory Code"])
    out = out.rename(columns={"Territory Code": "Territory Name"})
    out["Territory Name"] = out["Territory Name"].astype(str).str.strip()
    out = out.groupby("Territory Name", as_index=False)[value_cols].sum(min_count=1)   # same name = one row
    for c in value_cols:
        out[c] = out[c].round(2)
    credit_cols = [c for c in value_cols if c.endswith("Total Credits (TRx)")]
    order = out[credit_cols].sum(axis=1).sort_values(ascending=False).index
    return out.loc[order].reset_index(drop=True)


def territory_groups(table: pd.DataFrame) -> list:
    """[(product, [(column, metric), ...])] of a territory summary, or [] when it is not in that layout."""
    groups = {}
    for c in table.columns[1:]:
        for m in TERRITORY_METRICS:
            suffix = TERRITORY_SEP + m
            if str(c).endswith(suffix):
                groups.setdefault(str(c)[: -len(suffix)], []).append((c, m))
                break
        else:
            return []
    return list(groups.items())


def run_checks(output, config, files, mapping, required_files, required_columns, last_run,
               profile=None, freshness=None):
    """List of {status: pass|review|fail|info, title, detail}."""
    checks = []

    def add(status, title, detail):
        checks.append({"status": status, "title": title, "detail": detail})

    # Run status
    if last_run is None:
        add("info", "Latest job run", "No run information yet.")
    elif last_run["running"]:
        add("review", "Latest job run", "A run is still going.")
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
        "Every required column is mapped." if not unmapped else "Still unmapped in: " + ", ".join(unmapped))

    if config.get("territory_rule") == "AND":     # the split is only chosen for split crediting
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
        add("info", "Period in data", "Couldn't check period coverage because the PLPD dates aren't available.")

    # Output
    if output is None:
        add("fail", "Output available", "No output found in output/latest/ yet.")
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
