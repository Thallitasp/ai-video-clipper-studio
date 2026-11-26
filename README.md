# 🎬 AI Video Clipper Studio

**AI Video Clipper Studio** é uma plataforma local e open-source de automação para extração de cortes virais, renderização de vídeos verticais (Shorts / TikTok / Reels) e montagem de compilados longos (16:9), combinando análise multimodal de áudio/vídeo, transcrição com IA, LLMs locais e aceleradores de GPU.

---

## ✨ Principais Recursos

* **Dashboard Web Studio (FastAPI + Tailwind):** Interface dark-mode local com barra de progresso em tempo real, player integrado, edição de Hooks A/B com re-renderização rápida e cópia de SEO/hashtags em 1 clique.
* **Otimizador Automático de Hardware:** Detecta GPU (NVIDIA CUDA / AMD / Intel / Apple), VRAM, RAM, threads de CPU e encoders suportados pelo FFmpeg (`h264_nvenc`, `h264_amf`, `h264_qsv`, `libx264`), aplicando perfis prontos (*Modo Leve*, *Equilibrado* ou *Ultra Studio*).
* **Análise Multimodal de Clímax:** Combina picos de energia de áudio, variação visual frame a frame, detecção de facecam (YuNet / MediaPipe), eventos sonoros, emoção vocal e densidade de chat replay.
* **Edição Dinâmica para Retenção (9:16):**
  * **Jump Cuts Automáticos:** Remove pausas mortas sem fala nem ação visual e recalibra os timestamps da legenda.
  * **Punch-In no Clímax:** Micro-zoom dinâmico (`1.12x`) nos momentos de maior impacto.
  * **Legenda Karaokê Inteligente:** Exibição rápida (2 palavras por bloco) com destaque semântico para palavras de impacto e tradução automática para PT-BR quando o áudio original está em outro idioma.
  * **Teste A/B:** Gera automaticamente duas variações de Hook visual e capa.
* **Vídeo Longo Monetizável (16:9):** Teaser de abertura com 3 flashes rápidos dos maiores destaques, capítulos automáticos para o YouTube, normalização de loudness (`-14 LUFS`) e faixas de áudio/SEO multilíngues (`PT / EN / ES`).

---

## 🛠️ Pré-requisitos

1. **Python 3.10 – 3.12**
2. **FFmpeg** instalado e disponível no `PATH` do sistema
3. **Ollama** rodando localmente com um modelo de linguagem (ex: `qwen2.5:7b` ou `qwen2.5:14b`)

---

## 🚀 Instalação e Execução

```bash
# 1. Clone o repositório
git clone [https://github.com/Thallitasp/ai-video-clipper-studio.git](https://github.com/Thallitasp/ai-video-clipper-studio.git)
cd ai-video-clipper-studio

# 2. Crie e ative o ambiente virtual
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# 3. Instale as dependências
pip install -r requirements.txt

# 4. Inicie o Studio Web (abre automaticamente em [http://127.0.0.1:8000](http://127.0.0.1:8000))
python app.py

---

### Comandos para subir no seu GitHub agora:

```bash
git init
git add .
git commit -m "feat: initial release of AI Video Clipper Studio with web UI and hardware optimizer"
git branch -M main
git remote add origin https://github.com/Thallitasp/ai-video-clipper-studio.git
git push -u origin main