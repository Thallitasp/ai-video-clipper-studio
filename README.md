# 🎬 AI Video Clipper Studio
 
> Plataforma **local e open-source** para extrair cortes virais, renderizar vídeos verticais (**Shorts / TikTok / Reels**) e montar compilados longos (**16:9**) — tudo com IA rodando na sua própria máquina.
 
![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688?logo=fastapi&logoColor=white)
![FFmpeg](https://img.shields.io/badge/FFmpeg-GPU%20accelerated-007808?logo=ffmpeg&logoColor=white)
![Ollama](https://img.shields.io/badge/LLM-Ollama-black)
![Status](https://img.shields.io/badge/status-em%20desenvolvimento-orange)
 
O **AI Video Clipper Studio** combina análise multimodal de áudio e vídeo, transcrição local com Whisper, LLMs locais via Ollama e aceleração por GPU para automatizar o pipeline de edição de conteúdo para plataformas como o **YouTube**.
 
Criado por **Thallita Pedreira** ([@Thallitasp](https://github.com/Thallitasp)) como laboratório de estudo sobre dinâmica de plataformas de vídeo (retenção, formatos curtos e longos, capítulos, SEO e testes A/B) e uso aplicado de Inteligência Artificial em pipelines multimídia.
 
---
 
## 📑 Sumário
 
- [Principais recursos](#-principais-recursos)
- [Como funciona](#-como-funciona)
- [Pré-requisitos](#-pré-requisitos)
- [Instalação](#-instalação)
- [Uso](#-uso)
- [Estrutura do projeto](#-estrutura-do-projeto)
- [Roadmap](#-roadmap)
- [Contribuindo](#-contribuindo)
- [Licença](#-licença)
- [Autoria](#-autoria)
---
 
## ✨ Principais recursos
 
### 🖥️ Dashboard Web Studio
Interface dark-mode local construída com **FastAPI + WebSockets**:
- Barra de progresso em tempo real
- Cancelamento seguro de tarefas
- Fila de múltiplos links
- Gerador Dark por tema
- Perfis multi-canal
- Player integrado para Teste A/B
- Cópia rápida de títulos, legendas e hashtags
---

## ⚙️ Otimizador de hardware

Detecta CPU, memória RAM e GPU NVIDIA via `nvidia-smi` para recomendar presets de transcrição, LLM local e encoding no FFmpeg:

| Cenário detectado | Encoder FFmpeg |
|---|---|
| GPU NVIDIA dedicada | `h264_nvenc` |
| Sem GPU NVIDIA (fallback) | `libx264` |

---
 
| Hardware | Encoder |
|---|---|
| NVIDIA | `h264_nvenc` |
| AMD | `h264_amf` |
| Intel | `h264_qsv` |
| Apple | `h264_videotoolbox` |
| CPU (fallback) | `libx264` |
 
### 🔍 Análise multimodal de clímax
Combina vários sinais para encontrar os melhores momentos:
- Picos de energia de áudio
- Variação visual frame a frame
- Detecção de facecam
- Eventos sonoros e emoção vocal
- Densidade de chat replay
### ✂️ Edição dinâmica para retenção (9:16)
- **Jump cuts automáticos** — removem pausas sem fala nem ação visual e recalibram os timestamps da legenda.
- **Punch-in no clímax** — micro-zoom dinâmico nos momentos de maior impacto.
- **Legenda karaokê inteligente** — exibição rítmica, destaque para palavras de impacto e tradução automática para PT-BR quando o áudio original está em outro idioma.
- **Teste A/B** — gera variações de hook visual e capa para comparar aberturas.
- **Trilha de fundo com ducking** — reduz o volume da música durante fala ou narração.
### 🌑 Gerador Dark / Roteiro IA
A partir de um tema, o sistema:
1. Cria o roteiro curto via **Ollama**
2. Gera a narração com **Edge-TTS**
3. Anima as cenas com movimento dinâmico (Ken Burns / pan & zoom)
4. Aplica legenda sincronizada
### 📺 Vídeo longo monetizável (16:9)
- Teaser de abertura com flashes dos maiores destaques
- Capítulos automáticos para o YouTube
- Normalização de loudness em **-14 LUFS**
- Suporte a faixas de áudio e SEO multilíngues (`PT` / `EN` / `ES`)
---
 
## 🧭 Como funciona
 
```mermaid
flowchart LR
    A[Link / Arquivo] --> B[Download]
    B --> C[Transcrição<br/>Whisper]
    B --> D[Análise multimodal<br/>áudio + vídeo + chat]
    C --> E[LLM local<br/>Ollama]
    D --> E
    E --> F[Seleção de clímax]
    F --> G[Edição 9:16<br/>jump cuts, punch-in, legenda]
    F --> H[Compilado 16:9<br/>teaser, capítulos, LUFS]
    G --> I[Render FFmpeg<br/>acelerado por GPU]
    H --> I
```
 
---
 
## 📋 Pré-requisitos
 
- **Python 3.10+**
- **[FFmpeg](https://ffmpeg.org/download.html)** instalado e disponível no `PATH`
- **[Ollama](https://ollama.com/)** instalado, com ao menos um modelo baixado (`ollama pull <modelo>`)
- *(Opcional, recomendado)* GPU com drivers atualizados para renderização acelerada
---
 
## 🚀 Instalação
 
**1. Clone o repositório**
 
```bash
git clone https://github.com/Thallitasp/ai-video-clipper-studio.git
cd ai-video-clipper-studio
```
 
**2. Crie e ative um ambiente virtual**
 
```bash
python -m venv venv
```
 
```bash
# Windows (PowerShell)
.\venv\Scripts\activate
 
# Linux / macOS
source venv/bin/activate
```
 
**3. Instale as dependências**
 
```bash
pip install -r requirements.txt
```
 
---
 
## ▶️ Uso
 
Inicie o servidor:
 
```bash
python app.py
```
 
Depois, abra o dashboard no navegador (ajuste a porta se o seu `app.py` usar outra):
 
```
http://localhost:8000
```
 
Fluxo básico:
1. Cole um ou mais links na fila.
2. Escolha o perfil de canal e o formato (Short 9:16 ou longo 16:9).
3. Acompanhe o progresso em tempo real e baixe os cortes finalizados.
---
 
## 📁 Estrutura do projeto
 
```text
.
├── app.py                 # Servidor FastAPI, rotas REST, WebSockets e cancelamento de processos
├── inicializar.py         # Motor principal: download, análise (Whisper + Ollama), Dark, ducking e render FFmpeg
├── hardware_optimizer.py  # Diagnóstico de CPU/RAM/GPU e presets de aceleração
├── core_pipeline/         # Extração de sinais, schemas estruturados, filtro de spoilers/diversidade
│                          # <!-- TODO: seu texto original foi cortado aqui; complete a descrição -->
└── requirements.txt
```
 
---
 
## 🗺️ Roadmap
 
- [ ] Documentar variáveis de configuração e perfis de canal
- [ ] Adicionar prints / GIF demonstrando o dashboard
- [ ] Testes automatizados para o pipeline
- [ ] Imagem Docker
*(Edite conforme seus planos reais.)*
 
---
 
## 🤝 Contribuindo
 
Contribuições são bem-vindas! Abra uma *issue* para discutir ideias ou bugs, ou envie um *pull request* com uma descrição clara da mudança.
 
---
 
## 📄 Licença
 
Este projeto é distribuído sob a licença **[MIT](LICENSE)**: você pode usar, copiar, modificar e distribuir livremente, inclusive em projetos comerciais, **desde que mantenha o aviso de copyright e a licença** e dê o devido crédito ao repositório original.
 
### Como dar crédito
 
Se você usar este projeto (ou partes dele), mencione a origem, por exemplo:
 
> Baseado no [AI Video Clipper Studio](https://github.com/Thallitasp/ai-video-clipper-studio) por Thallita Pedreira ([@Thallitasp](https://github.com/Thallitasp)).
 
---
 
## 👩‍💻 Autoria
 
Projeto criado e mantido por **Thallita Pedreira** ([@Thallitasp](https://github.com/Thallitasp)) como laboratório de estudo sobre a dinâmica de plataformas como o YouTube e o desenvolvimento de soluções práticas com Inteligência Artificial.
 