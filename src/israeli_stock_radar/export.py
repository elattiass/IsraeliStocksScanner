"""Export helpers for Streamlit downloads."""

from __future__ import annotations

from io import BytesIO

import pandas as pd


def to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8-sig")


def to_excel_bytes(frame: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False, sheet_name="radar")
        worksheet = writer.sheets["radar"]
        for column_cells in worksheet.columns:
            values = [str(cell.value) if cell.value is not None else "" for cell in column_cells]
            width = min(max(len(value) for value in values) + 2, 60)
            worksheet.column_dimensions[column_cells[0].column_letter].width = width
    return output.getvalue()
