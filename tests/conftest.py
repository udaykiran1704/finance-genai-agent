import os
import sys
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_finance.db")
os.environ.setdefault("DATA_DIR", str(PROJECT_ROOT / "data"))
os.environ["LLM_PROVIDER"] = ""

from app.database import Base, build_engine, sessionmaker, get_db
from app.services.data_loader import load_and_validate
from app.config import DATA_DIR


MONTHS = {
    "january": 1, "february": 2, "march": 3,
    "april": 4, "may": 5, "june": 6,
}


def _mock_classify_intent(question: str) -> dict:
    """Deterministic LLM mock — returns the same structure the real LLM would."""
    q = question.lower().strip()

    period = None
    year = None
    quarter = None
    is_ytd = bool(re.search(r"\b(ytd|year[\s-]to[\s-]date)\b", q))
    needs_clarification = False
    clarification_message = None

    m = re.search(r"(january|february|march|april|may|june)\s+(\d{4})", q)
    if m:
        month_num = MONTHS[m.group(1)]
        year = int(m.group(2))
        period = f"{year}-{month_num:02d}"
    else:
        for name, num in MONTHS.items():
            if name in q:
                needs_clarification = True
                clarification_message = f"Which year for {name.title()}?"
                break

    m_year = re.search(r"\b(2026|2025)\b", q)
    if m_year and not period:
        year = int(m_year.group(1))

    account_name = _mock_account(q)
    intent = _mock_intent(q, account_name, is_ytd, quarter, period)

    return {
        "intent": intent,
        "account_name": account_name,
        "period": period,
        "quarter": quarter,
        "year": year,
        "is_ytd": is_ytd,
        "needs_clarification": needs_clarification,
        "clarification_message": clarification_message,
    }


def _mock_account(q: str) -> str | None:
    for keyword, name in [
        ("marketing", "Marketing Expense"),
        ("salaries", "Salaries Expense"),
        ("salary", "Salaries Expense"),
        ("payroll", "Salaries Expense"),
        ("rent", "Rent Expense"),
        ("cogs", "Cost of Goods Sold"),
        ("cost of goods", "Cost of Goods Sold"),
        ("cash", "Cash"),
        ("receivable", "Accounts Receivable"),
        ("payable", "Accounts Payable"),
        ("fixed asset", "Fixed Assets"),
        ("equity", "Owner's Equity"),
    ]:
        if keyword in q:
            return name
    return None


def _mock_intent(q, account_name, is_ytd, quarter, period) -> str:
    if re.search(r"\bbudget\b", q):
        return "budget_comparison"
    if is_ytd and re.search(r"\brevenue|sales|income|earning\b", q):
        return "revenue_ytd"
    if re.search(r"\brevenue|sales\s+revenue|total\s+sales|income|earning\b", q):
        if re.search(r"\bmonth(ly|s)\b", q):
            return "revenue_monthly"
        return "revenue_total"
    if re.search(r"\bexpense|spend|spending|cost\b", q):
        if quarter:
            return "expense_quarterly"
        if re.search(r"\bmonth(ly|s)\b", q) and not period:
            return "expense_monthly"
        if account_name:
            return "expense_by_account"
        return "expense_total"
    if account_name:
        if re.search(r"\bmarket", q):
            return "expense_by_account"
        if re.search(r"\bsalar|payroll", q):
            return "expense_by_account"
        if re.search(r"\brent\b", q):
            return "expense_by_account"
        return "account_balance"
    if re.search(r"\btransaction", q):
        return "transaction_lookup"
    if re.search(r"\bbalance\b", q):
        return "account_balance"
    return "unknown"


@pytest.fixture(scope="session")
def test_engine():
    db_path = PROJECT_ROOT / "test_finance.db"
    if db_path.exists():
        db_path.unlink()
    engine = build_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    _Session = sessionmaker(bind=engine)
    db = _Session()
    load_and_validate(Path(DATA_DIR), db)
    db.close()
    yield engine
    engine.dispose()
    try:
        db_path.unlink(missing_ok=True)
    except PermissionError:
        pass


@pytest.fixture
def db_session(test_engine):
    _Session = sessionmaker(bind=test_engine)
    session = _Session()
    yield session
    session.close()


@pytest.fixture
def client(test_engine):
    from app.main import app

    _Session = sessionmaker(bind=test_engine)

    def _override_get_db():
        db = _Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with patch("app.services.query_classifier.classify_intent", side_effect=_mock_classify_intent), \
         patch("app.services.response_service.format_answer", return_value=None):
        with TestClient(app) as c:
            yield c
    app.dependency_overrides.clear()


@pytest.fixture
def mock_llm():
    """Patches the LLM for tests that call classify_query directly."""
    with patch("app.services.query_classifier.classify_intent", side_effect=_mock_classify_intent):
        yield
