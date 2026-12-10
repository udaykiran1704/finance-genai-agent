"""
Security tests for multi-tenant isolation.
Verifies that CompanyID boundaries are never crossed.
"""

import pytest
from decimal import Decimal

from app.security.tenant_isolation import (
    validate_company, tenant_transactions, tenant_budgets,
    tenant_transaction_aggregates, TenantSecurityError,
)
from app.services.financial_engine import (
    compute_revenue, compute_expense, compute_budget_comparison,
)


class TestTenantValidation:
    def test_valid_company_100(self, db_session):
        c = validate_company(db_session, 100)
        assert c.CompanyName == "Kenya Retail Co"

    def test_valid_company_200(self, db_session):
        c = validate_company(db_session, 200)
        assert c.CompanyName == "Hyderabad Textiles Pvt Ltd"

    def test_invalid_company_raises(self, db_session):
        with pytest.raises(TenantSecurityError):
            validate_company(db_session, 999)

    def test_invalid_company_zero(self, db_session):
        with pytest.raises(TenantSecurityError):
            validate_company(db_session, 0)

    def test_invalid_company_negative(self, db_session):
        with pytest.raises(TenantSecurityError):
            validate_company(db_session, -1)


class TestTransactionIsolation:
    def test_company100_transactions_only_100(self, db_session):
        txns = tenant_transactions(db_session, 100)
        for t in txns:
            assert t.CompanyID == 100

    def test_company200_transactions_only_200(self, db_session):
        txns = tenant_transactions(db_session, 200)
        for t in txns:
            assert t.CompanyID == 200

    def test_company100_cannot_see_company200_transactions(self, db_session):
        txns_100 = tenant_transactions(db_session, 100)
        txn_ids_100 = {t.TransactionID for t in txns_100}

        txns_200 = tenant_transactions(db_session, 200)
        txn_ids_200 = {t.TransactionID for t in txns_200}

        assert txn_ids_100.isdisjoint(txn_ids_200)

    def test_revenue_isolation(self, db_session):
        rev_100 = compute_revenue(db_session, 100, period="2026-01")
        rev_200 = compute_revenue(db_session, 200, period="2026-01")

        ids_100 = set(rev_100["transaction_ids"])
        ids_200 = set(rev_200["transaction_ids"])
        assert ids_100.isdisjoint(ids_200)

        for t in rev_100["transactions"]:
            assert t["TransactionID"] in ids_100

    def test_expense_isolation(self, db_session):
        exp_100 = compute_expense(db_session, 100, period="2026-01")
        exp_200 = compute_expense(db_session, 200, period="2026-01")

        ids_100 = set(exp_100["transaction_ids"])
        ids_200 = set(exp_200["transaction_ids"])
        assert ids_100.isdisjoint(ids_200)


class TestBudgetIsolation:
    def test_company100_budgets_only_100(self, db_session):
        budgets = tenant_budgets(db_session, 100)
        for b in budgets:
            assert b.CompanyID == 100

    def test_company200_budgets_only_200(self, db_session):
        budgets = tenant_budgets(db_session, 200)
        for b in budgets:
            assert b.CompanyID == 200

    def test_budget_comparison_isolation(self, db_session):
        result_100 = compute_budget_comparison(
            db_session, 100, account_name="Marketing Expense", period="2026-01",
        )
        result_200 = compute_budget_comparison(
            db_session, 200, account_name="Marketing Expense", period="2026-01",
        )

        ids_100 = set(result_100["transaction_ids"])
        ids_200 = set(result_200["transaction_ids"])
        assert ids_100.isdisjoint(ids_200)


class TestEvidenceIsolation:
    def test_evidence_only_contains_requested_company(self, db_session):
        result = compute_revenue(db_session, 100)
        for t in result["transactions"]:
            txn = [
                tx for tx in tenant_transactions(db_session, 100)
                if tx.TransactionID == t["TransactionID"]
            ]
            assert len(txn) == 1
            assert txn[0].CompanyID == 100

    def test_aggregate_isolation(self, db_session):
        agg_100 = tenant_transaction_aggregates(db_session, 100, account_type="Revenue")
        agg_200 = tenant_transaction_aggregates(db_session, 200, account_type="Revenue")
        assert agg_100["total_credit"] != agg_200["total_credit"]
