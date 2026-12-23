"""
Vanguard Sentinel — Connection Manager
Manages WebSocket connections for real-time telemetry.
"""

from typing import List
from fastapi import WebSocket

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        print(f"[WS] Client connected. Total: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    @property
    def client_count(self) -> int:
        return len(self.active_connections)

    def has_connections(self) -> bool:
        """Check if there are any active WebSocket clients connected."""
        return len(self.active_connections) > 0

    def get_status(self) -> dict:
        """Return a summary of the current WebSocket connection state."""
        return {"connected_clients": self.client_count}

    async def disconnect_all(self):
        """Close and disconnect all active WebSocket client connections."""
        for connection in list(self.active_connections):
            try:
                await connection.close()
            except Exception:
                pass
        self.active_connections.clear()

    async def broadcast(self, message: dict):
        """Send JSON message to all connected clients."""
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                pass

ws_manager = ConnectionManager()



