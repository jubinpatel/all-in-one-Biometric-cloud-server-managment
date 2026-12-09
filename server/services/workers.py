import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from server.config import settings
from server.db import SessionLocal
from server.models import AttendancePunch, Device, DeviceAuditLog, utcnow_naive
from server.services.device_manager import device_pool

logger = logging.getLogger("pydahua.workers")

fleet_executor = ThreadPoolExecutor(max_workers=settings.WORKER_THREADS, thread_name_prefix="dahua-fleet")
scheduler = BackgroundScheduler(timezone="UTC")


def log_audit(
    db,
    operation: str,
    status: str,
    details: str,
    actor: str = "system",
    device_id: Optional[int] = None,
    device_name: Optional[str] = None,
) -> None:
    entry = DeviceAuditLog(
        device_id=device_id,
        device_name=device_name,
        actor=actor,
        operation=operation,
        status=status,
        details=details[:4000] if details else None,
    )
    db.add(entry)
    db.commit()


def ping_single_device(device_id: int, blocking: bool = False) -> Dict[str, Any]:
    lock = device_pool.get_device_lock(device_id)
    if not lock.acquire(blocking=blocking):
        return {"device_id": device_id, "skipped": True, "reason": "Device busy with active operation"}

    db = SessionLocal()
    try:
        device = db.get(Device, device_id)
        if not device:
            return {"device_id": device_id, "online": False, "error": "Device not found"}

        client = device_pool.get_client(device)
        t0 = time.perf_counter()
        time_info = client.get_system_time()
        latency_ms = int((time.perf_counter() - t0) * 1000)

        if not device.serial_number:
            try:
                device.serial_number = client.get_serial_number().get("sn")
                device.device_type = client.get_device_type().get("type")
                device.hardware_version = client.get_hardware_version().get("version")
            except Exception:
                pass

        now_utc = utcnow_naive()
        drift_sec: Optional[int] = None
        if time_info.get("parsed"):
            # Compare against server local wall-clock time since Dahua devices typically store local time
            local_now = datetime.now().replace(microsecond=0)
            drift_sec = int((time_info["parsed"] - local_now).total_seconds())

        device.is_online = True
        device.last_heartbeat_at = now_utc
        device.heartbeat_latency_ms = latency_ms
        device.clock_drift_sec = drift_sec
        device.last_error = None
        db.commit()

        return {
            "device_id": device.id,
            "online": True,
            "latency_ms": latency_ms,
            "clock_drift_sec": drift_sec,
            "device_time": time_info.get("raw_time"),
            "last_heartbeat_at": device.last_heartbeat_at.isoformat(),
        }
    except Exception as exc:
        db.rollback()
        device = db.get(Device, device_id)
        if device:
            device.is_online = False
            device.last_error = f"Heartbeat failed: {str(exc)[:500]}"
            db.commit()
        return {"device_id": device_id, "online": False, "error": str(exc)}
    finally:
        db.close()
        lock.release()


