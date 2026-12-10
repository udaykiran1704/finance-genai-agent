"""
Tests for the deterministic financial engine.
All expected values are manually reconciled against the source CSV.
"""

from decimal import Decimal
import pytest

from app.services.financial_engine import (
    compute_revenue, compute_expense, compute_revenue_ytd,
    compute_quarterly_expense, compute_budget_comparison,
    compute_account_balance, compute_monthly_breakdown,
)


class TestRevenueCalculation:
    def test_revenue_jan_company100(self, db_session):
        result = compute_revenue(db_session, 100, period="2026-01")
        # Trans 1: 72266.21, Trans 2: 98978.37, Trans 3: 70499.04, Trans 4: 67387.77
        expected = Decimal("72266.21") + Decimal("98978.37") + Decimal("70499.04") + Decimal("67387.77")
        assert result["amount"] == expected
        assert result["record_count"] == 4
        assert set(result["transaction_ids"]) == {1, 2, 3, 4}

    def test_revenue_feb_company100(self, db_session):
        result = compute_revenue(db_session, 100, period="2026-02")
        expected = Decimal("141884.98") + Decimal("65760.04") + Decimal("173703.95") + Decimal("165470.43")
        assert result["amount"] == expected
        assert result["record_count"] == 4

    def test_revenue_jan_company200(self, db_session):
        result = compute_revenue(db_session, 200, period="2026-01")
        # Trans 82-85
        expected = Decimal("69581.75") + Decimal("217205.52") + Decimal("83262.22") + Decimal("92749.46")
        assert result["amount"] == expected
        assert result["record_count"] == 4

    def test_revenue_no_data_period(self, db_session):
        result = compute_revenue(db_session, 100, period="2025-12")
        assert result["amount"] == Decimal("0")
        assert result["record_count"] == 0
        assert len(result["limitations"]) > 0


class TestExpenseCalculation:
    def test_marketing_march_company100(self, db_session):
        # Trans 34: Debit 45974.39, Account 3
        result = compute_expense(db_session, 100, account_name="Marketing Expense", period="2026-03")
        assert result["amount"] == Decimal("45974.39")
        assert result["record_count"] == 1
        assert result["transaction_ids"] == [34]

    def test_salaries_jan_company100(self, db_session):
        # Trans 9: Debit 46734.41
        result = compute_expense(db_session, 100, account_name="Salaries Expense", period="2026-01")
        assert result["amount"] == Decimal("46734.41")
        assert result["record_count"] == 1

    def test_total_expense_jan_company100(self, db_session):
        # Expense accounts: 2,3,4,5
        # Trans 5: 10153.24 (COGS), Trans 6: 6459.48, Trans 7: 40743.64, Trans 8: 17124.23 (Marketing)
        # Trans 9: 46734.41 (Salaries), Trans 10: 23713.78, Trans 11: 57646.72 (Rent)
        expected = (
            Decimal("10153.24")
            + Decimal("6459.48") + Decimal("40743.64") + Decimal("17124.23")
            + Decimal("46734.41")
            + Decimal("23713.78") + Decimal("57646.72")
        )
        result = compute_expense(db_session, 100, period="2026-01")
        assert result["amount"] == expected
        assert result["record_count"] == 7

    def test_expense_unknown_account(self, db_session):
        result = compute_expense(db_session, 100, account_name="Nonexistent Account")
        assert result["amount"] == Decimal("0")
        assert any("not found" in l for l in result["limitations"])

    def test_expense_non_expense_account(self, db_session):
        result = compute_expense(db_session, 100, account_name="Sales Revenue")
        assert any("not Expense" in l for l in result["limitations"])


