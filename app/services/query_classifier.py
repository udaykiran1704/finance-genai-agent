"""
Query classifier — LLM-powered with deterministic post-processing.

The LLM classifies intent and extracts parameters from natural-language
financial questions. Post-processing infers missing date fields (e.g.
year from available data) so the LLM doesn't need perfect extraction.
"""

import re
import logging

from sqlalchemy.orm import Session

from app.models.schemas import QueryClassification
from app.services.llm_service import classify_intent
from app.security.tenant_isolation import resolve_account, get_available_years
from app.utils.date_utils import extract_month_name

logger = logging.getLogger(__name__)


class LLMNotAvailableError(Exception):
    pass


def classify_query(question: str, db: Session) -> QueryClassification:
    llm_result = classify_intent(question)
    if llm_result is None:
        raise LLMNotAvailableError(
            "LLM is required for query classification. "
            "Set LLM_PROVIDER and the corresponding API key in .env."
        )
    return _from_llm_result(llm_result, question, db)


def _from_llm_result(result: dict, question: str, db: Session) -> QueryClassification:
    intent = result.get("intent", "unknown")
    account_name = result.get("account_name")
    period = result.get("period")
    quarter = result.get("quarter")
    year = result.get("year")
    is_ytd = result.get("is_ytd", False)
    needs_clarification = result.get("needs_clarification", False)
    clarification_message = result.get("clarification_message")

    if intent == "unknown":
        needs_clarification = False
        clarification_message = None

    account_id = None
    if account_name and db:
        acct = resolve_account(db, account_name)
        if acct:
            account_id = acct.AccountID
            account_name = acct.AccountName

    q = question.lower().strip()
    month_num = extract_month_name(question)

    if needs_clarification and month_num and not year and not period:
        available_years = get_available_years(db, company_id=100)
        if len(available_years) == 1:
            year = available_years[0]
            period = f"{year}-{month_num:02d}"
            needs_clarification = False
            clarification_message = None

    if not quarter and re.search(r"\bthis\s+quarter\b", q):
        available_years = get_available_years(db, company_id=100)
        if available_years:
            year = year or available_years[-1]
            from app.database import Transaction
            from sqlalchemy import func
            max_date = db.query(func.max(Transaction.Date)).scalar()
            if max_date:
                quarter = (max_date.month - 1) // 3 + 1
                needs_clarification = False
                clarification_message = None

    if year and not period and month_num:
        period = f"{year}-{month_num:02d}"

    return QueryClassification(
        intent=intent,
        account_name=account_name,
        account_id=account_id,
        period=period,
        quarter=quarter,
        year=year,
        is_ytd=is_ytd,
        needs_clarification=needs_clarification,
        clarification_message=clarification_message,
        confidence=0.9,
    )
