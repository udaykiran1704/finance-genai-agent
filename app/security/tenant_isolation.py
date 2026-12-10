import logging
from datetime import date
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import Company, Account, Transaction, Budget

logger = logging.getLogger(__name__)


class TenantSecurityError(Exception):
    pass


def validate_company(db: Session, company_id: int) -> Company:
    company = db.query(Company).filter(Company.CompanyID == company_id).first()
    if not company:
        raise TenantSecurityError(f"CompanyID {company_id} does not exist")
    return company


def tenant_transactions(
    db: Session,
    company_id: int,
    account_id: int | None = None,
    account_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[Transaction]:
    """Return transactions strictly scoped to the given company."""
    validate_company(db, company_id)

    q = db.query(Transaction).filter(Transaction.CompanyID == company_id)

    if account_id is not None:
        q = q.filter(Transaction.AccountID == account_id)

    if account_type is not None:
        account_ids = [
            a.AccountID
            for a in db.query(Account).filter(Account.AccountType == account_type).all()
        ]
        q = q.filter(Transaction.AccountID.in_(account_ids))

    if start_date is not None:
        q = q.filter(Transaction.Date >= start_date)
    if end_date is not None:
        q = q.filter(Transaction.Date <= end_date)

    q = q.order_by(Transaction.Date, Transaction.TransactionID)
    return q.all()


def tenant_budgets(
    db: Session,
    company_id: int,
    account_id: int | None = None,
    period: str | None = None,
) -> list[Budget]:
    """Return budget records strictly scoped to the given company."""
    validate_company(db, company_id)

    q = db.query(Budget).filter(Budget.CompanyID == company_id)

    if account_id is not None:
        q = q.filter(Budget.AccountID == account_id)
    if period is not None:
        q = q.filter(Budget.Period == period)

    return q.all()


def tenant_transaction_aggregates(
    db: Session,
    company_id: int,
    account_id: int | None = None,
    account_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    """Return aggregate debit/credit sums strictly scoped to the given company."""
    validate_company(db, company_id)

    q = db.query(
        func.coalesce(func.sum(Transaction.Debit), 0).label("total_debit"),
        func.coalesce(func.sum(Transaction.Credit), 0).label("total_credit"),
        func.count(Transaction.TransactionID).label("count"),
    ).filter(Transaction.CompanyID == company_id)

    if account_id is not None:
        q = q.filter(Transaction.AccountID == account_id)

    if account_type is not None:
        account_ids = [
            a.AccountID
            for a in db.query(Account).filter(Account.AccountType == account_type).all()
        ]
        q = q.filter(Transaction.AccountID.in_(account_ids))

    if start_date is not None:
        q = q.filter(Transaction.Date >= start_date)
    if end_date is not None:
        q = q.filter(Transaction.Date <= end_date)

    row = q.one()
    return {
        "total_debit": Decimal(str(row.total_debit)),
        "total_credit": Decimal(str(row.total_credit)),
        "count": row.count,
    }


def get_available_years(db: Session, company_id: int) -> list[int]:
    """Return the distinct years present in the transaction data for a company."""
    rows = (
        db.query(func.distinct(func.strftime("%Y", Transaction.Date)))
        .filter(Transaction.CompanyID == company_id)
        .all()
    )
    return sorted(int(r[0]) for r in rows if r[0])


def resolve_account(db: Session, name: str) -> Account | None:
    """Find an account by name (case-insensitive partial match)."""
    name_lower = name.lower().strip()

    exact = db.query(Account).filter(func.lower(Account.AccountName) == name_lower).first()
    if exact:
        return exact

    ALIASES = {
        "marketing": "Marketing Expense",
        "marketing expense": "Marketing Expense",
        "marketing spend": "Marketing Expense",
        "salary": "Salaries Expense",
        "salaries": "Salaries Expense",
        "salaries expense": "Salaries Expense",
        "payroll": "Salaries Expense",
        "rent": "Rent Expense",
        "rent expense": "Rent Expense",
        "cogs": "Cost of Goods Sold",
        "cost of goods sold": "Cost of Goods Sold",
        "cost of goods": "Cost of Goods Sold",
        "revenue": "Sales Revenue",
        "sales": "Sales Revenue",
        "sales revenue": "Sales Revenue",
        "cash": "Cash",
        "accounts receivable": "Accounts Receivable",
        "ar": "Accounts Receivable",
        "accounts payable": "Accounts Payable",
        "ap": "Accounts Payable",
        "fixed assets": "Fixed Assets",
        "equity": "Owner's Equity",
        "owner's equity": "Owner's Equity",
        "owners equity": "Owner's Equity",
    }

    canonical = ALIASES.get(name_lower)
    if canonical:
        return db.query(Account).filter(Account.AccountName == canonical).first()

    like_match = db.query(Account).filter(
        func.lower(Account.AccountName).contains(name_lower)
    ).first()
    return like_match
