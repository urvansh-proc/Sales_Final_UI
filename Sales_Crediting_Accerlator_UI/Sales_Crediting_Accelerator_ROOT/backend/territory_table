"""Territory summary drawn like the Excel report: product groups across the top, three figures under each."""

from html import escape

import pandas as pd

from backend.summaries import territory_groups

MAX_ROWS = 5_000


def _number(value) -> str:
    return "-" if pd.isna(value) else f"{value:,.0f}"


def territory_table_html(table: pd.DataFrame, first_column: str = "Territory") -> str | None:
    """HTML of the grouped table, or None when `table` is not a product-grouped territory summary."""
    groups = territory_groups(table)
    if not groups:
        return None
    key = table.columns[0]
    top = "".join(f'<th colspan="{len(cols)}" class="g gs">{escape(str(name))}</th>' for name, cols in groups)
    sub = "".join(f'<th class="m{" gs" if i == 0 else ""}">{escape(metric)}</th>'
                  for _, cols in groups for i, (_, metric) in enumerate(cols))
    head = (f'<thead><tr><th rowspan="2" class="t">{escape(first_column)}</th>{top}</tr><tr>{sub}</tr></thead>')
    value_cols = [c for _, cols in groups for c, _ in cols]
    starts = {cols[0][0] for _, cols in groups}          # first column of each product group
    rows = []
    for record in table.head(MAX_ROWS).itertuples(index=False):
        values = dict(zip(table.columns, record))
        cells = "".join(f'<td class="n{" gs" if c in starts else ""}">{_number(values[c])}</td>' for c in value_cols)
        rows.append(f'<tr><td class="t">{escape(str(values[key]))}</td>{cells}</tr>')
    return f'<div class="sc-gtable"><table>{head}<tbody>{"".join(rows)}</tbody></table></div>'
