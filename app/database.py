from sqlalchemy import (
    create_engine, Column, Integer, String,
    DateTime, Boolean, Text, ForeignKey,
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from datetime import datetime

from app.config import settings

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},  # needed for SQLite
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    phone_number = Column(String, unique=True, nullable=False, index=True)
    email = Column(String)
    source = Column(String)
    # new | contacted | appointment_booked | customer | unsubscribed
    status = Column(String, default="new")
    created_at = Column(DateTime, default=datetime.utcnow)
    notes = Column(Text)

    appointments = relationship("Appointment", back_populates="lead")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=True)
    customer_name = Column(String, nullable=False)
    phone_number = Column(String, nullable=False, index=True)
    service_type = Column(String)
    appointment_datetime = Column(DateTime, nullable=False)
    # scheduled | confirmed | completed | cancelled | no_show
    status = Column(String, default="scheduled")
    reminder_24h_sent = Column(Boolean, default=False)
    reminder_2h_sent = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    notes = Column(Text)

    lead = relationship("Lead", back_populates="appointments")


class CallSession(Base):
    """Tracks the state of an ongoing AI phone conversation."""

    __tablename__ = "call_sessions"

    id = Column(Integer, primary_key=True, index=True)
    call_sid = Column(String, unique=True, nullable=False, index=True)
    lead_phone = Column(String, nullable=False)
    # JSON list of {role, content} dicts
    conversation_history = Column(Text, default="[]")
    # JSON dict with collected appointment fields
    appointment_data = Column(Text, default="{}")
    # active | completed | failed | no-answer
    status = Column(String, default="active")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)
