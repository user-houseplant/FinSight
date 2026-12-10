import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

MAX_CSV_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_CSV_ROWS = 25_000

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_DATE_ALIASES = {
    "date", "txn date", "transaction date", "value date", "posting date",
    "trans date", "tran date", "txn_date", "posted date",
}
_DESC_ALIASES = {
    "description", "narration", "particulars", "details", "remarks",
    "transaction remarks", "memo", "merchant", "transaction details",
}
_AMOUNT_ALIASES = {
    "amount", "amt", "transaction amount", "txn amount", "value",
}
_DEBIT_ALIASES = {
    "debit", "withdrawal", "withdrawal amt", "withdrawal amt.", "dr", "debit amount", "paid out",
}
_CREDIT_ALIASES = {
    "credit", "deposit", "deposit amt", "deposit amt.", "cr", "credit amount", "paid in",
}
_TYPE_ALIASES = {
    "type", "dr/cr", "drcr", "transaction type", "txn type", "direction",
}
_BALANCE_ALIASES = {
    "balance", "closing balance", "running balance", "available balance",
}


@dataclass
class ColumnMapping:
    date_col: str
    description_col: str
    amount_col: str | None = None
    debit_col: str | None = None
    credit_col: str | None = None
    type_col: str | None = None
    balance_col: str | None = None


