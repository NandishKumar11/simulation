"""
Router: an independent logical node maintaining its own routing table.

Implements RIP-style Distance Vector Routing with:
  - hop count metric (cost 16 == unreachable / infinity)
  - split horizon WITH poison reverse
  - triggered updates on table change

A Router NEVER reads another router's table directly. All knowledge of the
network arrives through DV update messages received from neighbors over the
MessageBus (which models the actual links and drops messages on failed links).
"""
from threading import RLock
from copy import deepcopy

INFINITY = 16


class Router:
    def __init__(self, name, topology, bus, log):
        self.name = name
        self.topology = topology
        self.bus = bus
        self.log = log
        self._lock = RLock()
        # routing table: dest -> {"next_hop": str|None, "cost": int}
        self.table = {name: {"next_hop": name, "cost": 0}}
        # remember last cost we knew for each direct neighbor
        self._neighbor_costs = {}
        self._init_from_neighbors()

    # ---------- initialization ----------
    def _init_from_neighbors(self):
        with self._lock:
            for nbr, cost in self.topology.neighbors(self.name):
                self.table[nbr] = {"next_hop": nbr, "cost": cost}
                self._neighbor_costs[nbr] = cost

    def reinitialize(self):
        """Wipe table and reseed with self + current direct neighbors."""
        with self._lock:
            self.table = {self.name: {"next_hop": self.name, "cost": 0}}
            self._neighbor_costs = {}
            self._init_from_neighbors()

    # ---------- DV exchange ----------
    def build_advertisement_for(self, neighbor):
        """
        Build the distance vector to send to `neighbor`, applying split horizon
        with poison reverse: any route whose next_hop is `neighbor` is
        advertised with cost INFINITY (poisoned) so the neighbor cannot loop
        back through us.
        """
        with self._lock:
            adv = {}
            for dest, entry in self.table.items():
                if entry["next_hop"] == neighbor and dest != neighbor:
                    adv[dest] = INFINITY  # poison reverse
                else:
                    adv[dest] = min(entry["cost"], INFINITY)
            return adv

    def send_updates(self):
        """Send a DV advertisement to every currently-up neighbor."""
        for nbr, _cost in self.topology.neighbors(self.name):
            adv = self.build_advertisement_for(nbr)
            self.bus.send(self.name, nbr, adv)
            self.log.message(self.name, nbr, adv)

    def receive(self, sender, advertisement):
        """
        Apply Bellman-Ford update from `sender`'s advertisement.
        Returns True if our table changed (caller can trigger an update).
        """
        changed = False
        with self._lock:
            link_cost = self.topology.link_cost(self.name, sender)
            if link_cost >= INFINITY:
                # Link is down; ignore (message would not have arrived anyway)
                return False

            # Refresh our knowledge of this direct neighbor's link cost
            if self._neighbor_costs.get(sender) != link_cost:
                self._neighbor_costs[sender] = link_cost
                cur = self.table.get(sender)
                if cur is None or link_cost < cur["cost"]:
                    self.table[sender] = {"next_hop": sender, "cost": link_cost}
                    changed = True

            for dest, adv_cost in advertisement.items():
                if dest == self.name:
                    continue
                candidate = min(adv_cost + link_cost, INFINITY)
                cur = self.table.get(dest)

                if cur is None:
                    if candidate < INFINITY:
                        self.table[dest] = {"next_hop": sender, "cost": candidate}
                        changed = True
                elif cur["next_hop"] == sender:
                    # Forced update: trust our chosen next_hop's latest news,
                    # even if cost increases (this is how poison/failure spreads)
                    if cur["cost"] != candidate:
                        cur["cost"] = candidate
                        changed = True
                elif candidate < cur["cost"]:
                    self.table[dest] = {"next_hop": sender, "cost": candidate}
                    changed = True

            # Garbage-collect entries that became unreachable AND aren't us
            for dest in list(self.table.keys()):
                if dest != self.name and self.table[dest]["cost"] >= INFINITY:
                    # keep them visible as "unreachable" for one cycle, then drop
                    # so the UI can show convergence happening
                    pass

        return changed

    def on_topology_change(self):
        """
        Called when our local link set changes (link added/removed/failed).
        Update entries for direct neighbors and invalidate routes that used
        a now-down neighbor as next hop.
        """
        changed = False
        with self._lock:
            current = {n: c for n, c in self.topology.neighbors(self.name)}
            # Invalidate routes whose next hop is no longer an up neighbor
            for dest, entry in list(self.table.items()):
                nh = entry["next_hop"]
                if nh == self.name:
                    continue
                if nh not in current:
                    self.table[dest] = {"next_hop": nh, "cost": INFINITY}
                    changed = True
            # Refresh direct neighbor entries
            for nbr, cost in current.items():
                cur = self.table.get(nbr)
                if cur is None or cur["next_hop"] != nbr or cur["cost"] != cost:
                    self.table[nbr] = {"next_hop": nbr, "cost": cost}
                    changed = True
            self._neighbor_costs = current
        return changed

    def snapshot(self):
        with self._lock:
            return {
                "router": self.name,
                "table": deepcopy(self.table),
            }
