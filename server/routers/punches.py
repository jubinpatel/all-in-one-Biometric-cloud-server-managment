import csv
import io
import json
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.config import settings
from server.db import get_db
from server.models import AttendancePunch, Device, DeviceAuditLog, DeviceEmployee, utcnow_naive
from server.security import get_current_admin

router = APIRouter(prefix="/api", tags=["MSSQL Punches, Employees & Audit"])


@router.get("/punches")
def list_punches(
    device_id: Optional[int] = None,
    card_no: Optional[str] = None,
    user_id: Optional[str] = None,
    attendance_state: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    stmt = select(AttendancePunch, Device.name.label("device_name"), Device.branch_name).join(
        Device, Device.id == AttendancePunch.device_id
    )
    count_stmt = select(func.count(AttendancePunch.id))

    filters = []
    if device_id:
        filters.append(AttendancePunch.device_id == device_id)
    if card_no:
        filters.append(AttendancePunch.card_no.ilike(f"%{card_no}%"))
    if user_id:
        filters.append(AttendancePunch.user_id.ilike(f"%{user_id}%"))
    if attendance_state:
        filters.append(AttendancePunch.attendance_state == attendance_state)
    if start_date:
        filters.append(AttendancePunch.punch_time >= start_date)
    if end_date:
        filters.append(AttendancePunch.punch_time <= end_date)

    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    total = db.execute(count_stmt).scalar() or 0
    rows = db.execute(
        stmt.order_by(desc(AttendancePunch.punch_time))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "id": p.id,
            "device_id": p.device_id,
            "device_name": dev_name,
            "branch_name": branch,
            "serial_number": p.serial_number,
            "user_id": p.user_id,
            "card_no": p.card_no,
            "card_name": p.card_name,
            "punch_time": p.punch_time,
            "attendance_state": p.attendance_state,
            "verify_method": p.verify_method,
            "door_no": p.door_no,
            "synced_at": p.synced_at,
        }
        for p, dev_name, branch in rows
    ]
    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/punches/export.csv")
def export_punches_csv(
    device_id: Optional[int] = None,
    card_no: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    stmt = select(AttendancePunch, Device.name.label("device_name"), Device.branch_name).join(
        Device, Device.id == AttendancePunch.device_id
    )
    if device_id:
        stmt = stmt.where(AttendancePunch.device_id == device_id)
    if card_no:
        stmt = stmt.where(AttendancePunch.card_no.ilike(f"%{card_no}%"))
    if start_date:
        stmt = stmt.where(AttendancePunch.punch_time >= start_date)
    if end_date:
        stmt = stmt.where(AttendancePunch.punch_time <= end_date)

    rows = db.execute(stmt.order_by(desc(AttendancePunch.punch_time)).limit(25000)).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "PunchID",
            "PunchTime",
            "UserID",
            "CardNo",
            "EmployeeName",
            "State",
            "Method",
            "DeviceName",
            "Branch",
            "SerialNumber",
            "SyncedAtUTC",
        ]
    )
    for p, dev_name, branch in rows:
        writer.writerow(
            [
                p.id,
                p.punch_time.isoformat(sep=" "),
                p.user_id or "",
                p.card_no,
                p.card_name or "",
                p.attendance_state,
                p.verify_method or "",
                dev_name,
                branch or "",
                p.serial_number or "",
                p.synced_at.isoformat(sep=" "),
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=dahua_attendance_punches.csv"},
    )


@router.get("/employees")
def list_staged_employees(db: Session = Depends(get_db), _: dict = Depends(get_current_admin)):
    emps = db.execute(select(DeviceEmployee).order_by(DeviceEmployee.user_id)).scalars().all()
    return [
        {
            "id": e.id,
            "user_id": e.user_id,
            "card_name": e.card_name,
            "card_no": e.card_no,
            "synced_device_ids": json.loads(e.synced_devices_json or "[]"),
            "updated_at": e.updated_at,
        }
        for e in emps
    ]


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    logs = db.execute(select(DeviceAuditLog).order_by(desc(DeviceAuditLog.created_at)).limit(limit)).scalars().all()
    return [
        {
            "id": l.id,
            "device_id": l.device_id,
            "device_name": l.device_name,
            "actor": l.actor,
            "operation": l.operation,
            "status": l.status,
            "details": l.details,
            "created_at": l.created_at,
        }
        for l in logs
    ]


@router.post("/webhooks/dahua-push")
def inbound_dahua_push_webhook(
    payload: Dict[str, Any],
    x_webhook_token: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """Optional inbound receiver for Dahua terminals behind NAT/4G pushing HTTP events directly."""
    if settings.DAHUA_WEBHOOK_TOKEN and x_webhook_token != settings.DAHUA_WEBHOOK_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid webhook token")

    sn = payload.get("SerialNumber") or payload.get("sn")
    device = None
    if sn:
        device = db.execute(select(Device).where(Device.serial_number == sn)).scalar_one_or_none()
    if not device and payload.get("device_id"):
        device = db.get(Device, int(payload["device_id"]))
    if not device:
        raise HTTPException(status_code=404, detail="Matching device not registered")

    now_utc = utcnow_naive()
    device.is_online = True
    device.last_heartbeat_at = now_utc

    card_no = str(payload.get("CardNo") or payload.get("card_no") or "")
    if card_no:
        punch_str = payload.get("PunchTime") or payload.get("CreateTime")
        punch_dt = datetime.fromisoformat(punch_str) if punch_str else now_utc
        state = str(payload.get("AttendanceState") or "CheckIn")
        try:
            with db.begin_nested():
                db.add(
                    AttendancePunch(
                        device_id=device.id,
                        serial_number=device.serial_number,
                        user_id=payload.get("UserID"),
                        card_no=card_no,
                        card_name=payload.get("CardName"),
                        punch_time=punch_dt,
                        attendance_state=state,
                        verify_method=payload.get("Method", "PushEvent"),
                        door_no=str(payload.get("Door", "1")),
                        raw_payload=json.dumps(payload),
                        synced_at=now_utc,
                    )
                )
                db.flush()
            device.last_punch_sync_at = now_utc
            device.last_punch_sync_count = 1
        except IntegrityError:
            pass
    db.commit()
    return {"received": True, "device_id": device.id}