@dataclass
class ParsedTransactionRow:
    row_number: int
    txn_date: date
    raw_description: str
    amount: Decimal
    direction: str  # "debit" | "credit"
    balance: Decimal | None
    dedup_hash: str


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection when exporting CSV strings."""
    if value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def decode_csv_bytes(raw_bytes: bytes) -> str:
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise ValueError("CSV file exceeds the 10 MB size limit")
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Unable to decode CSV file encoding")


def read_csv_dataframe(raw_bytes: bytes) -> tuple[pd.DataFrame, str]:
    text = decode_csv_bytes(raw_bytes)
    if not text.strip():
        raise ValueError("Uploaded CSV file is empty")

    # Sniff delimiter safely from first 4KB
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        sep = dialect.delimiter
    except csv.Error:
        sep = ","

    df = pd.read_csv(
        io.StringIO(text),
        sep=sep,
        dtype=str,
        keep_default_na=False,
        skipinitialspace=True,
    )
    df.columns = [str(c).strip() for c in df.columns]
    # Drop completely empty trailing rows/unnamed empty columns
    df = df.loc[:, [c for c in df.columns if c and not c.startswith("Unnamed:")]]
    df = df[df.apply(lambda r: any(str(v).strip() != "" for v in r), axis=1)].reset_index(drop=True)

    if len(df) == 0:
        raise ValueError("CSV contains no transaction rows")
    if len(df) > MAX_CSV_ROWS:
        raise ValueError(f"CSV exceeds maximum supported row count ({MAX_CSV_ROWS})")

    bank_format = detect_bank_format(list(df.columns))
    return df, bank_format


def detect_bank_format(columns: list[str]) -> str:
    cols_lower = {c.lower() for c in columns}
    if "narration" in cols_lower and ("withdrawal amt." in cols_lower or "deposit amt." in cols_lower):
        return "hdfc_india"
    if "transaction remarks" in cols_lower and ("withdrawal amount (inr )" in cols_lower or "withdrawal" in cols_lower):
        return "icici_india"
    if "txn date" in cols_lower and "particulars" in cols_lower:
        return "sbi_axis_india"
    if "posting date" in cols_lower and "details" in cols_lower:
        return "international_bank"
    return "generic_csv"


def infer_column_mapping(columns: list[str]) -> ColumnMapping:
    def find_match(aliases: set[str]) -> str | None:
        for col in columns:
            if col.lower().strip() in aliases:
                return col
        for col in columns:
            low = col.lower().strip()
            if any(alias in low for alias in aliases):
                return col
        return None

    date_col = find_match(_DATE_ALIASES) or columns[0]
    description_col = find_match(_DESC_ALIASES) or (columns[1] if len(columns) > 1 else columns[0])
    debit_col = find_match(_DEBIT_ALIASES)
    credit_col = find_match(_CREDIT_ALIASES)
    amount_col = find_match(_AMOUNT_ALIASES) if not (debit_col and credit_col) else None
    if amount_col is None and not (debit_col or credit_col):
        # Pick last numeric-looking column fallback if available
        amount_col = columns[-1] if len(columns) > 2 else None

    return ColumnMapping(
        date_col=date_col,
        description_col=description_col,
        amount_col=amount_col,
        debit_col=debit_col,
        credit_col=credit_col,
        type_col=find_match(_TYPE_ALIASES),
        balance_col=find_match(_BALANCE_ALIASES),
    )


def parse_date_value(raw: str) -> date:
    val = raw.strip()
    if not val:
        raise ValueError("Missing date")

    for fmt in (
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d/%m/%y",
        "%d-%m-%y",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d %b %y",
        "%m/%d/%Y",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue

    parsed = pd.to_datetime(val, dayfirst=True, errors="raise")
    return parsed.date()


def parse_money_value(raw: str) -> Decimal | None:
    val = raw.strip()
    if not val or val in {"-", "--", "NA", "N/A", "null"}:
        return None

    is_paren_negative = val.startswith("(") and val.endswith(")")
    cleaned = re.sub(r"[₹$€£,\s()]", "", val)
    cleaned = re.sub(r"(?:CR|DR)$", "", cleaned, flags=re.IGNORECASE)
    if not cleaned:
        return None

    try:
        dec = Decimal(cleaned).quantize(Decimal("0.01"))
        return -abs(dec) if is_paren_negative else dec
    except InvalidOperation as exc:
        raise ValueError(f"Invalid monetary value '{raw}'") from exc


def build_dedup_hash(
    user_id: str,
    account_id: str,
    txn_date: date,
    amount: Decimal,
    direction: str,
    raw_description: str,
    occurrence_idx: int,
) -> str:
    norm_desc = re.sub(r"\s+", " ", raw_description.strip().lower())
    payload = f"{user_id}|{account_id}|{txn_date.isoformat()}|{amount:.2f}|{direction}|{norm_desc}|{occurrence_idx}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_transactions_from_df(
    df: pd.DataFrame,
    mapping: ColumnMapping,
    user_id: str,
    account_id: str,
) -> tuple[list[ParsedTransactionRow], list[str]]:
    """Parse DataFrame rows into validated, deduplication-hashed transaction objects."""
    required = [mapping.date_col, mapping.description_col]
    for col in required:
        if col not in df.columns:
            raise ValueError(f"Mapped column '{col}' does not exist in CSV")

    parsed_rows: list[ParsedTransactionRow] = []
    warnings: list[str] = []
    same_day_counter: dict[tuple[str, str, str, str], int] = {}

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # 1-indexed + header row
        try:
            txn_dt = parse_date_value(str(row[mapping.date_col]))
            raw_desc = str(row[mapping.description_col]).strip()
            if not raw_desc:
                warnings.append(f"Row {row_num}: skipped empty description")
                continue

            amount: Decimal | None = None
            direction: str | None = None

            if mapping.debit_col or mapping.credit_col:
                debit_val = parse_money_value(str(row[mapping.debit_col])) if mapping.debit_col and mapping.debit_col in df.columns else None
                credit_val = parse_money_value(str(row[mapping.credit_col])) if mapping.credit_col and mapping.credit_col in df.columns else None
                if debit_val is not None and abs(debit_val) > Decimal("0.00"):
                    amount = abs(debit_val)
                    direction = "debit"
                elif credit_val is not None and abs(credit_val) > Decimal("0.00"):
                    amount = abs(credit_val)
                    direction = "credit"

            if amount is None and mapping.amount_col and mapping.amount_col in df.columns:
                signed_val = parse_money_value(str(row[mapping.amount_col]))
                if signed_val is not None and signed_val != Decimal("0.00"):
                    if mapping.type_col and mapping.type_col in df.columns:
                        type_hint = str(row[mapping.type_col]).strip().lower()
                        if type_hint in {"cr", "credit", "deposit", "in", "income"}:
                            direction = "credit"
                        elif type_hint in {"dr", "debit", "withdrawal", "out", "expense"}:
                            direction = "debit"
                    if direction is None:
                        direction = "debit" if signed_val < 0 else "credit"
                    amount = abs(signed_val)

            if amount is None or direction is None or amount == Decimal("0.00"):
                warnings.append(f"Row {row_num}: skipped zero or missing amount")
                continue

            bal_val: Decimal | None = None
            if mapping.balance_col and mapping.balance_col in df.columns:
                bal_val = parse_money_value(str(row[mapping.balance_col]))

            occ_key = (
                txn_dt.isoformat(),
                f"{amount:.2f}",
                direction,
                re.sub(r"\s+", " ", raw_desc.lower()),
            )
            occ_idx = same_day_counter.get(occ_key, 0)
            same_day_counter[occ_key] = occ_idx + 1

            dedup_hash = build_dedup_hash(
                user_id=user_id,
                account_id=account_id,
                txn_date=txn_dt,
                amount=amount,
                direction=direction,
                raw_description=raw_desc,
                occurrence_idx=occ_idx,
            )

            parsed_rows.append(
                ParsedTransactionRow(
                    row_number=row_num,
                    txn_date=txn_dt,
                    raw_description=raw_desc,
                    amount=amount,
                    direction=direction,
                    balance=bal_val,
                    dedup_hash=dedup_hash,
                )
            )
        except ValueError as exc:
            warnings.append(f"Row {row_num}: {exc}")

    return parsed_rows, warnings
