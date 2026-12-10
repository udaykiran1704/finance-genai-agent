import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import DATA_DIR, LOG_LEVEL, llm_available, LLM_PROVIDER
from app.database import get_db, init_db, SessionLocal, Company, Account, Transaction, Budget
from app.models.schemas import (
    AskRequest, AskResponse, ErrorResponse, CompanyOut, HealthResponse,
)
from app.services.data_loader import load_and_validate
from app.services.response_service import process_question
from app.security.tenant_isolation import TenantSecurityError

logging.basicConfig(level=getattr(logging, LOG_LEVEL, logging.INFO))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initialising database and loading data...")
    init_db()
    db = SessionLocal()
    try:
        report = load_and_validate(DATA_DIR, db)
        logger.info(
            "Data loaded: %d companies, %d accounts, %d transactions, %d budgets",
            report.companies, report.accounts, report.transactions, report.budgets,
        )
    finally:
        db.close()
    if llm_available():
        logger.info("LLM enabled: provider=%s", LLM_PROVIDER)
    else:
        logger.warning(
            "No LLM configured. Set LLM_PROVIDER and API key in .env. "
            "The /api/v1/ask endpoint will return errors until an LLM is configured."
        )
    yield


app = FastAPI(
    title="Finance GenAI Agent",
    description="Multi-tenant financial assistant with deterministic calculations",
    version="1.0.0",
    lifespan=lifespan,
)

STATIC_DIR = Path(__file__).parent / "static"


@app.get("/", include_in_schema=False)
def serve_ui():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)):
    return HealthResponse(
        status="healthy",
        companies_loaded=db.query(Company).count(),
        accounts_loaded=db.query(Account).count(),
        transactions_loaded=db.query(Transaction).count(),
        budgets_loaded=db.query(Budget).count(),
    )


@app.get("/api/v1/companies", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db)):
    companies = db.query(Company).order_by(Company.CompanyID).all()
    return [CompanyOut(CompanyID=c.CompanyID, CompanyName=c.CompanyName) for c in companies]


@app.post("/api/v1/ask", response_model=AskResponse, responses={400: {"model": ErrorResponse}})
def ask_question(request: AskRequest, db: Session = Depends(get_db)):
    try:
        return process_question(request, db)
    except TenantSecurityError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Unhandled error processing question")
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while processing your question.",
        )
