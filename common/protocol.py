import json
import struct
import socket
from typing import Any, Dict, Optional

# מגבלת בטיחות כדי שלא יגיעו הודעות ענק (אפשר לשנות בעתיד)
MAX_MESSAGE_SIZE = 1_000_000  # 1MB

def _recv_exact(sock: socket.socket, n: int) -> Optional[bytes]:
    """
    קורא בדיוק n בייט מהסוקט.
    אם החיבור נסגר באמצע (recv מחזיר b''), נחזיר None.
    """
    chunks = []
    bytes_recd = 0

    while bytes_recd < n:
        chunk = sock.recv(n - bytes_recd)
        if chunk == b"":  # socket closed
            return None
        chunks.append(chunk)
        bytes_recd += len(chunk)

    return b"".join(chunks)

def send_message(sock: socket.socket, message: Dict[str, Any]) -> None:
    """
    שולח הודעה בפורמט:
    [4 bytes length big-endian] + [JSON bytes]
    """
    # 1) dict -> JSON string
    json_str = json.dumps(message, ensure_ascii=False)
    payload = json_str.encode("utf-8")

    # 2) אורזים את האורך ל-4 בייט (unsigned int) בסדר רשת
    header = struct.pack("!I", len(payload))  # ! = network(big-endian), I = uint32

    # 3) שולחים הכל
    sock.sendall(header + payload)

def recv_message(sock: socket.socket) -> Optional[Dict[str, Any]]:
    """
    מקבל הודעה בפורמט Length-Prefix.
    מחזיר dict אם הצליח, או None אם החיבור נסגר.
    """
    # 1) קוראים 4 בייט של כותרת אורך
    header = _recv_exact(sock, 4)
    if header is None:
        return None

    # 2) מפענחים את האורך
    (length,) = struct.unpack("!I", header)

    # 3) בדיקת בטיחות
    if length > MAX_MESSAGE_SIZE:
        raise ValueError(f"Message too large: {length} bytes")

    # 4) קוראים בדיוק length בייט (הגוף)
    payload = _recv_exact(sock, length)
    if payload is None:
        return None

    # 5) bytes -> dict
    json_str = payload.decode("utf-8", errors="strict")
    return json.loads(json_str)