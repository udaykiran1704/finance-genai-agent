"""
Orchestrates the full query pipeline:
  1. Validate company
  2. Classify query
  3. Execute deterministic calculation
  4. Format response with evidence
"""

import logging
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.schemas import (
    AskRequest, AskResponse, CalculationDetail, EvidenceDetail, BudgetDetail,
    QueryClassification,
)
from app.security.tenant_isolation import validate_company, TenantSecurityError
from app.services.query_classifier import classify_query, LLMNotAvailableError
from app.services.financial_engine import (
    compute_revenue, compute_expense, compute_revenue_ytd,
    compute_quarterly_expense, compute_budget_comparison,
    compute_account_balance, compute_monthly_breakdown,
)
from app.services.llm_service import format_answer

logger = logging.getLogger(__name__)


def process_question(request: AskRequest, db: Session) -> AskResponse:
    try:
        validate_company(db, request.company_id)
    except TenantSecurityError:
        return AskResponse(
            company_id=request.company_id,
            question=request.question,
            answer=f"CompanyID {request.company_id} does not exist in our records.",
            status="error",
            data_limitations=[f"CompanyID {request.company_id} not found"],
        )

    try:
        classification = classify_query(request.question, db)
    except LLMNotAvailableError:
        return AskResponse(
            company_id=request.company_id,
            question=request.question,
            answer="Sorry, the AI service is temporarily unavailable. Please try again in a few moments.",
            status="error",
            data_limitations=["LLM service unavailable"],
        )

    if classification.needs_clarification:
        return AskResponse(
            company_id=request.company_id,
            question=request.question,
            answer=classification.clarification_message
            or "Could you please clarify your question?",
            status="clarification_needed",
            intent=classification.intent,
        )

    result = _execute_calculation(request.company_id, classification, db)
    if result is None:
        return AskResponse(
            company_id=request.company_id,
            question=request.question,
            answer="I don't have enough data to answer that. The question could not be matched to a supported financial query type.",
            status="unsupported",
            intent=classification.intent,
        )

    return _build_response(request, classification, result)


def _execute_calculation(
    company_id: int, c: QueryClassification, db: Session,
) -> dict | None:
    intent = c.intent

    if intent == "revenue_total":
        return compute_revenue(db, company_id, period=c.period)

    if intent == "revenue_monthly":
        year = c.year or 2026
        return compute_monthly_breakdown(db, company_id, account_type="Revenue", year=year)

    if intent == "revenue_ytd":
        year = c.year or 2026
        from app.utils.date_utils import extract_month_name
        month = None
        if c.period:
            month = int(c.period.split("-")[1])
        return compute_revenue_ytd(db, company_id, year=year, up_to_month=month)

    if intent in ("expense_total", "expense_by_account"):
        return compute_expense(
            db, company_id,
            account_id=c.account_id, account_name=c.account_name,
            period=c.period,
        )

    if intent == "expense_monthly":
        year = c.year or 2026
        return compute_monthly_breakdown(
            db, company_id, account_type="Expense",
            account_id=c.account_id, account_name=c.account_name,
            year=year,
        )

    if intent == "expense_quarterly":
        year = c.year or 2026
        quarter = c.quarter or 1
        return compute_quarterly_expense(
            db, company_id, year=year, quarter=quarter,
            account_id=c.account_id, account_name=c.account_name,
        )

    if intent == "budget_comparison":
        return compute_budget_comparison(
            db, company_id,
            account_id=c.account_id, account_name=c.account_name,
            period=c.period,
            quarter=c.quarter, year=c.year,
        )

    if intent == "account_balance":
        return compute_account_balance(
            db, company_id,
            account_id=c.account_id, account_name=c.account_name,
            period=c.period,
        )

    if intent == "transaction_lookup":
        return compute_account_balance(
            db, company_id,
            account_id=c.account_id, account_name=c.account_name,
            period=c.period,
        )

    return None


def _build_response(
    request: AskRequest, classification: QueryClassification, result: dict,
) -> AskResponse:
    is_budget = classification.intent == "budget_comparison"
    is_monthly = classification.intent in ("revenue_monthly", "expense_monthly")

    if is_monthly:
        answer = _format_monthly_answer(result, classification)
    elif is_budget:
        answer = _format_budget_answer(result)
    else:
        answer = _format_calculation_answer(result, classification)

    llm_answer = format_answer(result, request.question)
    if llm_answer:
        if _validate_llm_answer(llm_answer, result):
            answer = llm_answer
        else:
            logger.warning("LLM answer failed validation, using deterministic response")

    calculation = None
    budget = None
    evidence = None
    limitations = result.get("limitations", [])

    if is_budget:
        budget = BudgetDetail(
            budget_amount=str(result.get("budget_amount", "0")),
            actual_amount=str(result.get("actual_amount", "0")),
            variance=str(result.get("variance", "0")),
            variance_explanation=result.get(
                "variance_explanation",
                "Positive = overspending; Negative = underspending",
            ),
            period=result.get("period"),
            account=result.get("account_name"),
        )
        evidence = EvidenceDetail(
            transaction_ids=result.get("transaction_ids", []),
            record_count=result.get("record_count", 0),
            transactions=result.get("transactions", []),
        )
    elif is_monthly:
        months_data = result.get("months", {})
        calculation = CalculationDetail(
            amount=str(sum(
                Decimal(m["amount"]) for m in months_data.values()
            )),
            formula=f"Monthly breakdown ({result.get('account_type', 'Expense')})",
            period=f"{result.get('year', 2026)} monthly",
            account=result.get("account_name"),
        )
        evidence = EvidenceDetail(
            transaction_ids=result.get("transaction_ids", []),
            record_count=result.get("total_records", 0),
            transactions=result.get("transactions", []),
        )
    else:
        calculation = CalculationDetail(
            amount=str(result.get("amount", "0")),
            formula=result.get("formula", ""),
            period=result.get("period"),
            account=result.get("account_name"),
        )
        evidence = EvidenceDetail(
            transaction_ids=result.get("transaction_ids", []),
            record_count=result.get("record_count", 0),
            transactions=result.get("transactions", []),
        )

    return AskResponse(
        company_id=request.company_id,
        question=request.question,
        answer=answer,
        status="success",
        intent=classification.intent,
        calculation=calculation,
        budget=budget,
        evidence=evidence,
        data_limitations=limitations if limitations else None,
    )


