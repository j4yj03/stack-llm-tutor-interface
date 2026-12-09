#!/usr/bin/env python3
"""
Extract values from the Übersicht sheet (no formulas, just computed values)
to a new summary Excel file.

Usage:
    python extract_summary.py <workbook.xlsx> [-o output.xlsx]

Example:
    python extract_summary.py ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx
"""

import argparse
import sys
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl import Workbook


def extract_overview_values(workbook_path, output_path=None):
    """
    Extract values from the Übersicht sheet (no formulas, just computed values).
    
    Args:
        workbook_path: Path to the source Excel workbook
        output_path: Optional path for output file. If None, uses <original>_summary.xlsx
    
    Returns:
        dict: Information about the extraction
    """
    workbook_path = Path(workbook_path)
    if not workbook_path.exists():
        raise FileNotFoundError(f"Workbook not found: {workbook_path}")
    
    if output_path is None:
        output_path = workbook_path.with_name(workbook_path.stem + "_summary.xlsx")
    else:
        output_path = Path(output_path)
    
    # Load with data_only=True to get computed values, not formulas
    wb = openpyxl.load_workbook(workbook_path, data_only=True)
    
    if "Übersicht" not in wb.sheetnames:
        raise ValueError("Workbook does not contain an 'Übersicht' sheet")
    
    ws_source = wb["Übersicht"]
    
    # Create new workbook
    wb_new = Workbook()
    ws_new = wb_new.active
    ws_new.title = "Übersicht"
    
    # Copy all values from source
    for row in ws_source.iter_rows():
        for cell in row:
            new_cell = ws_new.cell(row=cell.row, column=cell.column, value=cell.value)
            # Copy basic formatting
            if cell.has_style:
                new_cell.font = copy(cell.font)
                new_cell.alignment = copy(cell.alignment)
                new_cell.fill = copy(cell.fill)
                new_cell.border = copy(cell.border)
    
    # Copy column widths
    for col_letter, dim in ws_source.column_dimensions.items():
        ws_new.column_dimensions[col_letter].width = dim.width
    
    # Save
    wb_new.save(output_path)
    
    return {
        "success": True,
        "source": str(workbook_path),
        "output": str(output_path),
        "rows": ws_source.max_row,
        "columns": ws_source.max_column,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Extract values from Übersicht sheet (no formulas) to a new summary file"
    )
    parser.add_argument(
        "workbook",
        help="Path to the source Excel workbook (e.g., real_klausur_erstantworten.xlsx)"
    )
    parser.add_argument(
        "-o", "--output",
        help="Output path (default: <workbook>_summary.xlsx)"
    )
    
    args = parser.parse_args()
    
    try:
        result = extract_overview_values(args.workbook, args.output)
        print(f"✓ Extracted Übersicht sheet successfully")
        print(f"  Source: {result['source']}")
        print(f"  Output: {result['output']}")
        print(f"  Rows: {result['rows']}, Columns: {result['columns']}")
        return 0
    except Exception as e:
        print(f"✗ Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
