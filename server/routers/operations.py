import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.db import get_db
from server.models import Device, DeviceEmployee
from server.schemas import (
    ConfigUpdateRequest,
    EnrollCardRequest,
    SetTimeRequest,
    TerminalUserCreateRequest,
)
from server.security import get_current_admin, require_operator, require_superadmin
from server.services.device_manager import device_pool
from server.services.workers import log_audit

router = APIRouter(prefix="/api/operations", tags=["All Dahua Device Operations"])


def _get_device_or_404(db: Session, device_id: int) -> Device:
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


# 1. System Info
@router.get("/{device_id}/system-info")
def op_get_system_info(
    device_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    device = _get_device_or_404(db, device_id)
    lock = device_pool.get_device_lock(device_id)
    with lock:
        try:
            client = device_pool.get_client(device)
            info = client.get_system_info()
            sn = client.get_serial_number().get("sn")
            device.serial_number = sn or device.serial_number
            device.device_type = info.get("device_type") or device.device_type
            device.hardware_version = info.get("hardware_version") or device.hardware_version
            db.commit()
            return {"device_id": device_id, "serial_number": sn, "system_info": info}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


# 2. System Time Get / Set / Bulk Sync
@router.get("/{device_id}/time")
def op_get_time(
    device_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            t = device_pool.get_client(device).get_system_time()
            return {
                "device_time": t["raw_time"],
                "server_local_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/{device_id}/time")
def op_set_time(
    device_id: int,
    payload: SetTimeRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_operator),
):
    device = _get_device_or_404(db, device_id)
    target_dt = (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if payload.sync_to_server or not payload.custom_datetime
        else payload.custom_datetime
    )
    with device_pool.get_device_lock(device_id):
        try:
            res = device_pool.get_client(device).set_system_time(target_dt)
            device.clock_drift_sec = 0
            db.commit()
            log_audit(
                db,
                operation="SET_SYSTEM_TIME",
                status="SUCCESS",
                details=f"Set device clock to {target_dt}",
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


# 3. Device Configurations (general, basic, record, language, network)
@router.get("/{device_id}/config/{section}")
def op_get_config(
    device_id: int,
    section: str,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            cfg = device_pool.get_client(device).get_config_section(section)
            return {"section": section, "config": cfg}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.put("/{device_id}/config/{section}")
def op_set_config(
    device_id: int,
    section: str,
    payload: ConfigUpdateRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_operator),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            client = device_pool.get_client(device)
            if section.lower() == "language" and "Language" in payload.params:
                res = client.set_language_config(str(payload.params["Language"]))
            else:
                res = client.set_config_section(section, payload.params)
            log_audit(
                db,
                operation=f"SET_CONFIG_{section.upper()}",
                status="SUCCESS",
                details=json.dumps(payload.params),
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


# 4. Terminal System Users (userManager.cgi)
@router.get("/{device_id}/terminal-users")
def op_list_terminal_users(
    device_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            return {"users": device_pool.get_client(device).get_user_info_all()}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/{device_id}/terminal-users")
def op_add_terminal_user(
    device_id: int,
    payload: TerminalUserCreateRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_superadmin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            res = device_pool.get_client(device).add_user(
                username=payload.username,
                password=payload.password,
                group=payload.group,
                sharable=payload.sharable,
                reserved=payload.reserved,
                memo=payload.memo,
            )
            log_audit(
                db,
                operation="ADD_TERMINAL_USER",
                status="SUCCESS",
                details=f"Added terminal account '{payload.username}' (group={payload.group})",
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.delete("/{device_id}/terminal-users/{username}")
def op_delete_terminal_user(
    device_id: int,
    username: str,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_superadmin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            res = device_pool.get_client(device).delete_user(username)
            log_audit(
                db,
                operation="DELETE_TERMINAL_USER",
                status="WARNING",
                details=f"Deleted terminal account '{username}'",
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


# 5. Biometric / Access Card Enrollment (Single or Multi-Device Fleet Push)
@router.get("/{device_id}/cards")
def op_list_enrolled_cards(
    device_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            return {"cards": device_pool.get_client(device).list_enrolled_cards()}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/enroll")
def op_enroll_card_multi_device(
    payload: EnrollCardRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_operator),
):
    results = []
    succeeded_ids = []

    for dev_id in payload.device_ids:
        device = db.get(Device, dev_id)
        if not device:
            results.append({"device_id": dev_id, "status": "ERROR", "error": "Device not found"})
            continue

        with device_pool.get_device_lock(dev_id):
            try:
                res = device_pool.get_client(device).enroll_new_user(
                    card_name=payload.card_name,
                    card_no=payload.card_no,
                    user_id=payload.user_id,
                    password=payload.password,
                )
                succeeded_ids.append(dev_id)
                results.append({"device_id": dev_id, "device_name": device.name, "status": "SUCCESS", "response": res})
                log_audit(
                    db,
                    operation="ENROLL_USER_CARD",
                    status="SUCCESS",
                    details=f"Enrolled {payload.card_name} (UserID={payload.user_id}, Card={payload.card_no})",
                    actor=admin["sub"],
                    device_id=device.id,
                    device_name=device.name,
                )
            except Exception as exc:
                results.append({"device_id": dev_id, "device_name": device.name, "status": "ERROR", "error": str(exc)})
                log_audit(
                    db,
                    operation="ENROLL_USER_CARD",
                    status="ERROR",
                    details=f"Failed enrolling {payload.user_id}: {exc}",
                    actor=admin["sub"],
                    device_id=device.id,
                    device_name=device.name,
                )

    emp = db.execute(select(DeviceEmployee).where(DeviceEmployee.user_id == payload.user_id)).scalar_one_or_none()
    if not emp:
        emp = DeviceEmployee(
            user_id=payload.user_id,
            card_name=payload.card_name,
            card_no=payload.card_no,
            pin_password=payload.password,
            synced_devices_json=json.dumps(succeeded_ids),
        )
        db.add(emp)
    else:
        existing_ids = set(json.loads(emp.synced_devices_json or "[]"))
        existing_ids.update(succeeded_ids)
        emp.card_name = payload.card_name
        emp.card_no = payload.card_no
        emp.pin_password = payload.password
        emp.synced_devices_json = json.dumps(sorted(existing_ids))
    db.commit()

    return {"user_id": payload.user_id, "results": results}


@router.delete("/{device_id}/cards/{rec_no}")
def op_delete_enrolled_card(
    device_id: int,
    rec_no: int,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_operator),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            res = device_pool.get_client(device).delete_enrolled_card(rec_no)
            log_audit(
                db,
                operation="DELETE_CARD",
                status="WARNING",
                details=f"Removed card recno={rec_no}",
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


# 6. Direct Hardware Attendance Log Query (Live inspect without DB)
@router.get("/{device_id}/live-logs")
def op_fetch_live_device_logs(
    device_id: int,
    card_no: Optional[str] = Query(default=None),
    start_time: Optional[datetime] = Query(default=None),
    end_time: Optional[datetime] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            records = device_pool.get_client(device).fetch_attendance_logs(
                start_time=start_time,
                end_time=end_time,
                card_no=card_no,
                max_records=limit,
            )
            return {"count": len(records), "records": records}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


# 7. Power Operations (Reboot / Shutdown)
@router.post("/{device_id}/reboot")
def op_reboot_device(
    device_id: int,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_superadmin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            res = device_pool.get_client(device).reboot_device()
            log_audit(
                db,
                operation="REBOOT_DEVICE",
                status="WARNING",
                details="Remote reboot command issued",
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/{device_id}/shutdown")
def op_shutdown_device(
    device_id: int,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_superadmin),
):
    device = _get_device_or_404(db, device_id)
    with device_pool.get_device_lock(device_id):
        try:
            res = device_pool.get_client(device).shutdown_device()
            device.is_online = False
            db.commit()
            log_audit(
                db,
                operation="SHUTDOWN_DEVICE",
                status="WARNING",
                details="Remote shutdown command issued",
                actor=admin["sub"],
                device_id=device.id,
                device_name=device.name,
            )
            return res
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
