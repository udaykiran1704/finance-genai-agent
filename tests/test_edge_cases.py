"""
Edge case tests: missing data, ambiguous queries, boundary conditions.
Tests use a mock LLM for deterministic assertions.
"""

import pytest
from decimal import Decimal

from app.services.financial_engine import (
    compute_revenue, compute_expense, compute_budget_comparison,
    compute_account_balance,
)
from app.services.query_classifier import classify_query


class TestMissingData:
    def test_revenue_outside_date_range(self, db_session):
        result = compute_revenue(db_session, 100, period="2025-06")
        assert result["amount"] == Decimal("0")
        assert result["record_count"] == 0

    def test_budget_for_revenue_account(self, db_session):
        result = compute_budget_comparison(db_session, 100, account_name="Sales Revenue")
        assert len(result["limitations"]) > 0

    def test_account_with_no_transactions(self, db_session):
        result = compute_account_balance(db_session, 100, account_name="Fixed Assets")
        assert result["amount"] == Decimal("0")
        assert result["record_count"] == 0

    def test_equity_account_no_transactions(self, db_session):
        result = compute_account_balance(db_session, 100, account_name="Owner's Equity")
        assert result["amount"] == Decimal("0")
        assert result["record_count"] == 0


class TestAmbiguousQueries:
    def test_month_without_year_infers_from_data(self, mock_llm, db_session):
        c = classify_query("What was our revenue in March?", db_session)
        assert c.needs_clarification is False
        assert c.period == "2026-03"
        assert c.year == 2026

    def test_unknown_query(self, mock_llm, db_session):
        c = classify_query("What is the meaning of life?", db_session)
        assert c.intent == "unknown"


class TestBoundaryConditions:
    def test_first_day_of_period(self, db_session):
        result = compute_revenue(db_session, 100, period="2026-01")
        # Trans 2 on 2026-01-05 should be included
        assert 2 in result["transaction_ids"]

    def test_last_day_of_period(self, db_session):
        result = compute_revenue(db_session, 100, period="2026-02")
        # Trans 17 on 2026-02-28 should be included
        assert 17 in result["transaction_ids"]

    def test_expense_account_via_id(self, db_session):
        result = compute_expense(db_session, 100, account_id=3, period="2026-01")
        # Account 3 = Marketing: Trans 6, 7, 8
        expected = Decimal("6459.48") + Decimal("40743.64") + Decimal("17124.23")
        assert result["amount"] == expected

    def test_zero_debit_revenue(self, db_session):
        result = compute_revenue(db_session, 100, period="2026-01")
        assert result["total_debit"] == Decimal("0")


class TestDataIntegrity:
    def test_total_transactions_company100(self, db_session):
        from app.security.tenant_isolation import tenant_transactions
        txns = tenant_transactions(db_session, 100)
        assert len(txns) == 81

    def test_total_transactions_company200(self, db_session):
        from app.security.tenant_isolation import tenant_transactions
        txns = tenant_transactions(db_session, 200)
        assert len(txns) == 85

    def test_total_budget_records_company100(self, db_session):
        from app.security.tenant_isolation import tenant_budgets
        budgets = tenant_budgets(db_session, 100)
        assert len(budgets) == 24

    def test_total_budget_records_company200(self, db_session):
        from app.security.tenant_isolation import tenant_budgets
        budgets = tenant_budgets(db_session, 200)
        assert len(budgets) == 24


class TestDecimalPrecision:
    def test_amounts_are_decimal(self, db_session):
        result = compute_revenue(db_session, 100, period="2026-01")
        assert isinstance(result["amount"], Decimal)
        assert isinstance(result["total_debit"], Decimal)
        assert isinstance(result["total_credit"], Decimal)

    def test_budget_amounts_are_decimal(self, db_session):
        result = compute_budget_comparison(
            db_session, 100, account_name="Marketing Expense", period="2026-01",
        )
        assert isinstance(result["budget_amount"], Decimal)
        assert isinstance(result["actual_amount"], Decimal)
        assert isinstance(result["variance"], Decimal)
