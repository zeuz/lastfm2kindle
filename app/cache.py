import threading
import time


class Cache:
    """In-memory cache with expiration and a maximum size."""

    def __init__(self, max_size=100):
        self.max_size = max_size
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            expires, value = self._data.get(key, (0, None))
            return value if expires > time.monotonic() else None

    def set(self, key, value, seconds):
        with self._lock:
            self._data.pop(key, None)
            while len(self._data) >= self.max_size:
                self._data.pop(next(iter(self._data)))
            self._data[key] = (time.monotonic() + seconds, value)
