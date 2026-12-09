import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
from requests.auth import HTTPDigestAuth

from server.config import settings

try:
    from pydahua import DahuaAPI as BasePyDahuaAPI  # Existing repo SDK if present
except Exception:
    BasePyDahuaAPI = None


def parse_dahua_kv(raw_text: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for line in raw_text.splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        k, v = line.split("=", 1)
        result[k.strip()] = v.strip()
    return result


def parse_dahua_indexed_records(raw_text: str, prefix: str = "records") -> List[Dict[str, str]]:
    grouped: Dict[int, Dict[str, str]] = {}
    pattern = re.compile(rf"^{re.escape(prefix)}\[(\d+)\]\.(.+?)=(.*)$")
    for line in raw_text.splitlines():
        line = line.strip()
        match = pattern.match(line)
        if match:
            idx = int(match.group(1))
            field_name = match.group(2).strip()
            val = match.group(3).strip()
            grouped.setdefault(idx, {})[field_name] = val
    return [grouped[i] for i in sorted(grouped.keys())]


class EnhancedDahuaClient:
    """
    Production multi-device wrapper for Dahua Biometric & Access Control CGI endpoints.
    Reuses persistent HTTP Digest Auth sessions with strict connect/read timeouts,
    while maintaining full compatibility with pydahua.DahuaAPI methods.
    """

    ATTENDANCE_STATE_MAP = {
        "0": "Normal",
        "1": "CheckIn",
        "2": "CheckOut",
        "3": "BreakOut",
        "4": "BreakIn",
        "5": "OvertimeIn",
        "6": "OvertimeOut",
    }

    VERIFY_METHOD_MAP = {
        "0": "Password",
        "1": "Card",
        "2": "Card+Password",
        "3": "Password+Card",
        "4": "Remote",
        "5": "Button",
        "6": "Fingerprint",
        "7": "Card+Fingerprint",
        "8": "Password+Fingerprint",
        "15": "Face",
        "16": "Face+Password",
        "17": "Face+Card",
    }

    def __init__(
        self,
        protocol: str,
        ip_address: str,
        port: int,
        username: str,
        password: str,
        timeout: Optional[Tuple[float, float]] = None,
    ):
        self.base_url = f"{protocol}://{ip_address}:{port}"
        self.username = username
        self.password = password
        self.timeout = timeout or (
            settings.DEVICE_CONNECT_TIMEOUT_SEC,
            settings.DEVICE_READ_TIMEOUT_SEC,
        )

        self.session = requests.Session()
        self.session.auth = HTTPDigestAuth(username, password)
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8, max_retries=1)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

        self._legacy_sdk = None
        if BasePyDahuaAPI is not None:
            try:
                self._legacy_sdk = BasePyDahuaAPI(
                    ip=self.base_url,
                    username=self.username,
                    password=self.password,
                )
            except Exception:
                self._legacy_sdk = None

    def close(self) -> None:
        self.session.close()

    def _cgi_get(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        url = f"{self.base_url}/cgi-bin/{path.lstrip('/')}"
        resp = self.session.get(url, params=params, timeout=self.timeout, verify=False)
        if resp.status_code == 401:
            raise PermissionError("HTTP 401 Unauthorized (check Dahua Digest Auth username/password)")
        resp.raise_for_status()
        return resp.text.strip()

    # ------------------------------------------------------------------
    # 1. System Info & Heartbeat Telemetry (magicBox.cgi)
    # ------------------------------------------------------------------
    def get_system_info(self) -> Dict[str, Any]:
        raw = self._cgi_get("magicBox.cgi", {"action": "getSystemInfo"})
        data = parse_dahua_kv(raw)
        data.setdefault("device_type", self.get_device_type().get("type", ""))
        data.setdefault("hardware_version", self.get_hardware_version().get("version", ""))
        return data

    def get_serial_number(self) -> Dict[str, str]:
        raw = self._cgi_get("magicBox.cgi", {"action": "getSerialNo"})
        kv = parse_dahua_kv(raw)
        return {"sn": kv.get("sn") or kv.get("serialNo") or raw}

    def get_device_type(self) -> Dict[str, str]:
        raw = self._cgi_get("magicBox.cgi", {"action": "getDeviceType"})
        kv = parse_dahua_kv(raw)
        return {"type": kv.get("type") or raw}

    def get_hardware_version(self) -> Dict[str, str]:
        raw = self._cgi_get("magicBox.cgi", {"action": "getHardwareVersion"})
        kv = parse_dahua_kv(raw)
        return {"version": kv.get("version") or raw}

    # ------------------------------------------------------------------
    # 2. Time & Localization (global.cgi / configManager.cgi)
    # ------------------------------------------------------------------
    def get_system_time(self) -> Dict[str, Any]:
        raw = self._cgi_get("global.cgi", {"action": "getCurrentTime"})
        kv = parse_dahua_kv(raw)
        time_str = kv.get("result") or raw.replace("result=", "").strip()
        parsed_dt: Optional[datetime] = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%d-%m-%Y %H:%M:%S"):
            try:
                parsed_dt = datetime.strptime(time_str, fmt)
                break
            except ValueError:
                continue
        return {"raw_time": time_str, "parsed": parsed_dt}

    def set_system_time(self, dt_str: str) -> Dict[str, Any]:
        # Dahua expects 'YYYY-MM-DD HH:MM:SS'
        raw = self._cgi_get("global.cgi", {"action": "setCurrentTime", "time": dt_str})
        return {"status": "OK" if "OK" in raw or raw == "" else raw, "applied_time": dt_str}

    def get_language_config(self) -> Dict[str, str]:
        raw = self._cgi_get("configManager.cgi", {"action": "getConfig", "name": "Language"})
        return parse_dahua_kv(raw)

    def set_language_config(self, language: str) -> Dict[str, str]:
        raw = self._cgi_get("configManager.cgi", {"action": "setConfig", "Language": language})
        return {"result": raw or "OK", "Language": language}

    # ------------------------------------------------------------------
    # 3. Device Configuration (General, Basic, Record)
    # ------------------------------------------------------------------
    def get_config_section(self, section_name: str) -> Dict[str, str]:
        mapping = {
            "general": "General",
            "basic": "Locales",
            "record": "Record",
            "network": "Network",
            "language": "Language",
        }
        dahua_name = mapping.get(section_name.lower(), section_name)
        raw = self._cgi_get("configManager.cgi", {"action": "getConfig", "name": dahua_name})
        return parse_dahua_kv(raw)

    def set_config_section(self, section_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        query_params: Dict[str, Any] = {"action": "setConfig"}
        for k, v in params.items():
            query_params[k] = v
        raw = self._cgi_get("configManager.cgi", query_params)
        return {"section": section_name, "result": raw or "OK"}

    # ------------------------------------------------------------------
    # 4. Terminal System Users (userManager.cgi)
    # ------------------------------------------------------------------
    def get_user_info_all(self) -> List[Dict[str, str]]:
        raw = self._cgi_get("userManager.cgi", {"action": "getUserInfoAll"})
        return parse_dahua_indexed_records(raw, prefix="users")

    def get_user_info(self, username: str) -> Dict[str, str]:
        raw = self._cgi_get("userManager.cgi", {"action": "getUserInfo", "name": username})
        return parse_dahua_kv(raw)

    def add_user(
        self,
        username: str,
        password: str,
        group: str = "user",
        sharable: bool = True,
        reserved: bool = False,
        memo: str = "",
    ) -> Dict[str, Any]:
        if self._legacy_sdk and hasattr(self._legacy_sdk, "add_user"):
            try:
                return self._legacy_sdk.add_user(
                    username=username,
                    password=password,
                    group=group,
                    sharable=sharable,
                    reserved=reserved,
                )
            except Exception:
                pass
        params = {
            "action": "addUser",
            "user.Name": username,
            "user.Password": password,
            "user.Group": group,
            "user.Sharable": str(sharable).lower(),
            "user.Reserved": str(reserved).lower(),
            "user.Memo": memo,
        }
        raw = self._cgi_get("userManager.cgi", params)
        return {"username": username, "result": raw or "OK"}

    def delete_user(self, username: str) -> Dict[str, Any]:
        raw = self._cgi_get("userManager.cgi", {"action": "deleteUser", "name": username})
        return {"username": username, "result": raw or "OK"}

    # ------------------------------------------------------------------
    # 5. Access Control & Biometric Card Enrollment
    # ------------------------------------------------------------------
    def enroll_new_user(
        self,
        card_name: str,
        card_no: str,
        user_id: str,
        password: str = "123456",
    ) -> Dict[str, Any]:
        if self._legacy_sdk and hasattr(self._legacy_sdk, "enroll_new_user"):
            try:
                res = self._legacy_sdk.enroll_new_user(
                    card_name=card_name,
                    card_no=card_no,
                    user_id=user_id,
                    password=password,
                )
                return {"result": res, "card_no": card_no, "user_id": user_id}
            except Exception:
                pass
        params = {
            "action": "insert",
            "name": "AccessControlCard",
            "CardName": card_name,
            "CardNo": card_no,
            "UserID": user_id,
            "Password": password,
            "CardStatus": 0,
            "CardType": 0,
            "Doors[0]": 0,
        }
        raw = self._cgi_get("recordUpdater.cgi", params)
        return {"result": raw or "OK", "card_no": card_no, "user_id": user_id}

    def list_enrolled_cards(self, count: int = 200) -> List[Dict[str, str]]:
        raw = self._cgi_get(
            "recordFinder.cgi",
            {"action": "find", "name": "AccessControlCard", "count": count},
        )
        return parse_dahua_indexed_records(raw, prefix="records")

    def delete_enrolled_card(self, rec_no: int) -> Dict[str, Any]:
        raw = self._cgi_get(
            "recordUpdater.cgi",
            {"action": "remove", "name": "AccessControlCard", "recno": rec_no},
        )
        return {"rec_no": rec_no, "result": raw or "OK"}

    # ------------------------------------------------------------------
    # 6. Windowed & Paginated Attendance Log Fetching (recordFinder.cgi)
    # ------------------------------------------------------------------
    def fetch_attendance_logs(
        self,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        card_no: Optional[str] = None,
        max_records: int = 1000,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {
            "action": "find",
            "name": "AccessControlCardRec",
            "count": max_records,
        }
        if start_time is not None:
            params["StartTime"] = int(start_time.replace(tzinfo=timezone.utc).timestamp())
        if end_time is not None:
            params["EndTime"] = int(end_time.replace(tzinfo=timezone.utc).timestamp())
        if card_no:
            params["condition.CardNo"] = card_no

        raw = self._cgi_get("recordFinder.cgi", params)
        raw_records = parse_dahua_indexed_records(raw, prefix="records")
        normalized: List[Dict[str, Any]] = []

        for rec in raw_records:
            create_ts = rec.get("CreateTime") or rec.get("create_time") or ""
            punch_dt: Optional[datetime] = None
            if create_ts.isdigit():
                punch_dt = datetime.fromtimestamp(int(create_ts), tz=timezone.utc).replace(tzinfo=None)
            else:
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                    try:
                        punch_dt = datetime.strptime(create_ts, fmt)
                        break
                    except ValueError:
                        continue
            if punch_dt is None:
                continue

            raw_state = str(rec.get("AttendanceState", rec.get("Status", "1")))
            state_label = self.ATTENDANCE_STATE_MAP.get(raw_state, raw_state or "CheckIn")

            raw_method = str(rec.get("Method", rec.get("Type", "")))
            method_label = self.VERIFY_METHOD_MAP.get(raw_method, raw_method or "Biometric/Card")

            normalized.append(
                {
                    "user_id": rec.get("UserID") or rec.get("user_id") or "",
                    "card_no": rec.get("CardNo") or rec.get("card_no") or rec.get("UserID") or "UNKNOWN",
                    "card_name": rec.get("CardName") or rec.get("card_name") or "",
                    "punch_time": punch_dt,
                    "attendance_state": state_label,
                    "verify_method": method_label,
                    "door_no": str(rec.get("Door", rec.get("door", "1"))),
                    "raw": rec,
                }
            )
        return normalized

    # ------------------------------------------------------------------
    # 7. Device Power Operations (magicBox.cgi)
    # ------------------------------------------------------------------
    def reboot_device(self) -> Dict[str, str]:
        raw = self._cgi_get("magicBox.cgi", {"action": "reboot"})
        return {"result": raw or "OK"}

    def shutdown_device(self) -> Dict[str, str]:
        raw = self._cgi_get("magicBox.cgi", {"action": "shutdown"})
        return {"result": raw or "OK"}
