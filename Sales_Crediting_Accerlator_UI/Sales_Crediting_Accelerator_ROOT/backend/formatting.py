"""Readable column names for the tables shown in the app (npi_first_name -> NPI First Name)."""

import re

import pandas as pd

# Words that are always written in a fixed way.
_FIXED = {
    "npi": "NPI", "hcp": "HCP", "trx": "TRX", "nrx": "NRX", "id": "ID", "zip": "ZIP",
    "ztt": "ZTT", "plpd": "PLPD", "ndc": "NDC", "cot": "CoT", "qtr": "Qtr", "terr": "Territory",
}


def pretty_name(name) -> str:
    """'open_trx' / 'openTRX' / 'NPI-id' -> 'Open TRX' / 'Open TRX' / 'NPI ID'."""
    text = str(name).strip()
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)    # camelCase -> camel Case
    text = re.sub(r"[_\-.]+", " ", text)
    tokens = re.split(r"(\s+|/)", text)                      # keep "/" so Inclusion/Exclusion stays together
    out = []
    for token in tokens:
        if not token or token.isspace():
            out.append(" " if token else "")
        elif token == "/":
            out.append("/")
        else:
            low = token.lower()
            out.append(_FIXED.get(low) or (token if token.isupper() and len(token) > 1 else token.capitalize()))
    return re.sub(r"\s+", " ", "".join(out)).strip() or str(name)


def prettify(df: pd.DataFrame) -> pd.DataFrame:
    """Copy of df with readable column names (two columns that end up the same get (2), (3) ...)."""
    seen, names = {}, []
    for column in df.columns:
        label = pretty_name(column)
        seen[label] = seen.get(label, 0) + 1
        names.append(label if seen[label] == 1 else f"{label} ({seen[label]})")
    out = df.copy()
    out.columns = names
    return out


# ---- column order of the Row-level detail table --------------------------------
# Each entry lists the names a column may have in the job output (letters and digits only,
# lower case), so "Open_Specialty", "open specialty" and "OPEN_SPECIALITY" all match.
ROW_DETAIL_ORDER = [
    ("npi", "npiid"),
    ("creditstatus",),
    ("prescriberfirstname", "firstname", "npifirstname"),
    ("prescriberlastname", "lastname", "npilastname"),
    ("productid",),
    ("productname",),
    ("prescriptiondate",),
    ("week",),
    ("openspecialty", "openspeciality"),
    ("closedspecialty", "closedspeciality"),
    ("openzip",),
    ("closedzip",),
    ("openterr", "openterritory", "openterritorycode"),
    ("closedterr", "closedterritory", "closedterritorycode"),
    ("distributionchannelcodecot",),
    ("distributionfilemode",),
    ("distributionflag",),
    ("openspecapprovflag", "openspecapprovedflag"),
    ("closedspecapprovflag", "closedspecapprovedflag"),
    ("customerflag",),
    ("icdflag",),
    ("terrflag",),
    ("trx",),
    ("eligibilitystatus", "eligibility"),
    ("exclusionreason",),
    ("opentrx",),
    ("closedtrx",),
]


def reorder_columns(df: pd.DataFrame, order=ROW_DETAIL_ORDER) -> pd.DataFrame:
    """Columns in the wanted order. A column not in the list goes after the listed ones, in its old order."""
    def key(name):
        return re.sub(r"[^a-z0-9]", "", str(name).lower())

    by_key = {}
    for column in df.columns:
        by_key.setdefault(key(column), column)

    first, used = [], set()
    for aliases in order:
        for alias in aliases:
            column = by_key.get(alias)
            if column is not None and column not in used:
                first.append(column)
                used.add(column)
                break
    rest = [c for c in df.columns if c not in used]
    return df[first + rest]
