"""O servidor local que fica no lugar do provedor. Nenhum teste usa rede."""

from __future__ import annotations

import http.server
import threading

import pytest


@pytest.fixture
def servidor(monkeypatch):
    """``responder`` é trocado por cada teste, e ``pedidos`` guarda o que chegou."""

    class _Tratador(http.server.BaseHTTPRequestHandler):
        pedidos = []

        def do_POST(self):
            corpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.pedidos.append((self.path, self.headers, corpo))
            self.responder()

        do_GET = do_POST
        """O ``urllib`` segue o redirecionamento de um POST com um GET, que leva a chave."""

        def log_message(self, *_):
            pass

    monkeypatch.setenv("no_proxy", "*")
    local = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Tratador)
    _Tratador.endereco = f"http://127.0.0.1:{local.server_port}"
    threading.Thread(target=local.serve_forever, daemon=True).start()
    yield _Tratador
    local.shutdown()
    local.server_close()
