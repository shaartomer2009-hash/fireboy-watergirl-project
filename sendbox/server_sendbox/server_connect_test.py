import socket

HOST = "127.0.0.1"
PORT = 5000

def main():
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    server_sock.bind((HOST, PORT))
    server_sock.listen()
    print(f"[SERVER] Listening on {HOST}:{PORT}")

    client_sock, addr = server_sock.accept()  # כאן השרת "מחכה"
    print(f"[SERVER] Client connected from {addr}")

    client_sock.close()
    server_sock.close()
    print("[SERVER] Closed")

if __name__ == "__main__":
    main()