def _format_calculation_answer(result: dict, classification: QueryClassification) -> str:
    amount = result.get("amount", Decimal("0"))
    period = result.get("period")
    account_name = result.get("account_name")
    record_count = result.get("record_count", 0)
    formula = result.get("formula", "")
    total_debit = result.get("total_debit", Decimal("0"))
    total_credit = result.get("total_credit", Decimal("0"))

    if record_count == 0:
        limitations = result.get("limitations", [])
        if limitations:
            return f"No data found. {'; '.join(limitations)}"
        return "No transactions found for the specified criteria."

    intent = classification.intent
    parts = []

    if "revenue" in intent:
        label = "total revenue"
    elif account_name:
        label = f"{account_name}"
    else:
        label = "total expenses"

    period_str = f" for {period}" if period else ""
    parts.append(f"Your {label}{period_str} is {amount:,.2f}.")
    parts.append("")
    parts.append("Calculation:")
    parts.append(f"  Total debits: {total_debit:,.2f}")
    parts.append(f"  Total credits: {total_credit:,.2f}")
    parts.append(f"  Formula: {formula}")
    parts.append(f"  Transactions considered: {record_count}")

    txn_ids = result.get("transaction_ids", [])
    if txn_ids:
        if len(txn_ids) <= 20:
            parts.append(f"  Transaction IDs: {txn_ids}")
        else:
            parts.append(f"  Transaction IDs: {txn_ids[:20]}... ({len(txn_ids)} total)")

    return "\n".join(parts)


def _format_budget_answer(result: dict) -> str:
    budget_amt = result.get("budget_amount", Decimal("0"))
    actual_amt = result.get("actual_amount", Decimal("0"))
    variance = result.get("variance", Decimal("0"))
    account_name = result.get("account_name")
    period = result.get("period")
    record_count = result.get("record_count", 0)

    account_str = f" for {account_name}" if account_name else ""
    period_str = f" in {period}" if period else ""

    parts = [f"Budget vs Actual{account_str}{period_str}:"]
    parts.append(f"  Budget: {budget_amt:,.2f}")
    parts.append(f"  Actual: {actual_amt:,.2f}")
    parts.append(f"  Variance: {variance:,.2f}")

    if variance > 0:
        parts.append(f"  Status: Overspent by {variance:,.2f}")
    elif variance < 0:
        parts.append(f"  Status: Underspent by {abs(variance):,.2f}")
    else:
        parts.append("  Status: On budget")

    parts.append(f"  Transactions considered: {record_count}")
    parts.append(f"  Formula: Variance = Actual Expense - Budget Amount")

    return "\n".join(parts)


def _format_monthly_answer(result: dict, classification: QueryClassification) -> str:
    months = result.get("months", {})
    account_type = result.get("account_type", "Expense")
    year = result.get("year", 2026)

    parts = [f"Monthly {account_type} breakdown for {year}:"]
    for period in sorted(months.keys()):
        m = months[period]
        parts.append(f"  {period}: {Decimal(m['amount']):,.2f} ({m['count']} transactions)")

    total = sum(Decimal(m["amount"]) for m in months.values())
    parts.append(f"  Total: {total:,.2f}")
    parts.append(f"  Total transactions: {result.get('total_records', 0)}")

    return "\n".join(parts)


def _validate_llm_answer(llm_answer: str, result: dict) -> bool:
    amount = result.get("amount")
    if amount is not None and isinstance(amount, Decimal):
        amount_str = f"{amount:,.2f}"
        amount_plain = f"{amount:.2f}"
        amount_no_cents = f"{amount:,.0f}"
        amount_plain_no_cents = f"{amount:.0f}"
        if not any(s in llm_answer for s in [amount_str, amount_plain, amount_no_cents, amount_plain_no_cents]):
            return False
    budget_amt = result.get("budget_amount")
    if budget_amt is not None and isinstance(budget_amt, Decimal):
        budget_str = f"{budget_amt:,.2f}"
        budget_plain = f"{budget_amt:.2f}"
        if not any(s in llm_answer for s in [budget_str, budget_plain]):
            return False
    return True
