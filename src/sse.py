import json


def formatar_sse(evento: str, dados: dict) -> str:
    """Monta um evento SSE: `event:`, `data:` e uma linha em branco no fim.

    json.dumps escapa as quebras de linha do texto (\\n), então `data` fica
    sempre em uma única linha e o quadro SSE nunca é quebrado por acidente.
    """
    return f"event: {evento}\ndata: {json.dumps(dados, ensure_ascii=False)}\n\n"