import socket
from common.protocol import send_message, recv_message
from common.logger_setup import setup_logger

HOST = "127.0.0.1"
PORT = 5000


def main():
    logger = setup_logger("client")
    logger.info("Client starting...")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        sock.connect((HOST, PORT))
        logger.info(f"Connected to {HOST}:{PORT}")

        # שולחים JOIN
        join_msg = {"type": "JOIN", "name": "Tomer"}
        send_message(sock, join_msg)
        logger.info(f"Sent message: {join_msg}")

        # מקבלים WELCOME
        msg = recv_message(sock)
        logger.info(f"Received message: {msg}")

    except Exception as e:
        logger.exception(f"Client error: {e}")

    finally:
        sock.close()
        logger.info("Client closed")


if __name__ == "__main__":
    main()