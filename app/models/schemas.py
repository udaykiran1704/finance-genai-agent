from pydantic import BaseModel, Field
from typing import Optional


class AskRequest(BaseModel):
    company_id: int = Field(..., description="The CompanyID to query")
    question: str = Field(..., min_length=1, max_length=2000, description="Natural language question")


class CalculationDetail(BaseModel):
    amount: str
    formula: str
    period: Optional[str] = None
    account: Optional[str] = None


class EvidenceDetail(BaseModel):
    transaction_ids: list[int] = []
    record_count: int = 0
    transactions: list[dict] = []


class BudgetDetail(BaseModel):
    budget_amount: str
    actual_amount: str
    variance: str
    variance_explanation: str
    period: Optional[str] = None
    account: Optional[str] = None


class AskResponse(BaseModel):
    company_id: int
    question: str
    answer: str
    status: str = "success"
    intent: Optional[str] = None
    calculation: Optional[CalculationDetail] = None
    budget: Optional[BudgetDetail] = None
    evidence: Optional[EvidenceDetail] = None
    data_limitations: Optional[list[str]] = None


class ErrorResponse(BaseModel):
    detail: str
    status: str = "error"


class CompanyOut(BaseModel):
    CompanyID: int
    CompanyName: str


class HealthResponse(BaseModel):
    status: str = "healthy"
    companies_loaded: int = 0
    accounts_loaded: int = 0
    transactions_loaded: int = 0
    budgets_loaded: int = 0


class QueryClassification(BaseModel):
    intent: str
    account_name: Optional[str] = None
    account_id: Optional[int] = None
    period: Optional[str] = None
    quarter: Optional[int] = None
    year: Optional[int] = None
    is_ytd: bool = False
    needs_clarification: bool = False
    clarification_message: Optional[str] = None
    confidence: float = 1.0
