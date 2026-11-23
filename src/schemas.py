from typing import Literal

from pydantic import BaseModel, Field

from src.config import MAX_CHARS_MENSAGEM, MAX_MENSAGENS_HISTORICO


class Mensagem(BaseModel):
    # Só user/assistant: o cliente não pode injetar mensagens "system".
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_CHARS_MENSAGEM)


class ChatRequest(BaseModel):
    mensagem: str = Field(min_length=1, max_length=MAX_CHARS_MENSAGEM)
    historico: list[Mensagem] = Field(
        default_factory=list, max_length=MAX_MENSAGENS_HISTORICO
    )