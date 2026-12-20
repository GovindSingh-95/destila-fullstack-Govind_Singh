"""
ETL: load the factory CSV extracts into the SQLite/Postgres database.

Designed to be run once on startup (or on demand). Every data problem we find
is logged visibly rather than silently dropped - see 02_DATA_NOTES.md in the
submission folder for the full catalogue.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Dict

import pandas as pd

from .database import engine

logger = logging.getLogger("destila.etl")

# Default data directory: sibling of the app package. Override with DATA_DIR env.
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[3] / "data"   # workspace root / data
DATA_DIR = Path(os.getenv("DATA_DIR", str(DEFAULT_DATA_DIR)))
TABLES_DIR = DATA_DIR / "tables"

# One row per source file: table name -> (csv file, date columns to parse)
SOURCE_FILES = {
    "sales_orders": ("sales_orders.csv", ["created_at", "due_date"]),
    "sales_order_lines": ("sales_order_lines.csv", []),
    "production_plan": ("production_plan.csv", ["build_date"]),
    "production_actuals": ("production_actuals.csv", ["build_date"]),
    "products": ("products.csv", []),
    "bom": ("bom.csv", []),
    "purchase_orders": ("purchase_orders.csv", ["created_at", "approved_at"]),
    "purchase_order_lines": ("purchase_order_lines.csv", ["promised_date"]),
    "receipts": ("receipts.csv", ["gate_date", "grn_date"]),
    "quality_checks": ("quality_checks.csv", ["checked_at"]),
    "inventory_snapshots": ("inventory_snapshots.csv", ["snapshot_date"]),
    "customers": ("customers.csv", []),
    "vendors": ("vendors.csv", []),
    "people": ("people.csv", []),
}

# bonus file (optional)
BONUS_FILE = DATA_DIR / "bonus" / "value_chain_inbox.csv"
BONUS_TABLE = "value_chain_inbox"

# What the loader found in each file (rows, duplicates dropped, null counts).
# Filled during load_all() and shown on the Data checks screen.
LOAD_REPORT: Dict[str, dict] = {}


def _read_csv(table: str, filename: str, date_cols: list) -> pd.DataFrame:
    path = TABLES_DIR / filename
    if not path.exists():
        logger.warning("Missing source file %s - skipping table %s", path, table)
        return pd.DataFrame()
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=["", "NA", "N/A", "null", "None"])
    # Replace explicit empty-string placeholders with real NaN so SQL nulls are clean.
    df = df.replace("", pd.NA)
    for col in date_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    before = len(df)
    df = df.drop_duplicates()
    if len(df) < before:
        logger.info("Dropped %d duplicate rows from %s", before - len(df), table)
    nulls = df.isna().sum()
    if nulls.any():
        logger.info("Null counts in %s: %s", table, nulls[nulls > 0].to_dict())
    LOAD_REPORT[table] = {
        "rows_in_file": before,
        "rows_loaded": len(df),
        "duplicates_dropped": before - len(df),
        "nulls": {k: int(v) for k, v in nulls[nulls > 0].items()},
    }
    logger.info("Loaded %s: %d rows, %d cols", table, len(df), len(df.columns))
    return df


def load_all(replace: bool = True) -> Dict[str, pd.DataFrame]:
    """Read every CSV, clean it, and write it to the database.

    Returns the dict of DataFrames (also useful for in-memory score computation).
    """
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    LOAD_REPORT.clear()
    dataframes: Dict[str, pd.DataFrame] = {}
    for table, (filename, date_cols) in SOURCE_FILES.items():
        df = _read_csv(table, filename, date_cols)
        if not df.empty:
            df.to_sql(table, engine, if_exists="replace" if replace else "append", index=False)
        dataframes[table] = df

    # Bonus value-chain inbox (optional table for the bonus screen)
    if BONUS_FILE.exists():
        df = pd.read_csv(BONUS_FILE, dtype=str, keep_default_na=False, na_values=["", "NA", "N/A", "null", "None"])
        df = df.replace("", pd.NA)
        date_cols = ["so_due_date", "build_date"]
        for col in date_cols:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors="coerce")
        for col in ["so_value", "planned_qty", "value_at_risk", "qty_needed", "qty_usable", "days_in_stage"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        df.to_sql(BONUS_TABLE, engine, if_exists="replace" if replace else "append", index=False)
        dataframes[BONUS_TABLE] = df
        logger.info("Loaded %s: %d rows", BONUS_TABLE, len(df))
    else:
        logger.warning("Bonus file not found: %s", BONUS_FILE)

    logger.info("ETL complete. %d tables loaded.", len(dataframes))
    return dataframes


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    load_all()