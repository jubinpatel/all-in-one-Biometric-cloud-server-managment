import threading
from typing import Dict, Tuple

from server.models import Device
from server.sdk.dahua_adapter import EnhancedDahuaClient
from server.security import decrypt_secret


class DeviceConnectionPool:
    """Thread-safe cache of EnhancedDahuaClient sessions and per-device execution locks."""

    def __init__(self) -> None:
        self._pool_lock = threading.Lock()
        self._clients: Dict[int, Tuple[str, EnhancedDahuaClient]] = {}
        self._device_locks: Dict[int, threading.RLock] = {}

    def get_device_lock(self, device_id: int) -> threading.RLock:
        with self._pool_lock:
            if device_id not in self._device_locks:
                self._device_locks[device_id] = threading.RLock()
            return self._device_locks[device_id]

    def get_client(self, device: Device) -> EnhancedDahuaClient:
        plain_pw = decrypt_secret(device.encrypted_password)
        fingerprint = f"{device.protocol}://{device.username}:{plain_pw}@{device.ip_address}:{device.port}"

        with self._pool_lock:
            cached = self._clients.get(device.id)
            if cached and cached[0] == fingerprint:
                return cached[1]
            if cached:
                try:
                    cached[1].close()
                except Exception:
                    pass
            client = EnhancedDahuaClient(
                protocol=device.protocol,
                ip_address=device.ip_address,
                port=device.port,
                username=device.username,
                password=plain_pw,
            )
            self._clients[device.id] = (fingerprint, client)
            return client

    def evict(self, device_id: int) -> None:
        with self._pool_lock:
            cached = self._clients.pop(device_id, None)
            if cached:
                try:
                    cached[1].close()
                except Exception:
                    pass


device_pool = DeviceConnectionPool()
