"""
api.py — REST API server voor Bep awake/sleep control.

Draait op achtergrond-thread, beschikt de awake-state van Bep via HTTP endpoints.
Alle antwoorden zijn JSON.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from flask import Flask, jsonify, request

if TYPE_CHECKING:
    from main import Bep

log = logging.getLogger("bep.api")


class BepAPI:
    def __init__(self, bep: Bep, host: str = "0.0.0.0", port: int = 5000):
        self.bep = bep
        self.host = host
        self.port = port
        self.app = Flask(__name__)
        self._setup_routes()
        self._thread: threading.Thread | None = None
        self._running = False

    def _setup_routes(self):
        """Register API routes."""

        @self.app.route("/health", methods=["GET"])
        def health():
            """Health check endpoint."""
            return jsonify({
                "status": "ok",
                "service": "bep-api"
            }), 200

        @self.app.route("/api/awake", methods=["GET"])
        def get_awake():
            """Get current awake state."""
            return jsonify({
                "awake": self.bep.awake,
                "state": "awake" if self.bep.awake else "sleeping"
            }), 200

        @self.app.route("/api/awake", methods=["POST"])
        def set_awake():
            """
            Set awake state.
            
            Request body:
            {
                "state": true/false  (or "awake"/"sleeping")
            }
            
            Response:
            {
                "awake": true/false,
                "state": "awake"/"sleeping",
                "changed": true/false
            }
            """
            data = request.get_json() or {}
            new_state = data.get("state")
            
            if new_state is None:
                return jsonify({
                    "error": "Missing 'state' parameter",
                    "expected": {"state": "true/false or 'awake'/'sleeping'"}
                }), 400
            
            # Handle string inputs ("awake"/"sleeping") or boolean
            if isinstance(new_state, str):
                new_state = new_state.lower()
                if new_state == "awake":
                    new_state = True
                elif new_state == "sleeping":
                    new_state = False
                else:
                    return jsonify({
                        "error": f"Invalid state string: '{new_state}'",
                        "expected": "true/false or 'awake'/'sleeping'"
                    }), 400
            
            if not isinstance(new_state, bool):
                return jsonify({
                    "error": f"Invalid state type: {type(new_state).__name__}",
                    "expected": "boolean or string ('awake'/'sleeping')"
                }), 400
            
            old_state = self.bep.awake
            self.bep.awake = new_state
            
            log.info("API: awake state set to %s (was %s)", new_state, old_state)
            
            return jsonify({
                "awake": self.bep.awake,
                "state": "awake" if self.bep.awake else "sleeping",
                "changed": old_state != new_state,
                "previous": old_state
            }), 200

        @self.app.route("/api/awake/toggle", methods=["POST"])
        def toggle_awake():
            """Toggle awake state."""
            old_state = self.bep.awake
            self.bep.awake = not self.bep.awake
            
            log.info("API: awake state toggled to %s (was %s)",
                     self.bep.awake, old_state)
            
            return jsonify({
                "awake": self.bep.awake,
                "state": "awake" if self.bep.awake else "sleeping",
                "toggled": True,
                "previous": old_state
            }), 200

        @self.app.errorhandler(404)
        def not_found(e):
            return jsonify({
                "error": "Not found",
                "path": request.path
            }), 404

        @self.app.errorhandler(405)
        def method_not_allowed(e):
            return jsonify({
                "error": "Method not allowed",
                "path": request.path,
                "method": request.method
            }), 405

    def start(self):
        """Start API server in background thread."""
        if self._running:
            log.warning("API is al aan het draaien")
            return
        
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        log.info("API server gestart op %s:%d", self.host, self.port)

    def _run(self):
        """Run Flask app (blocking)."""
        try:
            # Suppress Flask's default logging
            logging.getLogger("werkzeug").setLevel(logging.WARNING)
            self.app.run(
                host=self.host,
                port=self.port,
                debug=False,
                use_reloader=False,
                threaded=True
            )
        except Exception as e:
            log.error("API server fout: %s", e)
            self._running = False

    def stop(self):
        """Stop API server (best-effort)."""
        self._running = False
        log.info("API server shutdown geïnitieerd")
