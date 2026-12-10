"""
Deterministic financial calculation engine.

All monetary arithmetic uses Decimal. The LLM never touches these calculations.

Accounting conventions verified against the actual dataset:
  - Revenue (AccountType='Revenue'): Net Revenue = sum(Credit) - sum(Debit)
    All observed revenue transactions have Credit > 0 and Debit = 0.
  - Expense (AccountType='Expense'): Net Expense = sum(Debit) - sum(Credit)
    All observed expense transactions have Debit > 0 and Credit = 0.
  - Asset: Normal debit balance. Net = sum(Debit) - sum(Credit).
  - Liability: Normal credit balance. Net = sum(Credit) - sum(Debit).
  - Equity: Normal credit balance. Net = sum(Credit) - sum(Debit).

Budget variance for expenses:
  Variance = Actual Expense - Budget Amount
  Positive variance => overspending relative to budget.
  Negative variance => underspending relative to budget.
"""

import logging
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.database import Account, Transaction
from app.security.tenant_isolation import (
    validate_company,
    tenant_transactions,
    tenant_budgets,
    tenant_transaction_aggregates,
    resolve_account,
)
from app.utils.date_utils import period_start_end, quarter_start_end, ytd_start_end

logger = logging.getLogger(__name__)

ACCOUNT_TYPE_FORMULAS = {
    "Revenue": "Net Revenue = Credit - Debit",
    "Expense": "Net Expense = Debit - Credit",
    "Asset": "Net Balance = Debit - Credit",
    "Liability": "Net Balance = Credit - Debit",
    "Equity": "Net Balance = Credit - Debit",
}


def _net_amount(account_type: str, total_debit: Decimal, total_credit: Decimal) -> Decimal:
    if account_type in ("Revenue", "Liability", "Equity"):
        return total_credit - total_debit
    return total_debit - total_credit


def _transaction_evidence(txns: list[Transaction]) -> list[dict]:
    return [
        {
            "TransactionID": t.TransactionID,
            "Date": str(t.Date),
            "AccountID": t.AccountID,
            "Debit": str(Decimal(str(t.Debit))),
            "Credit": str(Decimal(str(t.Credit))),
            "Description": t.Description,
        }
        for t in txns
    ]


def compute_revenue(
    db: Session,
    company_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
) -> dict[str, Any]:
    validate_company(db, company_id)

    if period and not start_date:
        start_date, end_date = period_start_end(period)

    agg = tenant_transaction_aggregates(
        db, company_id, account_type="Revenue",
        start_date=start_date, end_date=end_date,
    )
    txns = tenant_transactions(
        db, company_id, account_type="Revenue",
        start_date=start_date, end_date=end_date,
    )

    net = _net_amount("Revenue", agg["total_debit"], agg["total_credit"])

    limitations = []
    if agg["count"] == 0:
        limitations.append("No revenue transactions found for the specified period")

    return {
        "amount": net,
        "formula": ACCOUNT_TYPE_FORMULAS["Revenue"],
        "total_debit": agg["total_debit"],
        "total_credit": agg["total_credit"],
        "record_count": agg["count"],
        "transaction_ids": [t.TransactionID for t in txns],
        "transactions": _transaction_evidence(txns),
        "period": period,
        "limitations": limitations,
    }


def compute_expense(
    db: Session,
    company_id: int,
    account_id: int | None = None,
    account_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
) -> dict[str, Any]:
    validate_company(db, company_id)

    if account_name and not account_id:
        acct = resolve_account(db, account_name)
        if acct:
            account_id = acct.AccountID
        else:
            return {
                "amount": Decimal("0"),
                "formula": ACCOUNT_TYPE_FORMULAS["Expense"],
                "total_debit": Decimal("0"),
                "total_credit": Decimal("0"),
                "record_count": 0,
                "transaction_ids": [],
                "transactions": [],
                "account_name": account_name,
                "period": period,
                "limitations": [f"Account '{account_name}' not found"],
            }

    if period and not start_date:
        start_date, end_date = period_start_end(period)

    resolved_name = None
    if account_id:
        acct_obj = db.query(Account).filter(Account.AccountID == account_id).first()
        if acct_obj:
            resolved_name = acct_obj.AccountName
            if acct_obj.AccountType != "Expense":
                return {
                    "amount": Decimal("0"),
                    "formula": ACCOUNT_TYPE_FORMULAS.get(acct_obj.AccountType, "N/A"),
                    "total_debit": Decimal("0"),
                    "total_credit": Decimal("0"),
                    "record_count": 0,
                    "transaction_ids": [],
                    "transactions": [],
                    "account_name": resolved_name,
                    "period": period,
                    "limitations": [f"Account '{resolved_name}' is type '{acct_obj.AccountType}', not Expense"],
                }

    agg = tenant_transaction_aggregates(
        db, company_id,
        account_id=account_id, account_type="Expense" if not account_id else None,
        start_date=start_date, end_date=end_date,
    )
    txns = tenant_transactions(
        db, company_id,
        account_id=account_id, account_type="Expense" if not account_id else None,
        start_date=start_date, end_date=end_date,
    )

    net = _net_amount("Expense", agg["total_debit"], agg["total_credit"])

    limitations = []
    if agg["count"] == 0:
        limitations.append("No expense transactions found for the specified criteria")

    return {
        "amount": net,
        "formula": ACCOUNT_TYPE_FORMULAS["Expense"],
        "total_debit": agg["total_debit"],
        "total_credit": agg["total_credit"],
        "record_count": agg["count"],
        "transaction_ids": [t.TransactionID for t in txns],
        "transactions": _transaction_evidence(txns),
        "account_name": resolved_name or account_name,
        "period": period,
        "limitations": limitations,
    }


