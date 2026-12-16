# 🌙 Luna — documentação técnica

> Visão geral no [README](../README.md). Aqui ficam os detalhes de arquitetura, API, deploy e testes.

[![testes](https://github.com/mari-brene/luna-assistente-virtual/actions/workflows/testes.yml/badge.svg)](https://github.com/mari-brene/luna-assistente-virtual/actions/workflows/testes.yml)

**🌐 Experimente: [mari-brene-luna.vercel.app](https://mari-brene-luna.vercel.app)** · API: [luna-api-p1kw.onrender.com/docs](https://luna-api-p1kw.onrender.com/docs)

> A API roda no plano gratuito do Render, que desliga após 15 min sem uso. Um workflow agendado (`.github/workflows/manter-acordada.yml`) chama `/api/saude` a cada 10 min para mantê-la acordada; se mesmo assim ela estiver dormindo, o site avisa "acordando…" (até ~50 s).

A Luna é uma assistente de voz em português. Você chama pelo nome — **"Luna, que horas são?"** — e ela executa e responde falando. Também roda em **modo texto**, para desenvolver e testar sem microfone.

## Personalidade

A Luna é **descontraída, nerd e com uma pitada de sarcasmo**. Ela nunca responde duas vezes seguidas com a mesma frase:

> **Você:** Luna, lembrar de revisar o currículo
> **Luna:** Salvei no banco: revisar o currículo. Commit feito ✅
>
> **Você:** Luna, cotação do bitcoin
> **Luna:** Bitcoin a 512 mil reais. Volátil igual meu humor 📈📉

Todas as falas ficam em `luna/core/personalidade.py`, separadas da lógica:

- `FALAS`: cada situação tem várias variações sorteadas.
- `PIADAS`: piadas de programação.
- `EASTER_EGGS`: respostas escondidas. Experimente "qual o sentido da vida", "sudo…", "tabs ou espaços", "funciona na minha máquina".

Os emojis aparecem no terminal, mas são removidos antes da síntese de voz.

## O que ela sabe fazer

| Área | Exemplos de comando |
|---|---|
| ⏰ Tempo | "Que horas são?" · "Que dia é hoje?" · "Timer de 10 minutos" · "Me avisa daqui a 5 minutos" · "Iniciar pomodoro" · "Cancelar timer" |
| 🔎 Web | "Pesquisar receita de bolo" · "Pesquisar lofi no YouTube" · "Quem foi Santos Dumont?" · "O que é fotossíntese?" (resumo da Wikipédia) |
| 💱 Finanças | "Cotação do dólar e do bitcoin" · "Quanto é 50 dólares em reais?" (USD, EUR, GBP, ARS, JPY, BTC, ETH) |
| ⛅ Clima | "Clima em Recife" · "Como está o tempo hoje em Natal?" · "Vai chover amanhã?" (usa a sua localização ou pergunta a cidade) |
| 📰 Notícias | "Últimas notícias" · "Notícias sobre tecnologia" |
| 🎧 Música | "Tocar Legião Urbana" (YouTube) · "Tocar Queen no Spotify" |
| 🌍 Tradução | "Como se diz bom dia em francês?" · "Traduzir para o espanhol" · "Traduzir para o português" (ouve em inglês) |
| 📝 Lembretes | "Lembrar de pagar a internet" · "Anota que a reunião é às 15h" · "Ver lembretes" · "Apagar lembrete 2" · "Limpar lembretes" |
| 💻 Sistema | "Abrir Discord" · "Desligar o computador em 40 minutos" / "em meia hora" · "Cancelar desligamento" |
| 💬 Conversa | "Quem é você?" · "O que você sabe fazer?" · "Conta uma piada" · "Tchau" |

## Instalação

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-voz.txt   # modo voz (inclui o núcleo)
# ou só: pip install -r requirements.txt para o modo texto
```

`PyAudio` precisa do PortAudio: `sudo apt install portaudio19-dev` (Linux) ou `brew install portaudio` (macOS). No Windows o wheel já vem pronto. O `playsound` fica fixado em 1.2.2 porque a 1.3.0 tem bugs no Windows.

## Uso

```bash
python main.py                 # voz, exige dizer "Luna" antes do comando
python main.py --sem-ativacao  # voz, qualquer frase é comando
python main.py --texto         # teclado (não precisa de microfone nem das libs de áudio)
```

## API web

A mesma Luna, servida por HTTP para o front-end. O navegador cuida da voz e executa as ações; a API devolve falas e ações em JSON.

```bash
pip install -r requirements-web.txt
uvicorn luna.web.api:app --reload
# documentação interativa: http://localhost:8000/docs
```

| Rota | Corpo | Retorno |
|---|---|---|
| `GET /api/saude` | — | `{"status": "ok"}` |
| `POST /api/sessoes` | `{"sessao_id"?}` | saudação e o `sessao_id` |
| `POST /api/comando` | `{"frase", "sessao_id"?, "local"?: {"lat", "lon"}}` | resposta da Luna |
| `GET /api/habilidades` | — | `[{nome, descricao, exemplo}]` disponíveis na web |

```bash
curl -s localhost:8000/api/comando -H 'Content-Type: application/json' \
     -d '{"frase": "tocar Queen", "sessao_id": "SEU_ID"}'
```
```json
{
  "sessao_id": "ywWmLIwzThi4Unt5-5FGqh2D",
  "nova_sessao": false,
  "falas": [{"texto": "Bora de Queen! 🎶", "idioma": "pt"}],
  "acoes": [{"tipo": "abrir_url", "dados": {"url": "https://open.spotify.com/search/Queen"}}],
  "habilidade": "musica.tocar",
  "aguardando_resposta": false,
  "idioma_escuta": null
}
```

- **Sessão:** o servidor gera o `sessao_id` e o cliente o guarda (por exemplo no `localStorage`) para enviá-lo em todas as chamadas. Ele mantém as perguntas pendentes ("Qual é o lembrete?") e **separa os lembretes de cada usuário**.
- **Ações na web:** `abrir_url` abre uma nova aba, `timer` vira `setTimeout` com notificação, `cancelar_timers` limpa os timers e `encerrar` desliga o microfone. Abrir programas e desligar o PC só existem no desktop.
- **Segurança:**
  - o CORS só libera as origens definidas em `LUNA_CORS_ORIGINS` (separadas por vírgula; o padrão é `http://localhost:3000`);
  - frases têm limite de 500 caracteres;
  - IDs de sessão inválidos são descartados.
- **Sessões:** ficam em memória (30 min de inatividade, no máximo 10 mil). Se o servidor reiniciar, perde-se só uma pergunta pendente; os lembretes ficam no banco (veja "Lembretes no Supabase").

## Front-end web

Interface em **React + TypeScript (Vite)** na pasta `web/`: chat, botão de microfone e voz da Luna, tudo pelo navegador.

```bash
cd web
cp .env.example .env          # VITE_API_URL=http://localhost:8000
npm install
npm run dev                   # http://localhost:3000 (com a API rodando)
```

- **Voz:** usa a Web Speech API. O `SpeechRecognition` escuta e o `speechSynthesis` fala, sem custo e sem chave. O reconhecimento funciona no Chrome e no Edge; nos outros navegadores dá para digitar.
- **Ações no navegador:**
  - `abrir_url` abre uma nova aba e também vira um botão na mensagem ("Abrir no YouTube ↗"), caso o navegador bloqueie o pop-up;
  - `timer` mostra uma contagem regressiva e avisa por voz e por notificação;
  - os timers podem ser cancelados por voz ou pelo ×.
- **Conversa por voz:** quando a Luna faz uma pergunta ("Qual é o lembrete?"), o microfone reabre sozinho. Na tradução para o português, ele escuta em inglês.
- **Estado no navegador:** a sessão (com os lembretes) e a opção de silenciar ficam no `localStorage`. O mudo vale até ser desligado e é conferido **antes de cada frase**: a Luna fala uma frase por vez, então silenciar no meio de uma resposta para na hora, inclusive no Chrome do Android, onde `speechSynthesis.cancel()` nem sempre esvazia a fila.
- **Clima sem cidade:** a localização do navegador é pedida **só quando a pessoa pergunta do clima**. As coordenadas vão arredondadas (~1 km) para a API e para o wttr.in, ficam guardadas por 6 h e não voltam a ser pedidas se a pessoa negar. Nesse caso, a Luna pergunta a cidade. No desktop, ela usa a `cidade_padrao`.
- **Ajuda:** o botão `?` lista as habilidades disponíveis na web; tocar num exemplo envia o comando.
- **Acessibilidade:** a conversa é um `role="log"` com `aria-live`, os botões têm rótulos, a navegação funciona pelo teclado e as animações respeitam `prefers-reduced-motion`.

### Funcionamento offline

O site **não é instalável pelo navegador**: não tem manifesto nem botão de instalar. O app oficial é o APK (abaixo), que abre este mesmo site.

- **Service worker** (`web/public/sw.js`, registrado só no build de produção). Ele deixa o site e o APK mais rápidos e faz abrir sem internet:
  - a navegação busca na rede primeiro e, sem internet, usa a última versão guardada;
  - os arquivos com hash em `/assets/` vêm do cache;
  - **as chamadas à API nunca passam pelo cache**.
  Ao mudar a estratégia, troque `VERSAO` no topo do arquivo.
- **Comando pela URL:** `/?comando=ver%20lembretes` executa o comando assim que a Luna fica online. Depois disso, `?comando` e `?origem` saem da URL.
- **Cabeçalhos** (`web/vercel.json`): o `sw.js` vai sem cache, para as atualizações chegarem na hora; os `/assets/` vão como imutáveis.

### App Android (APK)

A pasta `android/` empacota o site como **Trusted Web Activity**: um app Android de verdade (ícone, tela de abertura, notificações) que abre a Luna em tela cheia usando o Chrome do aparelho. A interface continua sendo o front web, então toda atualização no site já aparece no app.

- **Baixar:** [luna.apk](https://github.com/mari-brene/luna-assistente-virtual/releases/latest/download/luna.apk). No celular, permita "instalar apps desconhecidos" quando o Android pedir.
- **Build:** o workflow `apk.yml` (GitHub Actions) gera e assina o APK a cada mudança em `android/` e publica em *Releases*. Também dá para rodar manualmente em Actions → apk → *Run workflow*.
- **Assinatura:** os segredos `LUNA_KEYSTORE_B64` (keystore em base64) e `LUNA_KEYSTORE_SENHA` ficam em *Settings → Secrets → Actions*. A impressão digital SHA-256 dessa chave fica em `web/public/.well-known/assetlinks.json`, e é ela que prova ao Android que o app e o site são da mesma dona: sem isso, aparece uma barra de endereço no topo. Sem os segredos, o workflow usa uma chave temporária.
- **Play Store:** o mesmo projeto gera o pacote da loja com `gradle -p android bundleRelease`.

### Teste ponta a ponta

`web/e2e/teste_front.py` abre o **build de produção no Chromium** (Playwright) e conversa com o `ServicoLuna` real, com a voz simulada. São 22 cenários: texto, voz, pergunta com o microfone reabrindo, timers, links, ajuda, mudo, recarregar a página, isolamento entre usuários, servidor offline, servidor acordando, IA (com Gemini simulado), mudo no meio da fala, clima com localização permitida e negada, e layout no celular.

```bash
cd web && npm run build && cd ..
pip install playwright && python -m playwright install chromium
python web/e2e/teste_front.py
python web/e2e/teste_offline.py # não instalável, service worker, assetlinks, offline e comando pela URL
```

## Deploy

| Parte | Onde | Como |
|---|---|---|
| API | Render | `render.yaml` na raiz (Blueprint). Defina `LUNA_CORS_ORIGINS` com a URL do front |
| Front | Vercel | Root Directory `web`, framework Vite, variável `VITE_API_URL` com a URL da API |

### Lembretes no Supabase

Sem configuração, os lembretes ficam em SQLite (`dados/luna.db`), o que é ótimo no desktop e em desenvolvimento. Em produção, o disco do Render é apagado a cada deploy, então os lembretes vão para o **Supabase**:

1. Crie um projeto no Supabase e rode `supabase/lembretes.sql` no SQL Editor. O arquivo cria a tabela com RLS ligado e sem policies, então só o backend acessa.
2. Em **Project Settings → API Keys**, copie a URL do projeto e uma chave **secret** (`sb_secret_...`).
3. No Render, defina `SUPABASE_URL` e `SUPABASE_SECRET_KEY`. Pronto: a API passa a usar o Supabase sozinha.

A conexão é feita pela API REST (PostgREST) com `requests`, sem SDK. A chave secret vai **só** no header `apikey`, porque as chaves novas não são JWT. A chave legada `service_role` também é aceita.

| Variável | Para quê |
|---|---|
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | ativam o Supabase (as duas juntas) |
| `LUNA_DB` | caminho do SQLite quando o Supabase não está configurado |
| `LUNA_FUSO` | fuso da hora, da data e dos lembretes (padrão: `fuso_horario` do `config.json`, `America/Sao_Paulo`). O servidor roda em UTC, então a Luna nunca usa o relógio dele |
| `LUNA_CORS_ORIGINS` | origens liberadas no CORS |
| `GEMINI_API_KEY` | ativa a IA de conversa |
| `GROQ_API_KEY`, `CEREBRAS_API_KEY`, `MISTRAL_API_KEY`, `OPENROUTER_API_KEY`, `XAI_API_KEY` | ativam os outros provedores |
| `<PROVEDOR>_MODELO` | modelo(s) de cada provedor (lista separada por vírgula) |
| `LUNA_IA_ORDEM` | ordem da fila (padrão `gemini,groq,cerebras,mistral,openrouter,grok`) |
| `LUNA_IA_POR_SESSAO`, `LUNA_IA_POR_MINUTO` | limites de uso da IA |

## IA de conversa (vários provedores, gratuitos primeiro)

Quando nenhuma habilidade reconhece a frase, a Luna pode responder usando **vários provedores de IA em fila**, com a mesma personalidade e em respostas curtas, feitas para serem faladas. Sem chave, ela continua dizendo "não entendi".

```
"qual o maior planeta?"                        → IA conversa: "Júpiter, o grandalhão do sistema solar 🪐"
"e quantas luas ele tem?"                      → IA lembra do contexto (6 últimas trocas por sessão)
"lembra de comprar pão depois do almoço, pfv"  → IA chama executar_comando("lembrar de comprar pão depois do almoço")
"clima em Curitiba"  →  "e amanhã?"            → IA completa pelo contexto: "clima amanhã em Curitiba"
"que horas são?"                               → comando local, não gasta IA
```

### Function calling

A IA recebe uma única ferramenta, `executar_comando(frase)`, e a lista de exemplos de comandos disponíveis na plataforma. Quando o pedido corresponde a um comando, ela **reescreve a frase no formato que o roteador entende**, e a frase passa pelo **mesmo roteador e pelas mesmas habilidades** de sempre. A IA nunca acessa nada diretamente.

- **Memória compartilhada:** os comandos locais também entram na memória da conversa. Por isso o "e amanhã?" depois de "clima em Curitiba" funciona.
- **Segurança:** comandos destrutivos (`desligar o computador`, `apagar lembrete`, `limpar lembretes`) **não são executados por interpretação**. A Luna pede que o usuário diga a frase explícita.
- **Sem recursão:** se o comando sugerido não existir, a resposta é "não entendi"; a frase não volta para a IA.
- A resposta traz `via_ia: true`, e o front mostra o selo **✨ IA**.

- **Ativar:** defina a chave de **pelo menos um** provedor no servidor (no Render, nunca no front). Só entram na fila os provedores que têm chave:

  | Provedor | Chave | Modelo padrão | Plano |
  |---|---|---|---|
  | Google Gemini | `GEMINI_API_KEY` | `gemini-3.8-flash` | gratuito |
  | Groq | `GROQ_API_KEY` | `openai/gpt-oss-120b` | gratuito |
  | Cerebras | `CEREBRAS_API_KEY` | `gpt-oss-120b` | gratuito |
  | Mistral | `MISTRAL_API_KEY` | `mistral-small-latest` | gratuito (dados usados para treino) |
  | OpenRouter | `OPENROUTER_API_KEY` | `openrouter/free` | gratuito (modelos `:free`) |
  | Grok (xAI) | `XAI_API_KEY` | `grok-4-1-fast-reasoning` | **pago** |

  O modelo de cada um muda com `<PROVEDOR>_MODELO` (por exemplo `GROQ_MODELO`), que aceita uma lista separada por vírgula. Exceto o Gemini, todos usam o mesmo cliente no formato OpenAI (`luna/ia/openai_compat.py`).
- **Fila com troca automática:** a ordem padrão é `gemini,groq,cerebras,mistral,openrouter,grok`, gratuitos primeiro e pago por último, e pode ser mudada em `LUNA_IA_ORDEM`. Quando um provedor fica sem cota (429), sobrecarregado (5xx) ou sem o modelo (404), o próximo responde, com a mesma persona, a mesma memória e a mesma ferramenta `executar_comando`.
- **Pausa automática:** quem falhou sai da fila por um tempo (5 min sem cota, 3 min sobrecarregado ou lento, 10 min outros erros, 6 h modelo inexistente), e as próximas mensagens vão direto para quem está funcionando, sem esperar. Se todos estiverem pausados, a Luna avisa na hora, sem gastar nenhuma chamada. Qualquer outro erro (chave recusada, requisição recusada) também passa para o próximo e fica registrado como `ERROR` no log, para a configuração errada não passar despercebida.
- **Implementação:** chamada REST ao `generateContent`, sem SDK (`luna/ia/`). Instruções de sistema com a persona, histórico curto por sessão, os "pensamentos" do modelo descartados, markdown removido e resposta cortada para caber na fala.
- **Proteção da cota:** limite por sessão (`LUNA_IA_POR_SESSAO`, padrão 20 por hora) e global (`LUNA_IA_POR_MINUTO`, padrão 10 por minuto). Quando estoura, a Luna avisa com humor e os comandos continuam funcionando.
- **Modelo:** `GEMINI_MODELO` (padrão `gemini-3.8-flash`). Aceita uma lista separada por vírgula, por exemplo `gemini-4-hydrogen,gemini-3.8-flash`: se um modelo estiver sobrecarregado (5xx) ou não existir (404), a Luna passa para o próximo. Se o modelo não aceitar `thinkingConfig`, o cliente repete a chamada sem ele.
- **Falhas e lentidão:** cada chamada tem limite de 5 s para conectar e 12 s para responder, e o mesmo modelo não é tentado de novo. Uma mensagem gasta no máximo 25 s percorrendo a fila; depois disso, a Luna avisa em vez de travar. Sobrecarga, modelo inexistente (404) ou cota esgotada (429) passam para o próximo modelo da lista, já que a cota é por modelo. Rede, cota (429), bloqueio de segurança ou resposta vazia viram uma fala amigável e um log no servidor; nunca derrubam a API.

## Configuração — `config.json`

- `nome` / `palavra_ativacao`: identidade e a palavra que a desperta
- `cidade_padrao`: usada no **desktop** quando você pergunta só "clima" (na web, a Luna usa a localização do navegador ou pergunta a cidade)
- `fuso_horario`: fuso da hora e da data faladas (o servidor pode estar em UTC)
- `musica_padrao`: onde "tocar …" abre a busca: `youtube` (padrão) ou `spotify`. Dizer o serviço na frase ("… no Spotify") tem prioridade
- `pomodoro`: minutos de foco e pausa
- `programas` / `apelidos_programas`: o que ela consegue abrir, com o comando de cada sistema operacional (`Windows`, `Linux`, `Darwin`)

## Arquitetura

O **núcleo** recebe uma frase e devolve uma `Resposta` estruturada. Ele nunca fala nem executa nada sozinho. Quem decide **como** falar e **como** executar cada ação é o **cliente**: o terminal (`main.py`) ou o navegador, via API.

```
frase ──► Luna.processar(frase, sessao) ──► Resposta
                                              ├─ falas:  [Fala(texto, idioma)]
                                              ├─ acoes:  [Acao("abrir_url", {url}), Acao("timer", {segundos, mensagem}) ...]
                                              ├─ aguardando_resposta / idioma_escuta
                                              └─ habilidade: "clima.clima"
```

```
main.py                    cliente desktop: palavra de ativação + loop
config.json
luna/
  core/
    assistente.py          Luna.processar(): roteia, executa a habilidade, trata erros e perguntas pendentes
    resposta.py            Resposta, Fala, Acao (serializável em JSON)
    sessao.py              estado entre frases (pergunta pendente, histórico)
    contexto.py            o que a habilidade usa: falar, dizer, acao, abrir_url, agendar, perguntar
    registro.py            @habilidade: registro e roteamento por regex, com filtro de plataforma
    personalidade.py       todas as falas, piadas e easter eggs
    texto.py               normalização (sem acento/pontuação) com mapa para o texto original
  habilidades/             uma área por arquivo (sem efeitos colaterais: só montam a Resposta)
  ia/                      IA de conversa (Gemini via REST), persona e limites de uso
  armazenamento/            onde os lembretes ficam: SQLite (local) ou Supabase (produção)
  web/
    api.py                 FastAPI: rotas, validação (Pydantic), CORS
    servico.py             casos de uso da web, sem depender de framework
    sessoes.py             sessões em memória com TTL e limite
  clientes/
    executor.py            executa as ações no PC (navegador, timers, programas, shutdown)
    voz.py                 ModoVoz (SpeechRecognition + gTTS) e ModoTexto
tests/                     pytest: roteamento, habilidades (APIs mockadas), sessões, API
web/                       front-end React + TypeScript (Vite)
  src/App.tsx              conversa, envio de comandos, microfone
  src/api.ts               cliente da API (timeout, erros)
  src/voz.ts               Web Speech API: escutar e falar
  src/acoes.ts             executa as ações no navegador
  e2e/teste_front.py       teste ponta a ponta no Chromium
dados/luna.db              lembretes locais (SQLite; LUNA_DB muda o caminho)
supabase/lembretes.sql     tabela de lembretes para produção
```

### Plataformas

Algumas habilidades só existem no desktop, como abrir programas e desligar o PC. Elas são marcadas com `plataformas=("desktop",)`. Uma instância com `Luna(config, plataforma="web")` não as enxerga, e o comando "ajuda" lista só o que está disponível em cada plataforma.

### Criando uma habilidade

```python
# luna/habilidades/dado.py
import random
from ..core.registro import habilidade

@habilidade(r"\brolar (?:um )?dado(?: de (?P<lados>\d+) lados)?",
            descricao="Rola um dado", exemplo="Rolar um dado de 20 lados")
def rolar(ctx, lados="6"):
    ctx.dizer("dado", valor=random.randint(1, int(lados)))
    # e em personalidade.py: "dado": ["Deu {valor} 🎲", "Rolou... {valor}!"]
```

Depois, importe o módulo em `luna/habilidades/__init__.py`. A habilidade já aparece no comando "ajuda".

- Os padrões são aplicados ao comando **normalizado** (minúsculo, sem acento e sem pontuação).
- Grupos em `livres=("nome",)` chegam como o usuário falou, com acentos e maiúsculas.
- `prioridade` desempata quando dois padrões casam (maior vence).

O que uma habilidade pode usar no `ctx`:

| Método | Efeito |
|---|---|
| `ctx.dizer("chave", **valores)` | fala uma variação da personalidade |
| `ctx.falar(texto, idioma="pt")` | fala um texto livre |
| `ctx.abrir_url(url)` | ação `abrir_url` |
| `ctx.agendar(segundos, mensagem)` | ação `timer` |
| `ctx.acao(tipo, **dados)` | qualquer outra ação |
| `ctx.perguntar(texto, continuar=fn, **dados)` | faz uma pergunta; a próxima frase vai para `fn(ctx, resposta=..., **dados)`. "Deixa pra lá" cancela |

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

São 239 testes, que rodam em menos de 1 segundo, sem internet e sem tocar no sistema:

- as APIs são simuladas e cada teste usa um SQLite temporário, e um PostgREST falso em memória testa o Supabase com os filtros e headers reais;
- a API é testada de ponta a ponta com o `TestClient`, incluindo validação, CORS e fluxo de sessão;
- um teste garante que **o exemplo de cada habilidade aciona a própria habilidade**, para o "ajuda" nunca mentir;
- a CI roda no GitHub Actions a cada push, com Python 3.10 a 3.15. O front passa por typecheck, build e pelo teste E2E no Chromium, que guarda as capturas de tela como artefato.

## APIs usadas (nenhuma exige chave)

AwesomeAPI (cotações) · wttr.in (clima) · Google News RSS (notícias) · Wikipédia REST (resumos) · MyMemory, via `translate` (tradução)

## Tecnologias

Python 3.10+ · FastAPI · Pydantic · Gemini · Groq · Cerebras · Mistral · OpenRouter · Grok · Supabase · React 19 · TypeScript · Vite · Web Speech API · Playwright · SpeechRecognition · PyAudio · gTTS · playsound · Beautiful Soup 4 · translate · requests · sqlite3 · threading

## Lembretes com hora, notificações, conta, mãos livres, voz neural e streaming

### Lembretes com data e hora
- **Interpretação** (`luna/core/datas.py`): "amanhã às 9", "sexta à tarde", "daqui a 2 horas", "dia 20/12 às 14h30", "ao meio-dia". A expressão de tempo sai do texto ("pagar o boleto amanhã às 9" → "pagar o boleto"). Sem hora, vira só uma anotação.
- **Disparo** (`luna/avisos.py`): a API roda um laço a cada `LUNA_AVISOS_S` segundos (padrão 30). Ele pega os lembretes vencidos, envia a notificação a todos os aparelhos inscritos do usuário e marca como avisados.

### Notificações push (`luna/push.py`)
- Web Push implementado direto com `cryptography`: conteúdo cifrado em aes128gcm (RFC 8291) e servidor identificado por JWT ES256 (VAPID, RFC 8292).
- Só aceita endpoints de serviços de push conhecidos (FCM, Mozilla, Apple, Windows), para a API não virar proxy de URLs arbitrárias.
- Inscrições mortas (404/410) são apagadas.
- No APK, as notificações aparecem como notificações nativas do Android.
- Endpoints: `GET /api/push/chave`, `POST /api/push/inscrever`, `POST /api/push/cancelar`.

### Conta (`luna/web/contas.py`)
- **Login no front:** pelo Supabase Auth, com código ou link mágico por e-mail, usando só a chave publicável.
- **Token:** a API valida o `Authorization: Bearer` perguntando ao próprio Supabase (`/auth/v1/user`), com cache de 5 minutos. Não há segredo de JWT para guardar.
- **Dono dos dados:** `Sessao.usuario` é `u:<id da conta>` quando há login e o ID da sessão quando é anônimo.
- **Entrar na conta:** `POST /api/conta/entrar` traz para a conta os lembretes e as inscrições feitos sem login.

### Mãos livres (`web/src/maosLivres.ts`)
- O reconhecimento de voz fica ligado o tempo todo e só envia o que vem depois de "Luna".
- "Luna" sozinho deixa a escuta atenta por 8 segundos.
- A escuta pausa enquanto a Luna fala, religa sozinha quando o Chrome a encerra e mantém a tela acesa (Wake Lock).

### Voz neural (`luna/voz_neural.py`)
- `GET /api/voz?texto=` devolve MP3 com vozes neurais (edge-tts), com cache em memória.
- O front toca o áudio e, se falhar, usa a voz do navegador.
- O mudo pausa o áudio na hora.

### Streaming (`POST /api/comando/stream`)
- Em NDJSON: linhas `{"tipo":"pedaco"}` enquanto a IA escreve (SSE do Gemini e dos provedores compatíveis com OpenAI) e uma linha final `{"tipo":"resposta"}`, no mesmo formato de `/api/comando`.
- Se um provedor cair depois de já ter mostrado texto, a fila não passa para o próximo, para não repetir a resposta.

### Configuração

| Onde | Variável | Para quê |
|---|---|---|
| Render | `VAPID_PRIVATE_KEY` | notificações (gere com `python -m luna.push`) |
| Render | `VAPID_SUBJECT` | contato, ex.: `mailto:voce@exemplo.com` |
| Render | `LUNA_VOZ` (opcional) | voz neural, ex.: `pt-BR-ThalitaNeural`; `LUNA_VOZ_NEURAL=0` desliga |
| Vercel | `VITE_SUPABASE_URL` | login |
| Vercel | `VITE_SUPABASE_PUBLISHABLE_KEY` | login (chave **publicável**, `sb_publishable_...`) |
| Supabase | `supabase/lembretes.sql` | rodar de novo: cria as colunas `quando`/`avisado` e a tabela `inscricoes_push` |
| Supabase | Authentication → URL Configuration | Site URL `https://mari-brene-luna.vercel.app` |
| Supabase | Authentication → Emails → Magic Link | incluir `{{ .Token }}` no modelo para o e-mail trazer o código |

### Testes de ponta a ponta
- `web/e2e/teste_front.py`: 25 cenários, incluindo mãos livres, voz neural e streaming.
- `web/e2e/teste_conta_avisos.py`: login com código e com link, sincronização entre aparelhos, logout, inscrição no push e notificação entregue ao service worker pelo DevTools.
- `web/e2e/teste_offline.py`: o site não é instalável pelo navegador, funciona offline e publica o `assetlinks.json`.
