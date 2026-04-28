"""
Flask + Flask-SocketIO entry point.

Exposes:
  REST:
    POST /api/simulation/start | stop | reset | step
    POST /api/topology/node                {"name": "...", "x":..., "y":...}
    DELETE /api/topology/node/<name>
    POST /api/topology/link                {"a":"R1","b":"R2","cost":1}
    DELETE /api/topology/link              {"a":"R1","b":"R2"}
    POST /api/topology/link/fail           {"a":"R1","b":"R2"}
    POST /api/topology/link/recover        {"a":"R1","b":"R2"}
    GET  /api/state
    GET  /api/health

  WebSocket events emitted:
    topology, routing_tables, message, log
"""
import json
import os

import eventlet
eventlet.monkey_patch()

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_socketio import SocketIO

from topology import Topology
from events import EventLog
from simulator import Simulator


def load_default_topology(topology):
    path = os.path.join(os.path.dirname(__file__), "config", "default_topology.json")
    with open(path) as f:
        cfg = json.load(f)
    for n in cfg["nodes"]:
        pos = cfg.get("positions", {}).get(n, {})
        topology.add_node(n, pos.get("x", 300), pos.get("y", 200))
    for link in cfg["links"]:
        topology.add_link(link["a"], link["b"], link["cost"])


def create_app():
    app = Flask(__name__)
    CORS(app)
    socketio = SocketIO(app, cors_allowed_origins="*", async_mode="eventlet")

    topology = Topology()
    log = EventLog(socketio)
    load_default_topology(topology)
    sim = Simulator(topology, socketio, log, tick_seconds=3.0)
    sim.build_routers()

    # ---------- REST ----------
    @app.get("/api/health")
    def health():
        return jsonify({"ok": True})

    @app.get("/api/state")
    def state():
        snap = sim.state_snapshot()
        snap["log"] = log.history()
        return jsonify(snap)

    @app.post("/api/simulation/start")
    def sim_start():
        sim.start()
        return jsonify({"running": True})

    @app.post("/api/simulation/stop")
    def sim_stop():
        sim.stop()
        return jsonify({"running": False})

    @app.post("/api/simulation/reset")
    def sim_reset():
        sim.reset()
        return jsonify({"ok": True})

    @app.post("/api/simulation/step")
    def sim_step():
        changed = sim.step(reason="manual step")
        return jsonify({"changed": changed})

    @app.post("/api/topology/node")
    def add_node():
        body = request.get_json(force=True)
        name = (body.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name required"}), 400
        sim.add_node(name, int(body.get("x", 300)), int(body.get("y", 200)))
        return jsonify({"ok": True})

    @app.delete("/api/topology/node/<name>")
    def remove_node(name):
        sim.remove_node(name)
        return jsonify({"ok": True})

    @app.post("/api/topology/link")
    def add_link():
        body = request.get_json(force=True)
        ok = sim.add_link(body["a"], body["b"], int(body.get("cost", 1)))
        return jsonify({"ok": ok})

    @app.delete("/api/topology/link")
    def remove_link():
        body = request.get_json(force=True)
        sim.remove_link(body["a"], body["b"])
        return jsonify({"ok": True})

    @app.post("/api/topology/link/fail")
    def fail_link():
        body = request.get_json(force=True)
        ok = sim.set_link_state(body["a"], body["b"], up=False)
        return jsonify({"ok": ok})

    @app.post("/api/topology/link/recover")
    def recover_link():
        body = request.get_json(force=True)
        ok = sim.set_link_state(body["a"], body["b"], up=True)
        return jsonify({"ok": ok})

    # ---------- Socket.IO ----------
    @socketio.on("connect")
    def on_connect():
        snap = sim.state_snapshot()
        socketio.emit("topology", snap["topology"])
        socketio.emit("routing_tables", {"tables": snap["tables"], "tick": snap["tick"]})
        for entry in log.history():
            socketio.emit("log", entry)
        log.info("Client connected.")

    return app, socketio


app, socketio = create_app()

if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=5000)
