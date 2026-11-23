import logging
from collections.abc import AsyncIterator
from functools import lru_cache

import groq
from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse
from groq import AsyncGroq

from src.config import LLM_TIMEOUT_S, SYSTEM_PROMPT, get_api_key
from src.llm import StreamInterrompido, stream_chat
from src.schemas import ChatRequest
from src.sse import formatar_sse

logger = logging.getLogger("chat-stream-api")

app = FastAPI(title="chat-stream-api")


@lru_cache
def get_client() -> AsyncGroq:
    # max_retries=0: desliga o retry embutido do SDK (padrão: 2) para o
    # 429 chegar até o nosso código. O retry próprio entra no próximo passo.
    return AsyncGroq(api_key=get_api_key(), max_retries=0, timeout=LLM_TIMEOUT_S)


def montar_mensagens(req: ChatRequest) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        *[m.model_dump() for m in req.historico],
        {"role": "user", "content": req.mensagem},
    ]


async def gerar_eventos(client, messages: list[dict]) -> AsyncIterator[str]:
    # Quando o primeiro yield acontece, o status 200 já foi enviado ao
    # cliente. Por isso, qualquer falha aqui vira um evento SSE "error".
    try:
        async for tipo, dados in stream_chat(client, messages):
            yield formatar_sse(tipo, dados)
    except groq.RateLimitError as e:
        retry_after = e.response.headers.get("retry-after")
        logger.warning("429 da Groq (retry-after=%s)", retry_after)
        yield formatar_sse(
            "error",
            {
                "codigo": "limite_de_requisicoes",
                "mensagem": "Limite de requisições da API atingido.",
                "retry_after_s": retry_after,
            },
        )
    except groq.APIStatusError as e:
        logger.error("Erro HTTP %s da Groq: %s", e.status_code, e.message)
        yield formatar_sse(
            "error",
            {"codigo": "erro_provedor", "mensagem": f"Erro {e.status_code} no provedor."},
        )
    except (groq.APIConnectionError, StreamInterrompido) as e:
        logger.error("Falha de conexão/stream: %r", e)
        yield formatar_sse(
            "error",
            {"codigo": "conexao", "mensagem": "Conexão com o provedor interrompida."},
        )
    # asyncio.CancelledError (cliente desconectou) não é capturada de
    # propósito: ela propaga, e o `finally` de stream_chat fecha o stream.


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/chat")
async def chat(req: ChatRequest, client: AsyncGroq = Depends(get_client)):
    return StreamingResponse(
        gerar_eventos(client, montar_mensagens(req)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # evita buffer se houver proxy nginx
        },
    )