def compute_revenue_ytd(
    db: Session,
    company_id: int,
    year: int,
    up_to_month: int | None = None,
) -> dict[str, Any]:
    start_date, end_date = ytd_start_end(year, up_to_month)
    period_label = f"{year}-01 to {year}-{up_to_month:02d}" if up_to_month else f"{year} full year"
    result = compute_revenue(db, company_id, start_date=start_date, end_date=end_date)
    result["period"] = period_label
    return result


def compute_quarterly_expense(
    db: Session,
    company_id: int,
    year: int,
    quarter: int,
    account_id: int | None = None,
    account_name: str | None = None,
) -> dict[str, Any]:
    start_date, end_date = quarter_start_end(year, quarter)
    period_label = f"{year}-Q{quarter}"
    result = compute_expense(
        db, company_id,
        account_id=account_id, account_name=account_name,
        start_date=start_date, end_date=end_date,
    )
    result["period"] = period_label
    return result


def compute_budget_comparison(
    db: Session,
    company_id: int,
    account_id: int | None = None,
    account_name: str | None = None,
    period: str | None = None,
    quarter: int | None = None,
    year: int | None = None,
) -> dict[str, Any]:
    validate_company(db, company_id)

    if account_name and not account_id:
        acct = resolve_account(db, account_name)
        if acct:
            account_id = acct.AccountID
        else:
            return {
                "budget_amount": Decimal("0"),
                "actual_amount": Decimal("0"),
                "variance": Decimal("0"),
                "record_count": 0,
                "transaction_ids": [],
                "transactions": [],
                "budget_records": [],
                "account_name": account_name,
                "period": period,
                "limitations": [f"Account '{account_name}' not found"],
            }

    resolved_name = None
    if account_id:
        acct_obj = db.query(Account).filter(Account.AccountID == account_id).first()
        if acct_obj:
            resolved_name = acct_obj.AccountName

    # For quarterly budget, gather all monthly budget records in the quarter
    period_label = period
    start_date = None
    end_date = None

    if quarter and year and not period:
        from app.utils.date_utils import QUARTER_MONTHS
        sm, em = QUARTER_MONTHS[quarter]
        budget_periods = [f"{year}-{m:02d}" for m in range(int(sm), int(em) + 1)]
        budgets = []
        for bp in budget_periods:
            budgets.extend(tenant_budgets(db, company_id, account_id=account_id, period=bp))
        start_date, end_date = quarter_start_end(year, quarter)
        period_label = f"{year}-Q{quarter}"
    else:
        budgets = tenant_budgets(db, company_id, account_id=account_id, period=period)
        if period:
            start_date, end_date = period_start_end(period)

    if not budgets:
        limitations = ["No budget records found for the specified criteria"]
        if not account_id:
            limitations.append("Budget data is only available for expense accounts (COGS, Marketing, Salaries, Rent)")
        return {
            "budget_amount": Decimal("0"),
            "actual_amount": Decimal("0"),
            "variance": Decimal("0"),
            "record_count": 0,
            "transaction_ids": [],
            "transactions": [],
            "budget_records": [],
            "account_name": resolved_name or account_name,
            "period": period_label,
            "limitations": limitations,
        }

    total_budget = sum(Decimal(str(b.BudgetAmount)) for b in budgets)

    actual_result = compute_expense(
        db, company_id,
        account_id=account_id,
        start_date=start_date, end_date=end_date,
        period=None,
    )

    actual_amount = actual_result["amount"]
    variance = actual_amount - total_budget

    budget_evidence = [
        {
            "CompanyID": b.CompanyID,
            "AccountID": b.AccountID,
            "Period": b.Period,
            "BudgetAmount": str(Decimal(str(b.BudgetAmount))),
        }
        for b in budgets
    ]

    limitations = list(actual_result.get("limitations", []))

    return {
        "budget_amount": total_budget,
        "actual_amount": actual_amount,
        "variance": variance,
        "variance_explanation": "Positive variance = overspending; Negative = underspending",
        "formula": "Variance = Actual Expense - Budget Amount",
        "record_count": actual_result["record_count"],
        "transaction_ids": actual_result["transaction_ids"],
        "transactions": actual_result["transactions"],
        "budget_records": budget_evidence,
        "account_name": resolved_name or account_name,
        "period": period_label,
        "limitations": limitations,
    }


