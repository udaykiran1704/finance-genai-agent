import logging
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from app.database import Base, Company, Account, Transaction, Budget, build_engine, init_db

logger = logging.getLogger(__name__)


class DataValidationReport:
    def __init__(self):
        self.companies: int = 0
        self.accounts: int = 0
        self.transactions: int = 0
        self.budgets: int = 0
        self.date_range: tuple[str, str] = ("", "")
        self.account_types: list[str] = []
        self.company_list: list[dict] = []
        self.account_list: list[dict] = []
        self.missing_values: list[str] = []
        self.duplicates: list[str] = []
        self.invalid_records: list[str] = []
        self.warnings: list[str] = []
        self.errors: list[str] = []


def load_and_validate(data_dir: Path, db: Session) -> DataValidationReport:
    report = DataValidationReport()

    existing = db.query(Company).count()
    if existing > 0:
        logger.info("Data already loaded, skipping ingestion")
        report.companies = db.query(Company).count()
        report.accounts = db.query(Account).count()
        report.transactions = db.query(Transaction).count()
        report.budgets = db.query(Budget).count()
        return report

    companies_df = _load_companies(data_dir / "companies.csv", db, report)
    accounts_df = _load_accounts(data_dir / "accounts.csv", db, report)
    _load_transactions(data_dir / "transactions.csv", db, report, companies_df, accounts_df)
    _load_budgets(data_dir / "budget.csv", db, report, companies_df, accounts_df)

    db.commit()
    logger.info(
        "Data ingestion complete: %d companies, %d accounts, %d transactions, %d budgets",
        report.companies, report.accounts, report.transactions, report.budgets,
    )
    return report


def _load_companies(path: Path, db: Session, report: DataValidationReport) -> pd.DataFrame:
    df = pd.read_csv(path)

    required = {"CompanyID", "CompanyName"}
    if not required.issubset(df.columns):
        report.errors.append(f"companies.csv missing columns: {required - set(df.columns)}")
        return df

    for col in required:
        nulls = df[col].isna().sum()
        if nulls > 0:
            report.missing_values.append(f"companies.csv: {nulls} missing values in {col}")

    dupes = df[df.duplicated(subset=["CompanyID"], keep=False)]
    if len(dupes) > 0:
        report.duplicates.append(f"companies.csv: {len(dupes)} duplicate CompanyID rows")

    df_clean = df.drop_duplicates(subset=["CompanyID"]).dropna(subset=list(required))
    report.companies = len(df_clean)
    report.company_list = df_clean.to_dict("records")

    for _, row in df_clean.iterrows():
        db.add(Company(CompanyID=int(row["CompanyID"]), CompanyName=str(row["CompanyName"])))

    db.flush()
    return df_clean


def _load_accounts(path: Path, db: Session, report: DataValidationReport) -> pd.DataFrame:
    df = pd.read_csv(path)

    required = {"AccountID", "AccountName", "AccountType"}
    if not required.issubset(df.columns):
        report.errors.append(f"accounts.csv missing columns: {required - set(df.columns)}")
        return df

    for col in required:
        nulls = df[col].isna().sum()
        if nulls > 0:
            report.missing_values.append(f"accounts.csv: {nulls} missing values in {col}")

    dupes = df[df.duplicated(subset=["AccountID"], keep=False)]
    if len(dupes) > 0:
        report.duplicates.append(f"accounts.csv: {len(dupes)} duplicate AccountID rows")

    df_clean = df.drop_duplicates(subset=["AccountID"]).dropna(subset=list(required))
    report.accounts = len(df_clean)
    report.account_types = sorted(df_clean["AccountType"].unique().tolist())
    report.account_list = df_clean.to_dict("records")

    for _, row in df_clean.iterrows():
        db.add(Account(
            AccountID=int(row["AccountID"]),
            AccountName=str(row["AccountName"]),
            AccountType=str(row["AccountType"]),
        ))

    db.flush()
    return df_clean


