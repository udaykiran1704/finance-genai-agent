# Data Validation Report

Generated from actual CSV inspection during data ingestion.

## Dataset Summary

| Metric | Value |
|--------|-------|
| Companies | 2 |
| Accounts | 10 |
| Transactions | 166 |
| Budget Records | 48 |
| Date Range | 2026-01-02 to 2026-06-26 |

## Companies

| CompanyID | CompanyName |
|-----------|-------------|
| 100 | Kenya Retail Co |
| 200 | Hyderabad Textiles Pvt Ltd |

## Accounts

| AccountID | AccountName | AccountType |
|-----------|-------------|-------------|
| 1 | Sales Revenue | Revenue |
| 2 | Cost of Goods Sold | Expense |
| 3 | Marketing Expense | Expense |
| 4 | Salaries Expense | Expense |
| 5 | Rent Expense | Expense |
| 6 | Cash | Asset |
| 7 | Accounts Receivable | Asset |
| 8 | Accounts Payable | Liability |
| 9 | Fixed Assets | Asset |
| 10 | Owner's Equity | Equity |

## Account Types

- Asset
- Equity
- Expense
- Liability
- Revenue

## Transaction Distribution

| Company | Jan | Feb | Mar | Apr | May | Jun | Total |
|---------|-----|-----|-----|-----|-----|-----|-------|
| 100 (Kenya Retail Co) | 14 | 14 | 13 | 15 | 13 | 12 | 81 |
| 200 (Hyderabad Textiles) | 15 | 14 | 15 | 13 | 13 | 15 | 85 |

## Budget Records

- 48 total records: 24 per company
- Covers 6 months (2026-01 through 2026-06)
- Budget records exist only for expense accounts: COGS (2), Marketing (3), Salaries (4), Rent (5)
- **No budget records for Revenue accounts**

## Missing Values

- **None found.** All required fields are populated across all four CSV files.

## Duplicate Records

- **None found.** All TransactionIDs are unique (1–166). No duplicate budget entries.

## Invalid Records

- **None found.** All CompanyID references in transactions and budgets map to valid companies. All AccountID references map to valid accounts.

## Data Quality Observations

1. **Accounts with zero transactions:** Fixed Assets (ID 9) and Owner's Equity (ID 10) have no transactions in the dataset.
2. **Revenue transactions:** All revenue transactions (Account 1) have Credit > 0 and Debit = 0, confirming standard revenue accounting (normal credit balance).
3. **Expense transactions:** All expense transactions (Accounts 2–5) have Debit > 0 and Credit = 0, confirming standard expense accounting (normal debit balance).
4. **Asset transactions (Cash, AR):** All have Debit > 0 and Credit = 0 (normal debit balance for assets).
5. **Liability transactions (AP):** All have Credit > 0 and Debit = 0 (normal credit balance for liabilities).
6. **No negative values** in any Debit or Credit field.
7. **Budget coverage:** Only expense accounts have budget records. Revenue budget analysis is not possible.

## Verified Accounting Conventions

| Account Type | Normal Balance | Net Formula | Verified |
|-------------|---------------|-------------|----------|
| Revenue | Credit | Credit - Debit | Yes — all revenue transactions are credit-only |
| Expense | Debit | Debit - Credit | Yes — all expense transactions are debit-only |
| Asset | Debit | Debit - Credit | Yes — observed in Cash and AR |
| Liability | Credit | Credit - Debit | Yes — observed in AP |
| Equity | Credit | Credit - Debit | No transactions to verify |

## Limitations

- Data covers only January–June 2026 (6 months).
- No revenue budget records; budget vs actual analysis is limited to expense accounts.
- Accounts 9 and 10 have no transactions; balance queries for these accounts return zero.
- Single revenue account (Sales Revenue); no detailed revenue breakdown by sub-category.
