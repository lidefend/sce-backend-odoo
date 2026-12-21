"""Write the authorised analysis window as an Excel workbook."""

from base64 import b64encode
from io import BytesIO

from odoo import _
from odoo.tools.misc import xlsxwriter

from .native_analysis_metadata import dimension_label
from .native_analysis_query import AnalysisQueryError
from ..utils.contract_governance_list_surface import BOOLEAN_FIELD_LABELS

PIVOT_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _axis_header(item, fields, boolean_labels):
    try:
        return " / ".join(
            dimension_label(value, field, boolean_labels)
            for value, field in zip(item["values"], fields, strict=True)
        ) or _("Total")
    except ValueError as exc:
        raise AnalysisQueryError("ANALYSIS_FIELD_METADATA_INVALID", "分析字段缺少有效的原生显示声明", 422) from exc


def export_pivot_window(result, axes, title, *, search=None):
    search = search or {}
    supplied_labels = {**(search.get("ui_labels") or {}), **((search.get("custom") or {}).get("ui_labels") or {})}
    boolean_labels = dict(BOOLEAN_FIELD_LABELS)
    for key in boolean_labels:
        label = supplied_labels.get(key)
        if isinstance(label, str) and label.strip():
            boolean_labels[key] = label.strip()
    dimensions = {item["name"]: item for item in result["dimensions"]}
    measures = result["measures"]
    row_fields = [dimensions[name] for name in axes["row"]]
    column_fields = [dimensions[name] for name in axes["column"]]
    rows = result["pivotAxisEntries"]["row"]
    columns = result["pivotAxisEntries"]["column"]
    if 1 + (len(columns) + bool(column_fields)) * len(measures) > 16384:
        raise ValueError("Pivot window exceeds the worksheet column limit")
    cells = {(group["axisKeys"]["row"], group["axisKeys"]["column"]): group["measures"] for group in result["groups"]}
    margins = {
        side: {row["key"]: row["measures"] for row in items}
        for side, items in result["pivotMargins"].items()
    }
    grand_total = result["totals"]["measures"]
    scoped_to_branch = "pivotBranch" in result

    def values(entry):
        return [entry.get(item["name"]) for item in measures]

    output = BytesIO()
    with xlsxwriter.Workbook(output, {
        "in_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
    }) as book:
        sheet = book.add_worksheet("Pivot")
        bold = book.add_format({"bold": True})
        sheet.write_string(0, 0, title or _("Pivot"), bold)
        sheet.write_row(1, 0, [_("Record count"), result["totals"]["recordCount"],
                               _("Pivot branch window") if scoped_to_branch else _("Pivot window"),
                               _("Groups in window"), len(result["groups"])])
        if not row_fields and not column_fields:
            sheet.write_row(3, 0, [_("Total"), *[item["label"] for item in measures]], bold)
            sheet.write_row(4, 0, ["", *values(grand_total)])
        else:
            labels = [_axis_header(column, column_fields, boolean_labels) for column in columns]
            if column_fields:
                labels.append(_("Total"))
            sheet.write_row(3, 0, [_("Row group"), *[label for label in labels for _item in measures]], bold)
            sheet.write_row(4, 0, ["", *[item["label"] for _label in labels for item in measures]], bold)

            for index, row in enumerate(rows, start=5):
                line = [_axis_header(row, row_fields, boolean_labels)]
                for column in columns:
                    line.extend(values(cells.get((row["key"], column["key"]), {})))
                if column_fields:
                    line.extend(values(margins["row"].get(row["key"], {})))
                sheet.write_row(index, 0, line)

            if row_fields:
                footer = [_("Total")]
                for column in columns:
                    footer.extend(values(margins["column"].get(column["key"], {})))
                if column_fields:
                    footer.extend(values(grand_total))
                sheet.write_row(5 + len(rows), 0, footer, bold)
            sheet.freeze_panes(5, 1)
        sheet.set_column(0, 0, 28)
    return {
        "file_name": "pivot-branch.xlsx" if scoped_to_branch else "pivot.xlsx",
        "mime_type": PIVOT_XLSX_MIME,
        "content_b64": b64encode(output.getvalue()).decode("ascii"),
    }
