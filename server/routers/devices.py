import time
from datetime import timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.db import get_db
from server.models import AttendancePunch, Device, DeviceAuditLog, utcnow_naive
from server.schemas import (
    DeviceCreateRequest,
    DeviceResponse,
    DeviceTestRequest,
    DeviceUpdateRequest,
    SyncTriggerRequest,
)
from server.sdk.dahua_adapter import EnhancedDahuaClient
from server.security import encrypt_secret, get_current_admin, require_operator, require_superadmin
from server.services.device_manager import device_pool
from server.services.workers import fleet_executor, log_audit, ping_single_device, sync_single_device_punches

router = APIRouter(prefix="/api", tags=["Devices & Fleet Dashboard"])


@router.get("/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db), _: dict = Depends(get_current_admin)):
    devices = db.execute(select(Device).order_by(Device.name)).scalars().all()
    total_devices = len(devices)
    enabled_devices = sum(1 for d in devices if d.is_enabled)
    online_devices = sum(1 for d in devices if d.is_enabled and d.is_online)
    offline_devices = enabled_devices - online_devices

    now_utc = utcnow_naive()
    start_of_day = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    last_24h = now_utc - timedelta(hours=24)

    punches_today = db.execute(
        select(func.count(AttendancePunch.id)).where(AttendancePunch.punch_time >= start_of_day)
    ).scalar() or 0

    total_punches = db.execute(select(func.count(AttendancePunch.id))).scalar() or 0

    errors_24h = db.execute(
        select(func.count(DeviceAuditLog.id)).where(
            DeviceAuditLog.status == "ERROR",
            DeviceAuditLog.created_at >= last_24h,
        )
    ).scalar() or 0

    return {
        "kpis": {
            "total_devices": total_devices,
            "enabled_devices": enabled_devices,
            "online_devices": online_devices,
            "offline_devices": offline_devices,
            "punches_today": punches_today,
            "total_punches": total_punches,
            "errors_24h": errors_24h,
        },
        "devices": [DeviceResponse.model_validate(d).model_dump() for d in devices],
    }


@router.get("/devices", response_model=List[DeviceResponse])
def list_devices(db: Session = Depends(get_db), _: dict = Depends(get_current_admin)):
    return db.execute(select(Device).order_by(Device.id)).scalars().all()


@router.post("/devices/test-connection")
def test_device_connection(payload: DeviceTestRequest, _: dict = Depends(require_operator)):
    client = EnhancedDahuaClient(
        protocol=payload.protocol,
        ip_address=payload.ip_address,
        port=payload.port,
        username=payload.username,
        password=payload.password,
    )
    try:
        t0 = time.perf_counter()
        sn = client.get_serial_number().get("sn")
        dtype = client.get_device_type().get("type")
        hw = client.get_hardware_version().get("version")
        dev_time = client.get_system_time().get("raw_time")
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "connected": True,
            "latency_ms": latency_ms,
            "serial_number": sn,
            "device_type": dtype,
            "hardware_version": hw,
            "device_time": dev_time,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Connection failed: {exc}") from exc
    finally:
        client.close()


@router.post("/devices", response_model=DeviceResponse)
def create_device(
    payload: DeviceCreateRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_operator),
):
    device = Device(
        name=payload.name,
        branch_name=payload.branch_name,
        protocol=payload.protocol,
        ip_address=payload.ip_address,
        port=payload.port,
        username=payload.username,
        encrypted_password=encrypt_secret(payload.password),
        is_enabled=payload.is_enabled,
        poll_interval_sec=payload.poll_interval_sec,
    )
    db.add(device)
    db.commit()
    db.refresh(device)

    log_audit(
        db,
        operation="DEVICE_CREATE",
        status="SUCCESS",
        details=f"Registered device {device.name} ({device.ip_address}:{device.port})",
        actor=admin["sub"],
        device_id=device.id,
        device_name=device.name,
    )
    fleet_executor.submit(ping_single_device, device.id, False)
    return device


@router.put("/devices/{device_id}", response_model=DeviceResponse)
def update_device(
    device_id: int,
    payload: DeviceUpdateRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_operator),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    update_data = payload.model_dump(exclude_unset=True)
    if "password" in update_data:
        raw_pw = update_data.pop("password")
        if raw_pw:
            device.encrypted_password = encrypt_secret(raw_pw)

    for field, val in update_data.items():
        setattr(device, field, val)

    db.commit()
    db.refresh(device)
    device_pool.evict(device_id)

    log_audit(
        db,
        operation="DEVICE_UPDATE",
        status="SUCCESS",
        details=f"Updated settings for {device.name}",
        actor=admin["sub"],
        device_id=device.id,
        device_name=device.name,
    )
    return device


@router.delete("/devices/{device_id}")
def delete_device(
    device_id: int,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_superadmin),
):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    dev_name = device.name
    device_pool.evict(device_id)
    db.delete(device)
    db.commit()

    log_audit(
        db,
        operation="DEVICE_DELETE",
        status="WARNING",
        details=f"Deleted device {dev_name}",
        actor=admin["sub"],
        device_id=device_id,
        device_name=dev_name,
    )
    return {"deleted": True, "device_id": device_id}


@router.post("/devices/{device_id}/ping")
def manual_ping_device(device_id: int, _: dict = Depends(get_current_admin)):
    return ping_single_device(device_id, blocking=True)


@router.post("/devices/{device_id}/sync")
def manual_sync_device(
    device_id: int,
    payload: SyncTriggerRequest = SyncTriggerRequest(),
    admin: dict = Depends(require_operator),
):
    return sync_single_device_punches(
        device_id=device_id,
        lookback_days=payload.lookback_days,
        actor=admin["sub"],
        blocking=True,
    )


@router.post("/devices/sync-all")
def manual_sync_all(db: Session = Depends(get_db), admin: dict = Depends(require_operator)):
    ids = [r[0] for r in db.execute(select(Device.id).where(Device.is_enabled == True)).all()]
    for dev_id in ids:
        fleet_executor.submit(sync_single_device_punches, dev_id, None, admin["sub"], False)
    return {"queued_devices": len(ids), "device_ids": ids}
