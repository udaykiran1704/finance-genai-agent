from sqlalchemy import (
    Column, Integer, String, Numeric, Date, UniqueConstraint,
    ForeignKey, create_engine, event,
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from app.config import DATABASE_URL

Base = declarative_base()


class Company(Base):
    __tablename__ = "companies"
    CompanyID = Column(Integer, primary_key=True)
    CompanyName = Column(String, nullable=False)


class Account(Base):
    __tablename__ = "accounts"
    AccountID = Column(Integer, primary_key=True)
    AccountName = Column(String, nullable=False)
    AccountType = Column(String, nullable=False)


class Transaction(Base):
    __tablename__ = "transactions"
    TransactionID = Column(Integer, primary_key=True)
    Date = Column(Date, nullable=False)
    CompanyID = Column(Integer, ForeignKey("companies.CompanyID"), nullable=False)
    AccountID = Column(Integer, ForeignKey("accounts.AccountID"), nullable=False)
    Debit = Column(Numeric(precision=14, scale=2), nullable=False, default=0)
    Credit = Column(Numeric(precision=14, scale=2), nullable=False, default=0)
    Description = Column(String)


class Budget(Base):
    __tablename__ = "budgets"
    id = Column(Integer, primary_key=True, autoincrement=True)
    CompanyID = Column(Integer, ForeignKey("companies.CompanyID"), nullable=False)
    AccountID = Column(Integer, ForeignKey("accounts.AccountID"), nullable=False)
    Period = Column(String, nullable=False)
    BudgetAmount = Column(Numeric(precision=14, scale=2), nullable=False)
    __table_args__ = (
        UniqueConstraint("CompanyID", "AccountID", "Period", name="uq_budget"),
    )


def _enable_fk(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys = ON")


def build_engine(url: str | None = None):
    url = url or DATABASE_URL
    engine = create_engine(url, echo=False)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_fk)
    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(eng=None):
    Base.metadata.create_all(eng or engine)
