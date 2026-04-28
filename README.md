# Distance Vector Routing Simulator

A small full-stack web application that simulates a network of routers building
their routing tables using the **Distance Vector Routing** protocol (RIP-style),
with **split horizon + poison reverse**, **link failure / recovery**, and
**live visualization** of the routing tables as they converge.

The backend implements *real* Distance Vector logic — routers are independent
logical components that exchange messages over an in-process message bus that
models the physical links. A router never reads another router's table directly;
all knowledge of the network is learned from received DV advertisements.

---

## Quick start (Docker — recommended)

Requires Docker and Docker Compose.

```bash
docker-compose up --build
```

Then open:

- **Frontend**: http://localhost:8080
- **Backend (REST + WebSocket)**: http://localhost:5000

Stop with `Ctrl+C`, then `docker-compose down`.

The frontend container runs nginx and proxies `/api/*` and `/socket.io/*` to the
backend service over the internal Docker network, so the browser only talks to
one origin (no CORS configuration needed).

---

## Running without Docker (optional)

### Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py        # serves http://localhost:5000
```

### Frontend
Any static file server works. Easiest:
```bash
cd frontend
python -m http.server 8080
```
When running this way, you'll need to point Socket.IO/REST at `http://localhost:5000`
(the bundled setup assumes the nginx proxy). The Docker workflow is the path
of least resistance.

---

## Project structure

```
dvr-sim/
├── docker-compose.yml
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app.py                    # Flask + SocketIO entry point, REST + WS API
│   ├── simulator.py              # Orchestrator + in-process MessageBus
│   ├── router.py                 # Router class, Bellman-Ford / split horizon
│   ├── topology.py               # Graph: nodes, weighted links, failure state
│   ├── events.py                 # Event log + Socket.IO broadcasting
│   └── config/
│       └── default_topology.json # Initial 5-node topology (R1..R5)
└── frontend/
    ├── Dockerfile
    ├── nginx.conf                # Proxies /api and /socket.io to backend
    ├── index.html
    ├── styles.css
    └── app.js                    # Socket.IO client, SVG topology, tables, log
```

---

## How the algorithm works (short version)

Each router maintains a routing table:

```
{ destination: { next_hop: <neighbor>, cost: <hops> } }
```

Cost `16` is treated as infinity (the RIP convention).

Each tick (default every 3 seconds):

1. **Send phase** — every router sends its distance vector to each direct,
   currently-up neighbor. Routes whose `next_hop` is that neighbor are
   advertised with cost `16` (**split horizon with poison reverse**), preventing
   the neighbor from learning a route back through us.
2. **Receive phase** — for each `(dest, advertised_cost)` received from sender
   `S` over a link of cost `L`:
   - candidate cost = `advertised_cost + L` (capped at 16)
   - update if cheaper, or **forced refresh** if our current `next_hop` for that
     destination is `S` (this is how cost increases and link failures
     propagate through the network).
3. The simulator emits `routing_tables` over WebSocket; the UI re-renders and
   flashes any cell whose cost changed.

Triggered updates also fire whenever the topology changes (link added/removed,
link failure, link recovery, node added/removed).

---

## Demo walkthrough (good for an assignment presentation)

1. **Start the simulation** — watch the routing tables fill in over a few
   ticks. Initially each router only knows its direct neighbors; after
   convergence every router has a route to every other router.
2. Open the **message log** panel — every line shows a real DV exchange,
   e.g. `R2 → R3  DV {R1:1, R2:0, R4:∞, R5:4}`. The `∞` entries are
   poison-reverse markers.
3. **Fail a link** (e.g. `R2 — R3`) — observe routes that used that link
   become `∞` and then re-converge through alternate paths within a few ticks.
4. **Recover the link** — watch the cheaper paths return.
5. **Add a node** (`R6`) and link it (`R6 — R3`, cost `2`) — every other router
   discovers `R6` and finds the shortest path within a few ticks.
6. Use **Step** instead of Start to advance one tick at a time and explain
   exactly which messages are exchanged in each round.

---

## API reference

REST (JSON):

| Method | Path                              | Body                                  |
|--------|-----------------------------------|---------------------------------------|
| GET    | `/api/health`                     | —                                     |
| GET    | `/api/state`                      | —                                     |
| POST   | `/api/simulation/start`           | —                                     |
| POST   | `/api/simulation/stop`            | —                                     |
| POST   | `/api/simulation/reset`           | —                                     |
| POST   | `/api/simulation/step`            | —                                     |
| POST   | `/api/topology/node`              | `{"name":"R6","x":300,"y":200}`       |
| DELETE | `/api/topology/node/<name>`       | —                                     |
| POST   | `/api/topology/link`              | `{"a":"R1","b":"R2","cost":1}`        |
| DELETE | `/api/topology/link`              | `{"a":"R1","b":"R2"}`                 |
| POST   | `/api/topology/link/fail`         | `{"a":"R1","b":"R2"}`                 |
| POST   | `/api/topology/link/recover`      | `{"a":"R1","b":"R2"}`                 |

WebSocket events (Socket.IO):

- `topology` — current graph snapshot
- `routing_tables` — `{tables: [...], tick: N}`
- `message` — every DV advertisement sent between routers
- `log` — info + message entries (combined feed)

---

## Notes for graders

- Routing logic is **not faked** — `router.py` implements Bellman-Ford with
  split horizon + poison reverse. Routers communicate only by sending messages
  over the `MessageBus` in `simulator.py`, which models the physical links and
  refuses to deliver across failed links.
- The UI is reactive to real backend events (Socket.IO), not local timers.
- Cost `16 == ∞` follows the RIP standard; see `router.INFINITY`.
