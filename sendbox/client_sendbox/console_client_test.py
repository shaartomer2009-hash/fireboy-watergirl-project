import socket
import threading
import time

from common.protocol import send_message, recv_message
from common.logger_setup import setup_logger

# Windows-only: קריאה של מקשים בלי Enter
import msvcrt

HOST = "127.0.0.1"
PORT = 5000


def main():
    logger = setup_logger("client")
    logger.info("Client starting...")

    stop_event = threading.Event()

    # נשמור כאן את ה-STATE האחרון שקיבלנו (כדי לא להציף את המסך)
    latest_state = {"tick": 0, "player": {"x": 0, "y": 0, "vx": 0, "vy": 0, "on_ground": True}}
    state_lock = threading.Lock()

    # 1) מתחברים לשרת
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((HOST, PORT))
    logger.info(f"Connected to {HOST}:{PORT}")

    # 2) Thread שמקבל הודעות מהשרת
    def receiver():
        while not stop_event.is_set():
            msg = recv_message(sock)
            if msg is None:
                logger.info("Server closed connection")
                stop_event.set()
                break

            mtype = msg.get("type")

            # במקום להדפיס כל STATE (ספאם), רק נשמור את האחרון
            if mtype == "STATE":
                with state_lock:
                    latest_state["tick"] = msg.get("tick", latest_state["tick"])
                    latest_state["player"] = msg.get("player", latest_state["player"])
                # אם תרצה לראות את זה בלוגים: תשנה ל-info
                logger.debug(f"STATE: {msg}")

            else:
                logger.info(f"Received: {msg}")

    threading.Thread(target=receiver, daemon=True).start()

    # 3) שולחים JOIN פעם אחת
    send_message(sock, {"type": "JOIN", "name": "Tomer"})
    logger.info("Sent JOIN")

    # 4) הסבר מקשים (בלי Enter)
    print("\nControls (press single key, no Enter):")
    print("  a  = move LEFT")
    print("  d  = move RIGHT")
    print("  s  = STOP")
    print("  -  = JUMP")
    print("  q  = quit")
    print("\n(You'll see position updates below)\n")

    # כדי לא להציף, נציג מצב רק 5 פעמים בשנייה
    last_print = 0.0
    print_interval = 1.0 / 5  # 5Hz

    try:
        while not stop_event.is_set():
            # --- 4.1 לקרוא מקשים בלי Enter ---
            if msvcrt.kbhit():
                ch = msvcrt.getwch().lower()  # תו בודד

                if ch == "a":
                    send_message(sock, {"type": "INPUT", "left": True, "right": False})
                elif ch == "d":
                    send_message(sock, {"type": "INPUT", "right": True, "left": False})
                elif ch == "s":
                    send_message(sock, {"type": "INPUT", "left": False, "right": False})
                elif ch == "-":
                    send_message(sock, {"type": "INPUT", "jump": True})
                elif ch == "q":
                    send_message(sock, {"type": "QUIT"})
                    stop_event.set()
                    break

            # --- 4.2 להדפיס STATE בקצב נמוך (לא להציף) ---
            now = time.time()
            if now - last_print >= print_interval:
                with state_lock:
                    t = latest_state["tick"]
                    p = latest_state["player"]

                # הדפסה קצרה (לא לוג) כדי שלא יהרוס לך את המסך
                print(
                    f"tick={t:6} | x={p['x']:7} y={p['y']:7} | vx={p['vx']:7} vy={p['vy']:7} | ground={p['on_ground']}",
                    end="\r",
                    flush=True
                )
                last_print = now

            time.sleep(0.01)  # מרגיע CPU

    except KeyboardInterrupt:
        stop_event.set()

    finally:
        try:
            sock.close()
        except Exception:
            pass
        logger.info("Client closed")
        print("\n")  # כדי שהשורה האחרונה לא תישאר באמצע


if __name__ == "__main__":
    main()