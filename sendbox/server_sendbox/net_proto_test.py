import socket
from common.protocol import send_message, recv_message
from common.logger_setup import setup_logger

HOST = "127.0.0.1"
PORT = 5000


def main():
    logger = setup_logger("server")
    logger.info("Server starting...")

    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server_sock.bind((HOST, PORT))
        server_sock.listen()
        logger.info(f"Listening on {HOST}:{PORT}")

        # accept() מחכה ללקוח (חוסם)
        client_sock, addr = server_sock.accept()
        logger.info(f"Client connected from {addr}")

        # מקבלים הודעה (JOIN)
        msg = recv_message(client_sock)
        logger.info(f"Received message: {msg}")

        # שולחים WELCOME
        reply = {"type": "WELCOME", "player_id": 1}
        send_message(client_sock, reply)
        logger.info(f"Sent message: {reply}")

        client_sock.close()
        logger.info("Client socket closed")

    except Exception as e:
        # כל חריגה נכנסת ללוג (חשוב!)
        logger.exception(f"Server error: {e}")

    finally:
        server_sock.close()
        logger.info("Server closed")


if __name__ == "__main__":
    main()