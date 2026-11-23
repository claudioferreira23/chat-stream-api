"""Teste de fumaça do /chat com um cliente falso: não gasta tokens."""
import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from src.main import app, get_client


def chunk(texto=None, finish=None, usage=None, com_choices=True):
    choices = [NS(delta=NS(content=texto), finish_reason=finish)] if com_choices else []
    return NS(choices=choices, x_groq=NS(error=None, usage=usage))


class FluxoFalso:
    def __init__(self, chunks):
        self._chunks = chunks
        self.fechado = False

    def __aiter__(self):
        return self._gerar()

    async def _gerar(self):
        for c in self._chunks:
            yield c

    async def close(self):
        self.fechado = True


class ClienteFalso:
    def __init__(self, fluxo):
        self.fluxo = fluxo
        self.chat = NS(completions=NS(create=self._create))

    async def _create(self, **kwargs):
        self.kwargs = kwargs
        return self.fluxo


def parse_sse(corpo: str):
    eventos = []
    for bloco in corpo.strip().split("\n\n"):
        linhas = bloco.split("\n")
        eventos.append((linhas[0].removeprefix("event: "), json.loads(linhas[1].removeprefix("data: "))))
    return eventos


@pytest.fixture(autouse=True)
def limpar_overrides():
    yield
    app.dependency_overrides.clear()


def test_health():
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_chat_envia_tokens_e_done():
    usage = NS(prompt_tokens=10, completion_tokens=3, total_tokens=13)
    fluxo = FluxoFalso([
        chunk(texto=None),            # primeiro pedaço: só role
        chunk(texto="Olá"),
        chunk(texto=""),              # content vazio é ignorado
        chunk(texto=" mundo\n!"),     # quebra de linha precisa sobreviver
        chunk(texto=None, finish="stop"),
        chunk(com_choices=False, usage=usage),
    ])
    cliente = ClienteFalso(fluxo)
    app.dependency_overrides[get_client] = lambda: cliente

    r = TestClient(app).post("/chat", json={"mensagem": "oi"})

    assert r.headers["content-type"].startswith("text/event-stream")
    eventos = parse_sse(r.text)
    tokens = [d["texto"] for e, d in eventos if e == "token"]
    assert tokens == ["Olá", " mundo\n!"]
    assert eventos[-1] == ("done", {
        "finish_reason": "stop", "tokens_entrada": 10,
        "tokens_saida": 3, "tokens_total": 13,
    })
    assert fluxo.fechado
    assert cliente.kwargs["stream"] is True
    assert cliente.kwargs["messages"][0]["role"] == "system"


def test_chat_valida_corpo():
    # O FastAPI resolve a dependência do cliente mesmo com corpo inválido;
    # sem override, o teste exigiria a GROQ_API_KEY.
    app.dependency_overrides[get_client] = lambda: ClienteFalso(FluxoFalso([]))
    r = TestClient(app).post("/chat", json={"mensagem": ""})
    assert r.status_code == 422
    r = TestClient(app).post(
        "/chat",
        json={"mensagem": "oi", "historico": [{"role": "system", "content": "x"}]},
    )
    assert r.status_code == 422