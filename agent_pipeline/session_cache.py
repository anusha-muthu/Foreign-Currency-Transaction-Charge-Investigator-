import time
from collections import OrderedDict
from copy import deepcopy
from threading import RLock


class SessionCache:
    def __init__(self, ttl_seconds=1800, max_entries=500):
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._items = OrderedDict()
        self._lock = RLock()

    def get(self, session_id):
        with self._lock:
            item = self._items.get(session_id)
            if item is None:
                return None

            expires_at, session = item
            if time.monotonic() >= expires_at:
                del self._items[session_id]
                return None

            self._items.move_to_end(session_id)
            return deepcopy(session)

    def set(self, session_id, session):
        now = time.monotonic()

        with self._lock:
            # Remove expired entries.
            for key, (expiry, _) in list(self._items.items()):
                if now >= expiry:
                    del self._items[key]

            self._items[session_id] = (
                now + self.ttl_seconds,
                deepcopy(session),
            )
            self._items.move_to_end(session_id)

            # Keep memory use bounded.
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)

    def delete(self, session_id):
        with self._lock:
            self._items.pop(session_id, None)