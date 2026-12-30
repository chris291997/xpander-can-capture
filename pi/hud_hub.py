"""Latest value of every HUD field, and a live outbox per connected screen.

Sources call Hub.update({field: value}). Each screen (Client) gets only the fields whose value
changed. On/off and text values go out at once. A number goes out at once too, unless that screen
was sent the same field less than min_gap ago; then only the newest value is sent when the gap is
over (so a first move is never delayed, only bursts are thinned).
"""
import json
import threading
import time


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def format_sse(event, data):
    """One Server-Sent Events message; with no event and no data, a keep-alive comment."""
    if event is None and data is None:
        return b": keep-alive\n\n"
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


class Client:
    def __init__(self, hub):
        self.hub = hub
        self.cond = threading.Condition()
        self.pending = {}     # field -> value, ready to send
        self.held = {}        # field -> value, waiting for its gap to pass
        self.due = {}         # field -> time the held value may go
        self.last_sent = {}   # field -> time it was last sent
        self.set_at = {}      # field -> time of the update behind the queued value
        self.last_read = hub.clock()
        self.waiting = False  # inside cond.wait: quiet, not stuck
        self.dropped = False
        self.seq = 0          # batches sent to this screen: 1, 2, 3 ... a gap means one was lost

    def offer(self, field, value, now):
        with self.cond:
            self.set_at[field] = now
            last = self.last_sent.get(field)
            if is_number(value) and last is not None and now - last < self.hub.min_gap:
                self.held[field] = value
                self.due[field] = last + self.hub.min_gap
                self.pending.pop(field, None)
            else:
                self.pending[field] = value
                self.held.pop(field, None)
                self.due.pop(field, None)
            self.cond.notify()

    def has_pending(self):
        return bool(self.pending or self.held)

    def _release_due(self, now):
        for f in [f for f, t in self.due.items() if t <= now]:
            self.pending[f] = self.held.pop(f)
            self.set_at[f] = self.due.pop(f)  # lag counts from when it was allowed to go, not the hold

    def next_batch(self, timeout):
        """The next batch of changes, or None if nothing was due within timeout seconds."""
        clock = self.hub.clock
        end = clock() + timeout
        with self.cond:
            self.last_read = clock()
            while True:
                now = clock()
                self._release_due(now)
                if self.pending:
                    values, self.pending = self.pending, {}
                    lag = max(now - self.set_at.get(f, now) for f in values)
                    for f in values:
                        self.last_sent[f] = now
                    self.last_read = now
                    self.seq += 1
                    return {"seq": self.seq, "values": values, "lag_ms": round(lag * 1000, 3)}
                left = end - now
                if left <= 0 or self.dropped:
                    return None
                if self.due:
                    left = min(left, max(0.0, min(self.due.values()) - now))
                self.waiting = True
                try:
                    self.cond.wait(left if left > 0 else 0.001)
                finally:
                    self.waiting = False


class Hub:
    def __init__(self, clock=time.monotonic, min_gap=0.05, idle_drop=10.0):
        self.clock, self.min_gap, self.idle_drop = clock, min_gap, idle_drop
        self.lock = threading.Lock()
        self.values, self.times = {}, {}
        self._clients = []
        self.seq = 0


    def update(self, values):
        now = self.clock()
        with self.lock:
            changed = {}
            for k, v in values.items():
                self.times[k] = now
                old = self.values.get(k, ...)
                if old is ... or old != v or type(old) is not type(v):
                    self.values[k] = v
                    changed[k] = v
            if changed:
                self.seq += 1   # version of the whole state, for /api/state
            clients = list(self._clients)
        for c in clients:
            # only a screen stuck writing counts as idle; one waiting quietly for news is fine
            if c.has_pending() and not c.waiting and now - c.last_read > self.idle_drop:
                self._drop(c)
                continue
            for k, v in changed.items():
                c.offer(k, v, now)

    def _drop(self, c):
        with c.cond:
            c.dropped = True
            c.cond.notify()
        self.unsubscribe(c)

    def snapshot(self):
        now = self.clock()
        with self.lock:
            return {"seq": self.seq, "t": time.time(), "values": dict(self.values),
                    "updated": {k: round(now - t, 3) for k, t in self.times.items()}}

    def subscribe(self):
        c = Client(self)
        with self.lock:
            self._clients.append(c)
        return c

    def unsubscribe(self, c):
        with self.lock:
            if c in self._clients:
                self._clients.remove(c)

    def clients(self):
        with self.lock:
            return len(self._clients)