def compute_account_balance(
    db: Session,
    company_id: int,
    account_id: int | None = None,
    account_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
) -> dict[str, Any]:
    validate_company(db, company_id)

    if account_name and not account_id:
        acct = resolve_account(db, account_name)
        if acct:
            account_id = acct.AccountID
        else:
            return {
                "amount": Decimal("0"),
                "formula": "N/A",
                "record_count": 0,
                "transaction_ids": [],
                "transactions": [],
                "account_name": account_name,
                "period": period,
                "limitations": [f"Account '{account_name}' not found"],
            }

    acct_obj = db.query(Account).filter(Account.AccountID == account_id).first()
    if not acct_obj:
        return {
            "amount": Decimal("0"),
            "formula": "N/A",
            "record_count": 0,
            "transaction_ids": [],
            "transactions": [],
            "limitations": [f"AccountID {account_id} not found"],
        }

    if period and not start_date:
        start_date, end_date = period_start_end(period)

    agg = tenant_transaction_aggregates(
        db, company_id, account_id=account_id,
        start_date=start_date, end_date=end_date,
    )
    txns = tenant_transactions(
        db, company_id, account_id=account_id,
        start_date=start_date, end_date=end_date,
    )

    net = _net_amount(acct_obj.AccountType, agg["total_debit"], agg["total_credit"])
    formula = ACCOUNT_TYPE_FORMULAS.get(acct_obj.AccountType, "N/A")

    limitations = []
    if agg["count"] == 0:
        limitations.append("No transactions found for the specified criteria")

    return {
        "amount": net,
        "formula": formula,
        "total_debit": agg["total_debit"],
        "total_credit": agg["total_credit"],
        "record_count": agg["count"],
        "transaction_ids": [t.TransactionID for t in txns],
        "transactions": _transaction_evidence(txns),
        "account_name": acct_obj.AccountName,
        "account_type": acct_obj.AccountType,
        "period": period,
        "limitations": limitations,
    }


def compute_monthly_breakdown(
    db: Session,
    company_id: int,
    account_type: str = "Expense",
    account_id: int | None = None,
    account_name: str | None = None,
    year: int = 2026,
) -> dict[str, Any]:
    validate_company(db, company_id)

    if account_name and not account_id:
        acct = resolve_account(db, account_name)
        if acct:
            account_id = acct.AccountID

    months = {}
    all_txn_ids = []
    all_txns = []

    for m in range(1, 13):
        period = f"{year}-{m:02d}"
        s, e = period_start_end(period)

        agg = tenant_transaction_aggregates(
            db, company_id,
            account_id=account_id,
            account_type=account_type if not account_id else None,
            start_date=s, end_date=e,
        )

        if agg["count"] > 0:
            net = _net_amount(account_type, agg["total_debit"], agg["total_credit"])
            txns = tenant_transactions(
                db, company_id,
                account_id=account_id,
                account_type=account_type if not account_id else None,
                start_date=s, end_date=e,
            )
            months[period] = {
                "amount": str(net),
                "debit": str(agg["total_debit"]),
                "credit": str(agg["total_credit"]),
                "count": agg["count"],
            }
            all_txn_ids.extend(t.TransactionID for t in txns)
            all_txns.extend(_transaction_evidence(txns))

    return {
        "months": months,
        "total_records": len(all_txn_ids),
        "transaction_ids": all_txn_ids,
        "transactions": all_txns,
        "year": year,
        "account_type": account_type,
        "limitations": [] if months else ["No transactions found for the specified year"],
    }
