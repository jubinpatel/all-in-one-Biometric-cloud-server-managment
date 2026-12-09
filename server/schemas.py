from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


class AdminCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    password: str = Field(..., min_length=6)
    full_name: Optional[str] = None
    role: str = Field(default="operator", pattern="^(superadmin|operator|viewer)$")


class DeviceCreateRequest(BaseModel):
    name: str
    branch_name: Optional[str] = None
    protocol: str = Field(default="http", pattern="^(http|https)$")
    ip_address: str
    port: int = Field(default=80, ge=1, le=65535)
    username: str = "admin"
    password: str
    is_enabled: bool = True
    poll_interval_sec: int = Field(default=120, ge=15, le=86400)


class DeviceUpdateRequest(BaseModel):
    name: Optional[str] = None
    branch_name: Optional[str] = None
    protocol: Optional[str] = Field(default=None, pattern="^(http|https)$")
    ip_address: Optional[str] = None
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    username: Optional[str] = None
    password: Optional[str] = None
    is_enabled: Optional[bool] = None
    poll_interval_sec: Optional[int] = Field(default=None, ge=15, le=86400)


class DeviceTestRequest(BaseModel):
    protocol: str = "http"
    ip_address: str
    port: int = 80
    username: str = "admin"
    password: str


class DeviceResponse(BaseModel):
    id: int
    name: str
    branch_name: Optional[str]
    protocol: str
    ip_address: str
    port: int
    username: str
    serial_number: Optional[str]
    device_type: Optional[str]
    hardware_version: Optional[str]
    is_enabled: bool
    poll_interval_sec: int
    is_online: bool
    last_heartbeat_at: Optional[datetime]
    heartbeat_latency_ms: Optional[int]
    clock_drift_sec: Optional[int]
    last_punch_sync_at: Optional[datetime]
    last_punch_sync_count: int
    last_record_cursor_at: Optional[datetime]
    last_error: Optional[str]

    model_config = {"from_attributes": True}


class EnrollCardRequest(BaseModel):
    device_ids: List[int] = Field(..., min_length=1)
    user_id: str
    card_name: str
    card_no: str
    password: str = "123456"


class TerminalUserCreateRequest(BaseModel):
    username: str
    password: str
    group: str = "user"
    sharable: bool = True
    reserved: bool = False
    memo: str = ""


class SetTimeRequest(BaseModel):
    sync_to_server: bool = True
    custom_datetime: Optional[str] = None  # Format: 'YYYY-MM-DD HH:MM:SS'


class ConfigUpdateRequest(BaseModel):
    params: Dict[str, Any]


class SyncTriggerRequest(BaseModel):
    lookback_days: Optional[int] = Field(default=None, ge=1, le=365)
