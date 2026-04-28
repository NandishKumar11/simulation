"""Event log + Socket.IO broadcaster. Keeps message history bounded."""
from collections import deque
from datetime import datetime
from threading import RLock


class EventLog:
    def __init__(self, socketio, max_entries=500):
        self.socketio = socketio
        self._lock = RLock()
        self.entries = deque(maxlen=max_entries)

    def _now(self):
        return datetime.utcnow().strftime("%H:%M:%S.%f")[:-3]

    def info(self, text):
        with self._lock:
            entry = {"ts": self._now(), "kind": "info", "text": text}
            self.entries.append(entry)
        self.socketio.emit("log", entry)

    def message(self, src, dst, advertisement):
        # Pretty-print with poison reverse markers
        from router import INFINITY
        parts = []
        for d, c in sorted(advertisement.items()):
            parts.append(f"{d}:{'∞' if c >= INFINITY else c}")
        text = f"{src} → {dst}  DV {{{', '.join(parts)}}}"
        with self._lock:
            entry = {
                "ts": self._now(),
                "kind": "msg",
                "src": src,
                "dst": dst,
                "advertisement": advertisement,
                "text": text,
            }
            self.entries.append(entry)
        self.socketio.emit("message", entry)
        self.socketio.emit("log", entry)

    def history(self):
        with self._lock:
            return list(self.entries)