def _load_transactions(
    path: Path, db: Session, report: DataValidationReport,
    companies_df: pd.DataFrame, accounts_df: pd.DataFrame,
) -> None:
    df = pd.read_csv(path)

    required = {"TransactionID", "Date", "CompanyID", "AccountID", "Debit", "Credit", "Description"}
    if not required.issubset(df.columns):
        report.errors.append(f"transactions.csv missing columns: {required - set(df.columns)}")
        return

    for col in ["TransactionID", "Date", "CompanyID", "AccountID", "Debit", "Credit"]:
        nulls = df[col].isna().sum()
        if nulls > 0:
            report.missing_values.append(f"transactions.csv: {nulls} missing values in {col}")

    dupes = df[df.duplicated(subset=["TransactionID"], keep=False)]
    if len(dupes) > 0:
        report.duplicates.append(f"transactions.csv: {len(dupes)} duplicate TransactionID rows")

    valid_companies = set(companies_df["CompanyID"].astype(int))
    valid_accounts = set(accounts_df["AccountID"].astype(int))

    invalid_company = df[~df["CompanyID"].isin(valid_companies)]
    if len(invalid_company) > 0:
        ids = invalid_company["TransactionID"].tolist()
        report.invalid_records.append(
            f"transactions.csv: {len(invalid_company)} rows with invalid CompanyID (TransactionIDs: {ids})"
        )

    invalid_account = df[~df["AccountID"].isin(valid_accounts)]
    if len(invalid_account) > 0:
        ids = invalid_account["TransactionID"].tolist()
        report.invalid_records.append(
            f"transactions.csv: {len(invalid_account)} rows with invalid AccountID (TransactionIDs: {ids})"
        )

    df_valid = df[
        df["CompanyID"].isin(valid_companies) & df["AccountID"].isin(valid_accounts)
    ].drop_duplicates(subset=["TransactionID"])

    df_valid = df_valid.copy()
    df_valid["Date"] = pd.to_datetime(df_valid["Date"], errors="coerce")
    bad_dates = df_valid[df_valid["Date"].isna()]
    if len(bad_dates) > 0:
        report.invalid_records.append(
            f"transactions.csv: {len(bad_dates)} rows with unparseable dates"
        )
        df_valid = df_valid.dropna(subset=["Date"])

    df_valid["Debit"] = pd.to_numeric(df_valid["Debit"], errors="coerce").fillna(0)
    df_valid["Credit"] = pd.to_numeric(df_valid["Credit"], errors="coerce").fillna(0)

    negative_vals = df_valid[(df_valid["Debit"] < 0) | (df_valid["Credit"] < 0)]
    if len(negative_vals) > 0:
        report.invalid_records.append(
            f"transactions.csv: {len(negative_vals)} rows with negative Debit/Credit"
        )

    if len(df_valid) > 0:
        min_date = df_valid["Date"].min().strftime("%Y-%m-%d")
        max_date = df_valid["Date"].max().strftime("%Y-%m-%d")
        report.date_range = (min_date, max_date)

    report.transactions = len(df_valid)

    for _, row in df_valid.iterrows():
        db.add(Transaction(
            TransactionID=int(row["TransactionID"]),
            Date=row["Date"].date(),
            CompanyID=int(row["CompanyID"]),
            AccountID=int(row["AccountID"]),
            Debit=float(row["Debit"]),
            Credit=float(row["Credit"]),
            Description=str(row["Description"]) if pd.notna(row["Description"]) else "",
        ))

    db.flush()

    accounts_with_txns = set(df_valid["AccountID"].unique())
    all_accounts = set(accounts_df["AccountID"].astype(int))
    unused = all_accounts - accounts_with_txns
    if unused:
        names = accounts_df[accounts_df["AccountID"].isin(unused)]["AccountName"].tolist()
        report.warnings.append(f"Accounts with zero transactions: {names} (IDs: {sorted(unused)})")

    revenue_df = df_valid[df_valid["AccountID"].isin(
        accounts_df[accounts_df["AccountType"] == "Revenue"]["AccountID"].astype(int).tolist()
    )]
    if (revenue_df["Debit"] > 0).any():
        report.warnings.append("Some Revenue transactions have non-zero Debit values")
    if not (revenue_df["Credit"] > 0).all():
        report.warnings.append("Some Revenue transactions have zero Credit values")

    expense_ids = accounts_df[accounts_df["AccountType"] == "Expense"]["AccountID"].astype(int).tolist()
    expense_df = df_valid[df_valid["AccountID"].isin(expense_ids)]
    if (expense_df["Credit"] > 0).any():
        report.warnings.append("Some Expense transactions have non-zero Credit values")


def _load_budgets(
    path: Path, db: Session, report: DataValidationReport,
    companies_df: pd.DataFrame, accounts_df: pd.DataFrame,
) -> None:
    df = pd.read_csv(path)

    required = {"CompanyID", "AccountID", "Period", "BudgetAmount"}
    if not required.issubset(df.columns):
        report.errors.append(f"budget.csv missing columns: {required - set(df.columns)}")
        return

    for col in required:
        nulls = df[col].isna().sum()
        if nulls > 0:
            report.missing_values.append(f"budget.csv: {nulls} missing values in {col}")

    dupes = df[df.duplicated(subset=["CompanyID", "AccountID", "Period"], keep=False)]
    if len(dupes) > 0:
        report.duplicates.append(f"budget.csv: {len(dupes)} duplicate (CompanyID, AccountID, Period) rows")

    valid_companies = set(companies_df["CompanyID"].astype(int))
    valid_accounts = set(accounts_df["AccountID"].astype(int))

    invalid_company = df[~df["CompanyID"].isin(valid_companies)]
    if len(invalid_company) > 0:
        report.invalid_records.append(
            f"budget.csv: {len(invalid_company)} rows with invalid CompanyID"
        )

    invalid_account = df[~df["AccountID"].isin(valid_accounts)]
    if len(invalid_account) > 0:
        report.invalid_records.append(
            f"budget.csv: {len(invalid_account)} rows with invalid AccountID"
        )

    df_valid = df[
        df["CompanyID"].isin(valid_companies) & df["AccountID"].isin(valid_accounts)
    ].drop_duplicates(subset=["CompanyID", "AccountID", "Period"])

    report.budgets = len(df_valid)

    budget_account_ids = set(df_valid["AccountID"].unique())
    revenue_ids = set(accounts_df[accounts_df["AccountType"] == "Revenue"]["AccountID"].astype(int))
    if not revenue_ids.intersection(budget_account_ids):
        report.warnings.append("No budget records for Revenue accounts")

    for _, row in df_valid.iterrows():
        db.add(Budget(
            CompanyID=int(row["CompanyID"]),
            AccountID=int(row["AccountID"]),
            Period=str(row["Period"]),
            BudgetAmount=float(row["BudgetAmount"]),
        ))

    db.flush()
