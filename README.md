# chat-stream-api
 
Microsserviço em **FastAPI** que expõe uma rota `POST /chat` e repassa a resposta de uma LLM (Groq) em tempo real, usando **Server-Sent Events (SSE)**.
 
Projeto de estudo sobre dois problemas de quem integra LLMs em produção: a **latência alta** (o usuário não deve esperar a resposta inteira) e a **resiliência** (o provedor devolve erro 429 quando o limite de requisições é atingido).
 
> **Status:** o streaming SSE está pronto e foi testado com a Groq. O **retry com backoff exponencial ainda não foi implementado** (veja [Próximos passos](#próximos-passos)). Hoje um 429 vira um evento SSE `error`.
 
## Estrutura
 
```
chat-stream-api/
├── src/
│   ├── config.py     # variáveis de ambiente, limites e prompt de sistema
│   ├── schemas.py    # modelos Pydantic do corpo da requisição
│   ├── sse.py        # formatação dos eventos SSE
│   ├── llm.py        # chamada à Groq com stream=True
│   └── main.py       # app FastAPI: /chat e /health
├── tests/
│   └── test_chat_stream.py
├── .env.example
├── requirements.txt
└── README.md
```
 
## Instalação
 
Requer Python 3.12+ e uma chave gratuita da Groq (console.groq.com).
 
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # edite e coloque a GROQ_API_KEY
```
 
### Variáveis de ambiente
 
| Variável | Padrão | Descrição |
|---|---|---|
| `GROQ_API_KEY` | (obrigatória) | Chave da API da Groq |
| `LLM_MODEL` | `openai/gpt-oss-120b` | Modelo usado |
| `LLM_REASONING_EFFORT` | `low` | Esforço de raciocínio (`low`, `medium`, `high`) |
| `LLM_TIMEOUT_S` | `60` | Timeout das chamadas à Groq, em segundos |
| `MAX_CHARS_MENSAGEM` | `4000` | Tamanho máximo de cada mensagem |
| `MAX_MENSAGENS_HISTORICO` | `20` | Máximo de mensagens no histórico enviado |
 
Variável definida no terminal tem prioridade sobre o `.env`.
 
## Uso
 
Suba o servidor (Terminal 1):
 
```bash
uvicorn src.main:app --reload
```
 
Em **outro terminal**, chame a rota. A opção `-N` desliga o buffer do `curl`, para os pedaços aparecerem conforme chegam:
 
```bash
curl -N -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"mensagem": "Explique em 3 frases o que é SSE."}'
```
 
Verificação de saúde:
 
```bash
curl http://127.0.0.1:8000/health    # {"status":"ok"}
```
 
A documentação interativa do FastAPI fica em `http://127.0.0.1:8000/docs`.
 
## API
 
### `POST /chat`
 
Corpo (JSON):
 
```json
{
  "mensagem": "texto do usuário",
  "historico": [
    {"role": "user", "content": "pergunta anterior"},
    {"role": "assistant", "content": "resposta anterior"}
  ]
}
```
 
- `mensagem`: obrigatória, de 1 a `MAX_CHARS_MENSAGEM` caracteres.
- `historico`: opcional. O serviço **não guarda estado**; quem chama reenvia o histórico a cada requisição. Aceita só `user` e `assistant`: o cliente não consegue injetar mensagens `system`.
- Corpo inválido devolve **422**.
Resposta: `Content-Type: text/event-stream`, com os eventos abaixo.
 
| Evento | Quando | `data` (JSON) |
|---|---|---|
| `token` | a cada pedaço de texto | `{"texto": "..."}` |
| `done` | fim normal do stream | `{"finish_reason", "tokens_entrada", "tokens_saida", "tokens_total"}` |
| `error` | falha durante o stream | `{"codigo", "mensagem", ...}` |
 
Códigos de `error`: `limite_de_requisicoes` (429, inclui `retry_after_s` quando a Groq informa), `erro_provedor` (outro erro HTTP da Groq) e `conexao` (queda de conexão ou stream interrompido pela Groq).
 
Exemplo de saída:
 
```
event: token
data: {"texto": "S"}
 
event: token
data: {"texto": "SE"}
 
...
 
event: done
data: {"finish_reason": "stop", "tokens_entrada": 107, "tokens_saida": 102, "tokens_total": 209}
```
 
**Importante para quem consome:** cada `token` é um pedaço do modelo, não uma palavra (por exemplo `" atual"` + `"izações"`). O cliente deve **concatenar** os `texto` na ordem em que chegam. As quebras de linha do texto vão escapadas dentro do JSON, então o `data` fica sempre em uma linha só.
 
### `GET /health`
 
Devolve `{"status": "ok"}`.
 
## Testes
 
```bash
pytest -q
```
 
Os testes usam um **cliente falso** no lugar da Groq, então não gastam tokens nem exigem `GROQ_API_KEY`. Hoje cobrem:
 
- `/health`;
- streaming completo: pedaço inicial sem texto, `content` vazio, quebra de linha dentro do texto, pedaço final sem `choices` e leitura do uso de tokens;
- fechamento do stream ao final;
- validação do corpo (mensagem vazia e papel `system` no histórico, ambos com 422).
**Não coberto ainda:** erro 429, erros de conexão e desconexão do cliente no meio do stream.
 
## Medições
 
Medida única, com `LLM_REASONING_EFFORT=low`, pergunta "Explique em 3 frases o que é SSE.":
 
| Entrada | Saída | Total |
|---|---|---|
| 107 | 102 | 209 tokens |
 
Valores impressos pelo próprio serviço no evento `done`. Ainda **não foram conferidos** no dashboard da Groq. Com o limite de 8K tokens/min do free tier, uma chamada desse tamanho deixa o limite de 30 requisições/min como o primeiro a ser atingido.
 
## Decisões de projeto
 
- **`AsyncGroq`:** o gerador do FastAPI roda no mesmo event loop do servidor. Um cliente síncrono bloquearia as outras requisições durante o stream.
- **`max_retries=0` no cliente:** o SDK da Groq (versão 1.7.0) já repete 429, 408, 409 e 5xx sozinho, com `max_retries=2` por padrão. Esse retry fica desligado para o 429 chegar ao código do projeto, onde será implementado o retry próprio, com controle total sobre o comportamento.
- **Erros viram eventos SSE:** quando o primeiro `yield` acontece, o status 200 já foi enviado ao cliente. Qualquer falha durante o stream só pode ser sinalizada por um evento `error`.
- **Raciocínio do modelo não é repassado:** `delta.reasoning` é descartado e só o `content` chega ao cliente.
- **Desconexão do cliente:** o Starlette cancela o gerador, e o `finally` em `llm.py` fecha o stream da Groq para liberar a conexão.
- **Cliente injetável:** `get_client` é uma dependência do FastAPI e `stream_chat` recebe o cliente por parâmetro, o que permite testar com um cliente falso.
## Limitações conhecidas
 
- **Sem retry:** um 429 já chega ao cliente como evento `error`. Isso será resolvido no próximo passo.
- **429 e status HTTP:** o erro sempre chega como evento dentro de uma resposta 200, mesmo quando acontece antes de qualquer texto ser enviado.
- **Uso de tokens depende da Groq:** `x_groq.usage` só vem no último pedaço. Se a Groq não o enviar, o `done` traz `null` nesses campos.
- **`EventSource` não serve:** o `EventSource` do navegador só faz GET, e a rota é POST. Uma página web precisará de `fetch` com `ReadableStream` ou de uma rota GET adicional.
- **Sem estado e sem autenticação:** o histórico vem do cliente e a rota é aberta. Serve para estudo, não para exposição pública.
- **Medições:** só uma medição feita, ainda sem conferência no dashboard.
## Próximos passos
 
- [ ] Retry com backoff exponencial e jitter para 429, respeitando o `retry-after` (inteiro em segundos, enviado pela Groq só nas respostas 429) e com número máximo de tentativas.
- [ ] Repetir de forma transparente apenas **antes** do primeiro pedaço ser enviado; depois disso, sinalizar por evento `error`. Antes do primeiro pedaço, devolver HTTP 429 real quando as tentativas acabarem.
- [ ] Testes do 429 e do retry com cliente falso, sem gastar tokens.
- [ ] Provocar um 429 real (`LLM_REASONING_EFFORT=medium` e chamadas seguidas) e registrar o resultado aqui.
- [ ] Página HTML mínima consumindo o stream.
- [ ] Conferir as medições de tokens no dashboard da Groq.