from collections.abc import AsyncIterator
from typing import Any

from src.config import LLM_MODEL, LLM_REASONING_EFFORT


class StreamInterrompido(Exception):
    """A Groq encerrou o stream antes do fim (campo x_groq.error)."""


async def stream_chat(
    client: Any, messages: list[dict]
) -> AsyncIterator[tuple[str, dict]]:
    """Chama a LLM com stream=True e devolve eventos ("token"|"done", dados).

    O cliente entra como parâmetro para os testes poderem usar um falso.
    """
    stream = await client.chat.completions.create(
        model=LLM_MODEL,
        messages=messages,
        stream=True,
        reasoning_effort=LLM_REASONING_EFFORT,
    )

    finish_reason = None
    usage = None
    try:
        async for chunk in stream:
            x_groq = getattr(chunk, "x_groq", None)
            if x_groq is not None:
                if x_groq.error:
                    raise StreamInterrompido(x_groq.error)
                if x_groq.usage is not None:  # só vem no último pedaço
                    usage = x_groq.usage

            if not chunk.choices:  # pedaço só com usage pode vir sem choices
                continue

            choice = chunk.choices[0]
            # content pode ser None/"" (ex.: pedaços de raciocínio ou o
            # primeiro pedaço, que só traz role). O raciocínio, se vier, fica
            # em delta.reasoning e não é repassado ao cliente.
            if choice.delta.content:
                yield "token", {"texto": choice.delta.content}
            if choice.finish_reason:
                finish_reason = choice.finish_reason
    finally:
        await stream.close()  # libera a conexão mesmo se o cliente desconectar

    yield "done", {
        "finish_reason": finish_reason,
        "tokens_entrada": getattr(usage, "prompt_tokens", None),
        "tokens_saida": getattr(usage, "completion_tokens", None),
        "tokens_total": getattr(usage, "total_tokens", None),
    }