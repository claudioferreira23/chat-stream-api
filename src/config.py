import os

from dotenv import load_dotenv

load_dotenv()

# Em os.getenv("X", padrão) o padrão não vale se a variável existe vazia;
# por isso usamos `or`.
LLM_MODEL = os.getenv("LLM_MODEL") or "openai/gpt-oss-120b"
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT") or "low"
LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S") or "60")

# Limites de entrada (protegem o limite de tokens/min do free tier)
MAX_CHARS_MENSAGEM = int(os.getenv("MAX_CHARS_MENSAGEM") or "4000")
MAX_MENSAGENS_HISTORICO = int(os.getenv("MAX_MENSAGENS_HISTORICO") or "20")

SYSTEM_PROMPT = (
    "Você é um assistente prestativo. Responda em português do Brasil, "
    "de forma clara e objetiva."
)


def get_api_key() -> str:
    """Lê a chave só quando for preciso, para os testes não exigirem .env."""
    chave = os.getenv("GROQ_API_KEY")
    if not chave:
        raise RuntimeError("GROQ_API_KEY não definida. Copie .env.example para .env.")
    return chave