class TestRevenueYTD:
    def test_ytd_through_june_company100(self, db_session):
        result = compute_revenue_ytd(db_session, 100, year=2026, up_to_month=6)
        # Sum all revenue for company 100, Jan-Jun
        jan = Decimal("72266.21") + Decimal("98978.37") + Decimal("70499.04") + Decimal("67387.77")
        feb = Decimal("141884.98") + Decimal("65760.04") + Decimal("173703.95") + Decimal("165470.43")
        mar = Decimal("95809.61") + Decimal("130232.96")
        apr = Decimal("222155.94") + Decimal("194144.36") + Decimal("200175.56") + Decimal("118035.09")
        may = Decimal("203166.89") + Decimal("145056.48") + Decimal("103011.33") + Decimal("134627.59")
        jun = Decimal("183795.56") + Decimal("76462.37") + Decimal("144534.21")
        expected = jan + feb + mar + apr + may + jun
        assert result["amount"] == expected

    def test_ytd_through_march_company200(self, db_session):
        result = compute_revenue_ytd(db_session, 200, year=2026, up_to_month=3)
        # Company 200 revenue Jan-Mar
        jan = Decimal("69581.75") + Decimal("217205.52") + Decimal("83262.22") + Decimal("92749.46")
        feb = Decimal("73977.32") + Decimal("165783.81") + Decimal("66396.68")
        mar = Decimal("213420.83") + Decimal("70717.30") + Decimal("73085.73") + Decimal("160644.73")
        expected = jan + feb + mar
        assert result["amount"] == expected


class TestBudgetComparison:
    def test_budget_marketing_jan_company100(self, db_session):
        result = compute_budget_comparison(
            db_session, 100, account_name="Marketing Expense", period="2026-01",
        )
        # Actual: Trans 6 (6459.48) + Trans 7 (40743.64) + Trans 8 (17124.23) = 64327.35
        # Budget: 31506.83
        actual_expected = Decimal("6459.48") + Decimal("40743.64") + Decimal("17124.23")
        budget_expected = Decimal("31506.83")
        assert result["actual_amount"] == actual_expected
        assert result["budget_amount"] == budget_expected
        assert result["variance"] == actual_expected - budget_expected

    def test_budget_no_revenue_budget(self, db_session):
        result = compute_budget_comparison(
            db_session, 100, account_name="Sales Revenue", period="2026-01",
        )
        assert len(result["limitations"]) > 0

    def test_budget_salaries_feb_company200(self, db_session):
        result = compute_budget_comparison(
            db_session, 200, account_name="Salaries Expense", period="2026-02",
        )
        # Actual: Trans 106: 32823.66
        # Budget: 82681.24
        assert result["actual_amount"] == Decimal("32823.66")
        assert result["budget_amount"] == Decimal("82681.24")
        assert result["variance"] == Decimal("32823.66") - Decimal("82681.24")


class TestQuarterlyExpense:
    def test_q1_expenses_company100(self, db_session):
        result = compute_quarterly_expense(db_session, 100, year=2026, quarter=1)
        assert result["record_count"] > 0
        assert result["amount"] > 0
        assert result["period"] == "2026-Q1"

    def test_q2_marketing_company200(self, db_session):
        result = compute_quarterly_expense(
            db_session, 200, year=2026, quarter=2, account_name="Marketing Expense",
        )
        # Apr: Trans 130 (58561.04) + Trans 131 (55917.01)
        # May: Trans 144 (56658.04) + Trans 145 (14821.23)
        # Jun: Trans 157 (28124.55)
        expected = (
            Decimal("58561.04") + Decimal("55917.01")
            + Decimal("56658.04") + Decimal("14821.23")
            + Decimal("28124.55")
        )
        assert result["amount"] == expected


class TestAccountBalance:
    def test_cash_company100(self, db_session):
        result = compute_account_balance(db_session, 100, account_name="Cash")
        assert result["amount"] > 0
        assert result["account_type"] == "Asset"

    def test_accounts_payable_company200(self, db_session):
        result = compute_account_balance(db_session, 200, account_name="Accounts Payable")
        assert result["account_type"] == "Liability"
        assert result["amount"] > 0


class TestMonthlyBreakdown:
    def test_expense_monthly_company100(self, db_session):
        result = compute_monthly_breakdown(db_session, 100, account_type="Expense", year=2026)
        months = result["months"]
        assert "2026-01" in months
        assert "2026-06" in months
        for m_data in months.values():
            assert Decimal(m_data["amount"]) >= 0
