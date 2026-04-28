"""Network topology: nodes, bidirectional weighted links, with link failure support."""
from threading import RLock


class Topology:
    INFINITY = 16  # RIP convention: 16 = unreachable

    def __init__(self):
        self._lock = RLock()
        self.nodes = set()                 # set[str]
        self.links = {}                    # frozenset({a,b}) -> {"cost": int, "up": bool}
        self.positions = {}                # node -> {"x": int, "y": int}

    # ---------- node ops ----------
    def add_node(self, node, x=300, y=200):
        with self._lock:
            self.nodes.add(node)
            self.positions.setdefault(node, {"x": x, "y": y})

    def remove_node(self, node):
        with self._lock:
            if node not in self.nodes:
                return
            self.nodes.discard(node)
            self.positions.pop(node, None)
            for key in list(self.links.keys()):
                if node in key:
                    self.links.pop(key)

    # ---------- link ops ----------
    def _key(self, a, b):
        return frozenset((a, b))

    def add_link(self, a, b, cost=1):
        with self._lock:
            if a == b or a not in self.nodes or b not in self.nodes:
                return False
            self.links[self._key(a, b)] = {"cost": int(cost), "up": True}
            return True

    def remove_link(self, a, b):
        with self._lock:
            self.links.pop(self._key(a, b), None)

    def set_link_state(self, a, b, up):
        with self._lock:
            link = self.links.get(self._key(a, b))
            if link is None:
                return False
            link["up"] = bool(up)
            return True

    def neighbors(self, node):
        """Return list of (neighbor, cost) for currently UP links."""
        with self._lock:
            out = []
            for key, meta in self.links.items():
                if node in key and meta["up"]:
                    other = next(n for n in key if n != node)
                    out.append((other, meta["cost"]))
            return out

    def link_cost(self, a, b):
        with self._lock:
            link = self.links.get(self._key(a, b))
            if link is None or not link["up"]:
                return self.INFINITY
            return link["cost"]

    def snapshot(self):
        with self._lock:
            return {
                "nodes": sorted(self.nodes),
                "links": [
                    {
                        "a": sorted(list(k))[0],
                        "b": sorted(list(k))[1],
                        "cost": v["cost"],
                        "up": v["up"],
                    }
                    for k, v in self.links.items()
                ],
                "positions": {n: dict(p) for n, p in self.positions.items()},
            }
