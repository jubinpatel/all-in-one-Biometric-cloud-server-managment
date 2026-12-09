from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from server.db import Base


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    role: Mapped[str] = mapped_column(String(30), default="superadmin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    branch_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    protocol: Mapped[str] = mapped_column(String(10), default="http", nullable=False)
    ip_address: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    username: Mapped[str] = mapped_column(String(100), default="admin", nullable=False)
    encrypted_password: Mapped[str] = mapped_column(String(500), nullable=False)

    serial_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    device_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    hardware_version: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    poll_interval_sec: Mapped[int] = mapped_column(Integer, default=120, nullable=False)

    is_online: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    heartbeat_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    clock_drift_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    last_punch_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_punch_sync_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_record_cursor_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class AttendancePunch(Base):
    __tablename__ = "attendance_punches"
    __table_args__ = (
        UniqueConstraint("device_id", "card_no", "punch_time", "attendance_state", name="uq_device_card_punch"),
        Index("ix_punch_time_card", "punch_time", "card_no"),
    )

    id: Mapped[int] = mapped_column(Integer().with_variant(BigInteger, "mssql"), primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    serial_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    card_no: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    card_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    punch_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    attendance_state: Mapped[str] = mapped_column(String(50), default="CheckIn", nullable=False)
    verify_method: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    door_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    raw_payload: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)


class DeviceEmployee(Base):
    __tablename__ = "device_employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    card_name: Mapped[str] = mapped_column(String(200), nullable=False)
    card_no: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    pin_password: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    synced_devices_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)


class DeviceAuditLog(Base):
    __tablename__ = "device_audit_logs"

    id: Mapped[int] = mapped_column(Integer().with_variant(BigInteger, "mssql"), primary_key=True, autoincrement=True)
    device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    actor: Mapped[str] = mapped_column(String(100), default="system", nullable=False)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False, index=True)
