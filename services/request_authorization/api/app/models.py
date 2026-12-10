from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base


class Bucket(Base):
    __tablename__ = "buckets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    pool_size: Mapped[Optional[int]] = mapped_column(Integer)
    base_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    backoff_multiplier: Mapped[Optional[float]] = mapped_column(Float)
    max_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    recovery_threshold: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    domains: Mapped[list["Domain"]] = relationship("Domain", back_populates="bucket")


class Domain(Base):
    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hostname: Mapped[str] = mapped_column("name", String, unique=True, nullable=False)
    bucket_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("buckets.id", ondelete="SET NULL"))
    pool_size: Mapped[Optional[int]] = mapped_column(Integer)
    base_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    backoff_multiplier: Mapped[Optional[float]] = mapped_column(Float)
    max_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    recovery_threshold: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    bucket: Mapped[Optional[Bucket]] = relationship("Bucket", back_populates="domains")


class FlexBool(TypeDecorator):
    """robots_txt_cache.is_overridden is INTEGER where the gRPC server created the table (its schema.sql) and
    BOOLEAN where this API's create_all did. Binding Python True/False failed on INTEGER ("is of type integer
    but expression is of type boolean"), so overrides never saved there. Bind untyped text ('1'/'0'), which
    Postgres assigns to either column type; read either back as bool. New tables get INTEGER, like schema.sql."""
    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else ("1" if value else "0")

    def process_result_value(self, value, dialect):
        return None if value is None else bool(int(value))


class RobotsTxtCache(Base):
    __tablename__ = "robots_txt_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    raw_content: Mapped[Optional[str]] = mapped_column(String)
    crawl_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    fetched_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    is_overridden: Mapped[bool] = mapped_column(FlexBool, default=False, nullable=False)
    override_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    original_crawl_delay_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class GlobalConfig(Base):
    __tablename__ = "global_config"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
