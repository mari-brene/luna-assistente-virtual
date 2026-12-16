# 🌙 Luna — assistente virtual

[![testes](https://github.com/mari-brene/luna-assistente-virtual/actions/workflows/testes.yml/badge.svg)](https://github.com/mari-brene/luna-assistente-virtual/actions/workflows/testes.yml)

A **Luna** é uma assistente virtual por voz, em português, com personalidade descontraída e um toque nerd. Você fala com ela (ou digita) e ela responde falando: diz as horas e o clima, cria lembretes que avisam no celular, toca música, traduz, conta piadas e conversa com ajuda de IA.

**🌐 Usar no navegador:** [mari-brene-luna.vercel.app](https://mari-brene-luna.vercel.app) · **📱 App Android:** [baixar o APK](https://github.com/mari-brene/luna-assistente-virtual/releases/latest/download/luna.apk)

<p align="center"><img src="docs/demo.gif" alt="Demonstração da Luna: horas, lembrete com hora marcada e conversa com IA" width="320"></p>

## O que ela faz

- 🎙️ Conversa por voz, com modo mãos livres: é só dizer *"Luna, …"*
- ⏰ Lembretes com data e hora (*"me lembra de pagar o boleto amanhã às 9"*), com notificação no celular
- ⛅ Clima, 💱 cotações, 📰 notícias, 🎵 música no YouTube, 🌐 tradução, ⏱️ timers e pomodoro
- ✨ Conversa com IA quando o pedido não é um comando
- 👤 Conta com login por e-mail, com os lembretes sincronizados entre aparelhos

## Tecnologias

| Parte | Tecnologias |
|---|---|
| Núcleo e API | **Python**, **FastAPI**, pytest |
| Interface web | **React**, **TypeScript**, Vite, Web Speech API, service worker |
| App Android | Trusted Web Activity (Gradle), gerado no GitHub Actions |
| Dados e login | **Supabase** (PostgreSQL e Auth) |
| IA | Gemini, Groq e Mistral, com troca automática entre os planos gratuitos |
| Voz | voz neural (edge-tts) e Web Speech API |
| Notificações | Web Push (VAPID), implementado com `cryptography` |
| Deploy e CI | Render, Vercel, GitHub Actions e testes de ponta a ponta com Playwright |

## Rodar localmente

```bash
pip install -r requirements-web.txt
uvicorn luna.web.api:app --reload          # API em http://localhost:8000/docs

cd web && npm install && npm run dev        # site em http://localhost:3000
```

Os detalhes de arquitetura, configuração, deploy e testes estão na [documentação técnica](docs/TECNICO.md).

---

Feita por [Maria Clara Brene](https://github.com/mari-brene) · [LinkedIn](https://linkedin.com/in/maria-clara-galvao) · [Privacidade](https://mari-brene-luna.vercel.app/privacidade.html)
