"""
Simulator: orchestrates routers, the message bus, and periodic ticks.

The MessageBus is a tiny in-process model of the physical network: a router
calls bus.send(src, dst, payload), and the bus only delivers it if a direct
link between src and dst is currently UP. This is the 'real communication'
between routers — they don't share memory, they exchange messages.
"""
from threading import RLock
from collections import defaultdict, deque

from router import Router, INFINITY


class MessageBus:
    def __init__(self, topology, log):
        self.topology = topology
        self.log = log
        self._lock = RLock()
        self._inboxes = defaultdict(deque)  # router_name -> deque[(sender, adv)]
        self._dropped = 0

    def register(self, name):
        with self._lock:
            self._inboxes.setdefault(name, deque())

    def unregister(self, name):
        with self._lock:
            self._inboxes.pop(name, None)

    def send(self, src, dst, advertisement):
        # Deliver only if a direct UP link exists
        if self.topology.link_cost(src, dst) >= INFINITY:
            self._dropped += 1
            return False
        with self._lock:
            self._inboxes[dst].append((src, dict(advertisement)))
        return True

    def drain(self, name):
        with self._lock:
            msgs = list(self._inboxes[name])
            self._inboxes[name].clear()
            return msgs


class Simulator:
    def __init__(self, topology, socketio, log, tick_seconds=3.0):
        self.topology = topology
        self.socketio = socketio
        self.log = log
        self.tick_seconds = tick_seconds
        self.bus = MessageBus(topology, log)
        self._lock = RLock()
        self.routers = {}                 # name -> Router
        self.running = False
        self._tick_count = 0
        self._task = None

    # ---------- lifecycle ----------
    def build_routers(self):
        with self._lock:
            self.routers = {}
            for n in self.topology.nodes:
                self.bus.register(n)
                self.routers[n] = Router(n, self.topology, self.bus, self.log)

    def reset(self):
        with self._lock:
            self.running = False
            self._tick_count = 0
            self.build_routers()
        self.log.info("Simulator reset; routers reinitialized from direct neighbors.")
        self.broadcast_state()

    def start(self):
        with self._lock:
            if self.running:
                return
            self.running = True
        self.log.info(f"Simulation started (tick = {self.tick_seconds}s).")
        self._task = self.socketio.start_background_task(self._run_loop)

    def stop(self):
        with self._lock:
            self.running = False
        self.log.info("Simulation stopped.")

    def _run_loop(self):
        while True:
            with self._lock:
                if not self.running:
                    break
            self.step(reason="tick")
            self.socketio.sleep(self.tick_seconds)

    # ---------- one round ----------
    def step(self, reason="manual"):
        """One simulation round: every router sends, then every router processes inbox."""
        with self._lock:
            self._tick_count += 1
            tick = self._tick_count
            routers = list(self.routers.values())

        self.log.info(f"--- Tick {tick} ({reason}) ---")
        # 1. Send phase
        for r in routers:
            r.send_updates()

        # 2. Receive phase (ordered by name for reproducibility)
        any_change = False
        for r in sorted(routers, key=lambda x: x.name):
            for sender, adv in self.bus.drain(r.name):
                if r.receive(sender, adv):
                    any_change = True

        if any_change:
            self.log.info(f"Tick {tick}: routing tables changed.")
        else:
            self.log.info(f"Tick {tick}: converged (no changes).")
        self.broadcast_state()
        return any_change

    # ---------- topology mutations ----------
    def add_node(self, name, x=300, y=200):
        self.topology.add_node(name, x, y)
        with self._lock:
            self.bus.register(name)
            self.routers[name] = Router(name, self.topology, self.bus, self.log)
        self.log.info(f"Added node {name}.")
        self._notify_neighbors_topology_changed()
        self.broadcast_state()

    def remove_node(self, name):
        self.topology.remove_node(name)
        with self._lock:
            self.routers.pop(name, None)
            self.bus.unregister(name)
            for r in self.routers.values():
                # purge entries that referenced the removed node
                if name in r.table:
                    r.table.pop(name, None)
                for dest, entry in list(r.table.items()):
                    if entry["next_hop"] == name:
                        r.table[dest] = {"next_hop": name, "cost": INFINITY}
        self.log.info(f"Removed node {name}.")
        self._notify_neighbors_topology_changed()
        self.broadcast_state()

    def add_link(self, a, b, cost=1):
        ok = self.topology.add_link(a, b, cost)
        if ok:
            self.log.info(f"Link {a}—{b} added (cost {cost}).")
            self._notify_neighbors_topology_changed()
            self.broadcast_state()
        return ok

    def remove_link(self, a, b):
        self.topology.remove_link(a, b)
        self.log.info(f"Link {a}—{b} removed.")
        self._notify_neighbors_topology_changed()
        self.broadcast_state()

    def set_link_state(self, a, b, up):
        ok = self.topology.set_link_state(a, b, up)
        if ok:
            self.log.info(f"Link {a}—{b} {'recovered' if up else 'FAILED'}.")
            self._notify_neighbors_topology_changed()
            self.broadcast_state()
        return ok

    def _notify_neighbors_topology_changed(self):
        with self._lock:
            for r in self.routers.values():
                r.on_topology_change()

    # ---------- broadcast ----------
    def state_snapshot(self):
        with self._lock:
            return {
                "topology": self.topology.snapshot(),
                "tables": [r.snapshot() for r in self.routers.values()],
                "running": self.running,
                "tick": self._tick_count,
                "tick_seconds": self.tick_seconds,
            }

    def broadcast_state(self):
        snap = self.state_snapshot()
        self.socketio.emit("topology", snap["topology"])
        self.socketio.emit("routing_tables", {
            "tables": snap["tables"],
            "tick": snap["tick"],
        })
