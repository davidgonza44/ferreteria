"""Servidor SMTP mínimo para las pruebas: acepta todo sin usuario ni cifrado y guarda los mensajes en memoria."""
import socketserver
import threading
from email import message_from_bytes, policy

MESSAGES: list[dict] = []
_LOCK = threading.Lock()


class _Handler(socketserver.StreamRequestHandler):
    def _say(self, line: str) -> None:
        self.wfile.write((line + "\r\n").encode("ascii"))

    def handle(self) -> None:
        self._say("220 prueba listo")
        rcpts, sender = [], ""
        while True:
            line = self.rfile.readline()
            if not line:
                return
            command = line.decode("utf-8", "replace").strip()
            verb = command[:4].upper()
            if verb in ("EHLO", "HELO"):
                self._say("250 prueba")
            elif verb == "MAIL":
                sender, rcpts = command.split(":", 1)[1].strip(" <>"), []
                self._say("250 OK")
            elif verb == "RCPT":
                rcpts.append(command.split(":", 1)[1].strip(" <>"))
                self._say("250 OK")
            elif verb == "DATA":
                self._say("354 fin con <CRLF>.<CRLF>")
                chunks = []
                while True:
                    data = self.rfile.readline()
                    if data in (b".\r\n", b".\n", b""):
                        break
                    chunks.append(data[1:] if data.startswith(b"..") else data)
                parsed = message_from_bytes(b"".join(chunks), policy=policy.default)
                body = parsed.get_body(preferencelist=("plain",))
                with _LOCK:
                    MESSAGES.append({"from": sender, "to": rcpts, "subject": str(parsed["Subject"]),
                                     "text": body.get_content() if body else ""})
                self._say("250 recibido")
            elif verb == "QUIT":
                self._say("221 adios")
                return
            else:
                self._say("250 OK")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start(port: int) -> None:
    server = _Server(("127.0.0.1", port), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def messages() -> list[dict]:
    with _LOCK:
        return list(MESSAGES)