def sync_single_device_punches(
    device_id: int,
    lookback_days: Optional[int] = None,
    actor: str = "scheduler",
    blocking: bool = False,
) -> Dict[str, Any]:
    lock = device_pool.get_device_lock(device_id)
    if not lock.acquire(blocking=blocking):
        return {"device_id": device_id, "skipped": True, "reason": "Sync already in progress"}

    db = SessionLocal()
    try:
        device = db.get(Device, device_id)
        if not device:
            return {"device_id": device_id, "error": "Device not found"}

        now_utc = utcnow_naive()
        if lookback_days is not None:
            start_window = now_utc - timedelta(days=lookback_days)
        elif device.last_record_cursor_at:
            # 5-minute overlap window ensures zero missed punches across clock boundaries
            start_window = device.last_record_cursor_at - timedelta(minutes=5)
        else:
            start_window = now_utc - timedelta(days=settings.DEFAULT_INITIAL_LOOKBACK_DAYS)

        end_window = now_utc + timedelta(days=1)
        client = device_pool.get_client(device)
        records = client.fetch_attendance_logs(start_time=start_window, end_time=end_window, max_records=2000)

        inserted_count = 0
        newest_punch: Optional[datetime] = device.last_record_cursor_at

        for rec in records:
            punch_dt: datetime = rec["punch_time"]
            if newest_punch is None or punch_dt > newest_punch:
                newest_punch = punch_dt

            exists = db.execute(
                select(AttendancePunch.id).where(
                    AttendancePunch.device_id == device.id,
                    AttendancePunch.card_no == rec["card_no"],
                    AttendancePunch.punch_time == punch_dt,
                    AttendancePunch.attendance_state == rec["attendance_state"],
                )
            ).scalar_one_or_none()
            if exists:
                continue

            try:
                with db.begin_nested():
                    db.add(
                        AttendancePunch(
                            device_id=device.id,
                            serial_number=device.serial_number,
                            user_id=rec["user_id"] or None,
                            card_no=rec["card_no"],
                            card_name=rec["card_name"] or None,
                            punch_time=punch_dt,
                            attendance_state=rec["attendance_state"],
                            verify_method=rec["verify_method"],
                            door_no=rec["door_no"],
                            raw_payload=json.dumps(rec["raw"]),
                            synced_at=now_utc,
                        )
                    )
                    db.flush()
                inserted_count += 1
            except IntegrityError:
                continue

        device.is_online = True
        device.last_heartbeat_at = now_utc
        device.last_punch_sync_at = now_utc
        device.last_punch_sync_count = inserted_count
        if newest_punch:
            device.last_record_cursor_at = newest_punch
        device.last_error = None
        db.commit()

        if inserted_count > 0 or actor != "scheduler":
            log_audit(
                db,
                operation="PUNCH_SYNC",
                status="SUCCESS",
                details=f"Fetched {len(records)} raw logs; inserted {inserted_count} new punches.",
                actor=actor,
                device_id=device.id,
                device_name=device.name,
            )

        return {
            "device_id": device.id,
            "device_name": device.name,
            "fetched": len(records),
            "inserted": inserted_count,
            "last_punch_sync_at": device.last_punch_sync_at.isoformat(),
        }
    except Exception as exc:
        db.rollback()
        device = db.get(Device, device_id)
        dev_name = device.name if device else f"Device#{device_id}"
        if device:
            device.is_online = False
            device.last_error = f"Punch sync failed: {str(exc)[:500]}"
            db.commit()
        log_audit(
            db,
            operation="PUNCH_SYNC",
            status="ERROR",
            details=str(exc),
            actor=actor,
            device_id=device_id,
            device_name=dev_name,
        )
        return {"device_id": device_id, "error": str(exc)}
    finally:
        db.close()
        lock.release()


def scheduled_fleet_heartbeat() -> None:
    db = SessionLocal()
    try:
        ids = [r[0] for r in db.execute(select(Device.id).where(Device.is_enabled == True)).all()]
    finally:
        db.close()
    for dev_id in ids:
        fleet_executor.submit(ping_single_device, dev_id, False)


def scheduled_fleet_punch_sync() -> None:
    now_utc = utcnow_naive()
    db = SessionLocal()
    try:
        devices = db.execute(select(Device).where(Device.is_enabled == True)).scalars().all()
        due_ids = []
        for d in devices:
            if not d.last_punch_sync_at:
                due_ids.append(d.id)
            else:
                elapsed = (now_utc - d.last_punch_sync_at).total_seconds()
                if elapsed >= max(15, d.poll_interval_sec - 5):
                    due_ids.append(d.id)
    finally:
        db.close()
    for dev_id in due_ids:
        fleet_executor.submit(sync_single_device_punches, dev_id, None, "scheduler", False)


def start_background_workers() -> None:
    if not scheduler.running:
        scheduler.add_job(
            scheduled_fleet_heartbeat,
            "interval",
            seconds=settings.HEARTBEAT_INTERVAL_SEC,
            id="fleet_heartbeat",
            replace_existing=True,
        )
        scheduler.add_job(
            scheduled_fleet_punch_sync,
            "interval",
            seconds=min(30, settings.PUNCH_SYNC_INTERVAL_SEC),
            id="fleet_punch_sync",
            replace_existing=True,
        )
        scheduler.start()
        logger.info("Started multi-device heartbeat & punch sync scheduler.")


def stop_background_workers() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
    fleet_executor.shutdown(wait=False)
