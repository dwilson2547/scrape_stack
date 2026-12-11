"""request_auth's tables, as the migrations in migrations/versions/ define them.

The migrations own the schema: neither this API nor the gRPC server creates tables. These models must
match what the migrations produce; tests/test_migrations.py checks that against a real Postgres.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Double, ForeignKey, Integer, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

# BIGINT in Postgres. SQLite (the route tests' in-memory database) only auto-assigns ids to an
# INTEGER PRIMARY KEY, so use that there.
BigId = BigInteger().with_variant(Integer(), "sqlite")


class Bucket(Base):
    __tablename__ = "buckets"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    pool_size: Mapped[Optional[int]] = mapped_column(Integer)
    base_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    backoff_multiplier: Mapped[Optional[float]] = mapped_column(Double)
    max_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    recovery_threshold: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    domains: Mapped[list["Domain"]] = relationship("Domain", back_populates="bucket")


class Domain(Base):
    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    hostname: Mapped[str] = mapped_column("name", Text, unique=True, nullable=False)
    bucket_id: Mapped[Optional[int]] = mapped_column(BigId, ForeignKey("buckets.id", ondelete="SET NULL"))
    pool_size: Mapped[Optional[int]] = mapped_column(Integer)
    base_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    backoff_multiplier: Mapped[Optional[float]] = mapped_column(Double)
    max_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    recovery_threshold: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    bucket: Mapped[Optional[Bucket]] = relationship("Bucket", back_populates="domains")


class RobotsTxtCache(Base):
    __tablename__ = "robots_txt_cache"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    raw_content: Mapped[Optional[str]] = mapped_column(Text)
    crawl_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    fetched_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    is_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    override_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    original_crawl_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class GlobalConfig(Base):
    __tablename__ = "global_config"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
