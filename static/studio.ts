interface UiVersionInfo {
  versao: string;
  data: string;
}

interface NichoMeta {
  hashtags: string;
  resumo: string;
  temaSugerido: TemaVisual | null;
}

type ModoExecucao = "link" | "local" | "render_shorts" | "longo";
type TemaVisual = "light" | "dark" | "vicecity";
type StatusExecucao = "ocioso" | "executando" | "cancelando" | "concluido" | "erro" | "cancelado";

interface EstadoPipeline {
  status?: StatusExecucao | string;
  etapa?: string;
  progresso?: number;
  logs?: string[];
}

interface VideoBrutoItem {
  caminho: string;
  nome: string;
  tamanho_mb: number;
}

interface CenaStoryboardItem {
  numero: number;
  arquivo_esperado: string;
  narracao: string;
  prompt_visual: string;
  movimento: string;
  duracao_seg: number;
}

interface StoryboardPayload {
  hook: string;
  cenas: CenaStoryboardItem[];
}

interface ShortItem {
  pasta: string;
  video_a: string;
  video_b?: string | null;
  capa?: string | null;
  score: number;
  tipo: string;
  hook_a: string;
  hook_b?: string;
  titulo_youtube?: string;
  descricao_youtube?: string;
  legenda_tiktok?: string;
  hashtags?: string;
  motivo?: string;
}

interface SerieHistoricoItem {
  elenco?: string;
}

interface ConfigCanal {
  perfil_ativo?: string;
  channel_name?: string;
  channel_handle?: string;
  channel_url?: string;
  niche_preset?: string;
  default_hashtags?: string;
  modelo_ollama?: string;
  modelo_whisper?: string;
  bgm_path?: string;
  bgm_volume?: number;
  bgm_ducking?: boolean;
}

interface HardwareConfigResponse {
  ok?: boolean;
  hardware?: unknown;
  config_atual?: ConfigCanal;
  perfis?: Record<string, ConfigCanal>;
  erro?: string;
}

declare global {
  interface Window {
    lucide?: {
      createIcons: () => void;
    };
    abrirAba: (nome: string, btn: HTMLElement) => void;
    selecionarModo: (modo: ModoExecucao, btn: HTMLElement) => void;
    aplicarTemaVisual: (tema: string, salvarLocal?: boolean) => void;
    aplicarHashtagsPorNicho: (nicho: string, sobrescreverCampo?: boolean) => void;
    aoMudarNicho: (nicho: string) => void;
    carregarVideosBrutos: () => Promise<void>;
    iniciarPipeline: () => Promise<void>;
    cancelarPipeline: () => Promise<void>;
    carregarShorts: () => Promise<void>;
    trocarAB: (idx: number, srcVideo: string, hookTxt: string, btn: HTMLElement) => void;
    copiarTexto: (texto: string, rotulo: string) => void;
    abrirPastaShort: (pasta: string) => Promise<void>;
    abrirPastaCenas: () => Promise<void>;
    preencherElencoSerie: () => void;
    gerarApenasStoryboard: () => Promise<void>;
    iniciarDark: (usarSbAtual?: boolean) => Promise<void>;
    iniciarRebrand: () => Promise<void>;
    aplicarPresetHardware: () => Promise<void>;
    trocarPerfilRapido: (nomePerfil: string) => Promise<void>;
    salvarNovoPerfil: () => Promise<void>;
    salvarConfiguracoes: (mostrarFeedback?: boolean) => Promise<void>;
  }
}

const UI_VERSION: UiVersionInfo = {
  versao: "v1.7.0",
  data: "2026-11-26",
};

const NICHO_META: Record<string, NichoMeta> = {
  gta: {
    hashtags: "#GTAVI #GTA6 #ViceCity #Gameplay #Shorts",
    resumo: "Sinais: áudio, variação visual, facecam, emoção e chat.",
    temaSugerido: "vicecity",
  },
  podcast_futebol: {
    hashtags: "#Futebol #PodcastFutebol #Resenha #CortesPodcast #Shorts",
    resumo: "Sinais: foco em energia de áudio e emoção/fala (sem varredura visual).",
    temaSugerido: null,
  },
  evangelho: {
    hashtags: "#Fe #Reflexao #PalavraDeDeus #Evangelho #Shorts",
    resumo: "Fluxo autoral / dark com roteiro e narração próprios.",
    temaSugerido: null,
  },
};

const TEMAS_VALIDOS = new Set<TemaVisual>(["light", "dark", "vicecity"]);

let modoAtual: ModoExecucao = "link";
let shortsCache: ShortItem[] = [];
let seriesCache: Record<string, SerieHistoricoItem> = {};

function getInput(id: string): HTMLInputElement | null {
  return document.getElementById(id) as HTMLInputElement | null;
}

function getTextArea(id: string): HTMLTextAreaElement | null {
  return document.getElementById(id) as HTMLTextAreaElement | null;
}

function getSelect(id: string): HTMLSelectElement | null {
  return document.getElementById(id) as HTMLSelectElement | null;
}

function escapeAttr(val: string): string {
  return String(val || "")
    .replace(/\\/g, "\\\\")
    .replace(/'/g, "\\'")
    .replace(/`/g, "");
}

function atualizarRodapeVersao(): void {
  const tagEl = document.getElementById("ui-version-tag");
  const dateEl = document.getElementById("ui-version-date");
  if (tagEl) tagEl.textContent = UI_VERSION.versao;
  if (dateEl) dateEl.textContent = `Atualizado em ${UI_VERSION.data}`;
}

function aplicarTemaVisual(tema: string, salvarLocal = true): void {
  const escolhido: TemaVisual = TEMAS_VALIDOS.has(tema as TemaVisual) ? (tema as TemaVisual) : "light";
  document.body.setAttribute("data-theme", escolhido);

  const topSel = getSelect("top-tema-select");
  const cfgSel = getSelect("cfg-tema-visual");
  if (topSel) topSel.value = escolhido;
  if (cfgSel) cfgSel.value = escolhido;

  if (salvarLocal) {
    try {
      localStorage.setItem("studio_ui_theme", escolhido);
    } catch {
      // ignora erro de storage em modo restrito
    }
  }
}

function aplicarHashtagsPorNicho(nicho: string, sobrescreverCampo = true): void {
  const chave = NICHO_META[nicho] ? nicho : "gta";
  const meta = NICHO_META[chave];
  const hint = document.getElementById("niche-resumo-hint");
  if (hint) hint.textContent = meta.resumo;

  const hashInput = getInput("cfg-default-hashtags");
  if (sobrescreverCampo && hashInput) {
    hashInput.value = meta.hashtags;
  }
}

function aoMudarNicho(nicho: string): void {
  aplicarHashtagsPorNicho(nicho, true);
  const meta = NICHO_META[nicho];
  if (meta && meta.temaSugerido) {
    aplicarTemaVisual(meta.temaSugerido, true);
  }
}

function abrirAba(nome: string, btn: HTMLElement): void {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("is-active"));
  document.querySelectorAll(".nav-tab").forEach((b) => b.classList.remove("is-active"));

  const painel = document.getElementById("tab-" + nome);
  if (painel) painel.classList.add("is-active");
  btn.classList.add("is-active");

  if (nome === "shorts") void carregarShorts();
  if (nome === "dark") void carregarSeriesInfo();
  if (nome === "hardware" || nome === "identidade") void carregarHardwareEConfig();
}

function selecionarModo(modo: ModoExecucao, btn: HTMLElement): void {
  modoAtual = modo;
  document.querySelectorAll(".mode-option").forEach((b) => b.classList.remove("is-active"));
  btn.classList.add("is-active");

  const campoLink = document.getElementById("campo-link");
  const campoLocal = document.getElementById("campo-local");
  if (campoLink) {
    campoLink.style.display = modo === "link" ? "block" : "none";
  }
  if (campoLocal) {
    campoLocal.style.display = modo === "local" ? "block" : "none";
  }
  if (modo === "local") {
    void carregarVideosBrutos();
  }
}

async function carregarVideosBrutos(): Promise<void> {
  const container = document.getElementById("lista-videos-locais");
  if (!container) return;
  container.innerHTML = "<span class='field-hint'>Buscando arquivos em 1_brutos/...</span>";

  try {
    const resp = await fetch("/api/brutos");
    const data = (await resp.json()) as { videos?: VideoBrutoItem[] };
    const videos = data.videos || [];

    if (videos.length === 0) {
      container.innerHTML = "<span class='field-hint'>Nenhum vídeo encontrado em 1_brutos/.</span>";
      return;
    }

    container.innerHTML = videos
      .map(
        (v, idx) => `
      <label class="local-video-row">
        <span class="checkbox-row" style="min-width:0;">
          <input type="checkbox" class="chk-video-local" value="${escapeAttr(v.caminho)}" ${idx === 0 ? "checked" : ""} />
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${v.nome}</span>
        </span>
        <span class="local-video-meta mono tabular-num">${v.tamanho_mb} MB</span>
      </label>`
      )
      .join("");
  } catch {
    container.innerHTML = "<span class='field-hint'>Falha ao listar vídeos de 1_brutos/.</span>";
  }
}

function obterVideosLocaisSelecionados(): string[] {
  const checks = Array.from(document.querySelectorAll(".chk-video-local")) as HTMLInputElement[];
  return checks.filter((c) => c.checked).map((c) => c.value);
}

function atualizarEstadoUI(estado: EstadoPipeline): void {
  const dot = document.getElementById("status-dot");
  const txt = document.getElementById("status-text");
  const btnIniciar = document.getElementById("btn-iniciar") as HTMLButtonElement | null;
  const btnRebrand = document.getElementById("btn-rebrand") as HTMLButtonElement | null;
  const btnDark = document.getElementById("btn-dark") as HTMLButtonElement | null;

  const cancels = [
    document.getElementById("btn-cancelar") as HTMLButtonElement | null,
    document.getElementById("btn-cancelar-reb") as HTMLButtonElement | null,
    document.getElementById("btn-cancelar-dark") as HTMLButtonElement | null,
  ];

  if (txt) txt.textContent = estado.etapa || "Ocioso";
  if (dot) {
    dot.className = "status-dot";
    if (estado.status === "executando") dot.classList.add("is-running");
    if (estado.status === "cancelando") dot.classList.add("is-canceling");
    if (estado.status === "erro") dot.classList.add("is-error");
  }

  const ativo = estado.status === "executando" || estado.status === "cancelando";
  if (btnIniciar) btnIniciar.disabled = ativo;
  if (btnRebrand) btnRebrand.disabled = ativo;
  if (btnDark) btnDark.disabled = ativo;

  cancels.forEach((b) => {
    if (!b) return;
    b.style.display = ativo ? "inline-flex" : "none";
    b.disabled = estado.status === "cancelando";
  });

  const pct = estado.progresso || 0;
  const progPct = document.getElementById("prog-pct");
  const progFill = document.getElementById("prog-fill") as HTMLElement | null;
  if (progPct) progPct.textContent = `${pct}%`;
  if (progFill) progFill.style.width = `${pct}%`;

  const logBox = document.getElementById("log-box");
  if (logBox && estado.logs && estado.logs.length > 0) {
    logBox.textContent = estado.logs.join("\n");
    logBox.scrollTop = logBox.scrollHeight;
  }
}

async function iniciarPipeline(): Promise<void> {
  const chkLongo = getInput("chk-gerar-longo");
  const videosSelecionados = modoAtual === "local" ? obterVideosLocaisSelecionados() : [];

  if (modoAtual === "local" && videosSelecionados.length === 0) {
    alert("Selecione pelo menos um vídeo baixado para cortar.");
    return;
  }

  const payload = {
    modo: modoAtual,
    url: getTextArea("inp-url")?.value ?? "",
    qtd_shorts: parseInt(getInput("inp-qtd")?.value || "6", 10),
    trecho: getInput("inp-trecho")?.value ?? "",
    tema: getInput("inp-tema")?.value ?? "",
    gerar_longo: Boolean(chkLongo?.checked),
    videos_selecionados: videosSelecionados,
  };

  const resp = await fetch("/api/executar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    const errData = (await resp.json()) as { erro?: string };
    alert(errData.erro || "Falha ao iniciar.");
  }
}

async function carregarSeriesInfo(): Promise<void> {
  const resp = await fetch("/api/series");
  const data = (await resp.json()) as {
    series?: Record<string, SerieHistoricoItem>;
    cenas_prontas_na_pasta?: number;
  };
  seriesCache = data.series || {};

  const badge = document.getElementById("cenas-status-badge");
  if (badge) {
    badge.textContent = `${data.cenas_prontas_na_pasta || 0} cenas em assets/cenas_episodio`;
  }

  const dl = document.getElementById("lista-series-existentes");
  if (dl) {
    dl.innerHTML = Object.keys(seriesCache)
      .map((s) => `<option value="${s}">`)
      .join("");
  }
}

function preencherElencoSerie(): void {
  const nome = (getInput("dark-serie")?.value || "").trim();
  const elencoArea = getTextArea("dark-elenco");
  if (nome && seriesCache[nome]?.elenco && elencoArea) {
    elencoArea.value = seriesCache[nome].elenco || "";
  }
}

async function abrirPastaCenas(): Promise<void> {
  await fetch("/api/abrir-cenas", { method: "POST" });
  setTimeout(() => void carregarSeriesInfo(), 1000);
}

function coletarPayloadDark(usarSbAtual = false) {
  return {
    tema: getInput("dark-tema")?.value ?? "",
    nome_serie: getInput("dark-serie")?.value ?? "",
    elenco_universo: getTextArea("dark-elenco")?.value ?? "",
    duracao_seg: parseInt(getInput("dark-duracao")?.value || "60", 10),
    midia_fundo: getInput("dark-midia")?.value ?? "",
    usar_continuidade: Boolean(getInput("dark-continuidade")?.checked),
    usar_storyboard_atual: usarSbAtual,
  };
}

async function gerarApenasStoryboard(): Promise<void> {
  const payload = coletarPayloadDark(false);
  const resp = await fetch("/api/storyboard", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = (await resp.json()) as { erro?: string; storyboard?: StoryboardPayload };
  if (!resp.ok || !data.storyboard) {
    alert(data.erro || "Erro ao gerar storyboard.");
    return;
  }

  const sb = data.storyboard;
  const card = document.getElementById("storyboard-card");
  const titulo = document.getElementById("sb-titulo");
  const lista = document.getElementById("sb-cenas-lista");

  if (card) card.style.display = "block";
  if (titulo) titulo.textContent = `${sb.hook} — ${sb.cenas.length} cenas`;
  if (lista) {
    lista.innerHTML = sb.cenas
      .map(
        (c) => `
      <div class="scene-card">
        <div class="scene-head">
          <strong>Cena ${String(c.numero).padStart(2, "0")} • ${c.arquivo_esperado}</strong>
          <span class="p-tag mono">${c.movimento} • ${c.duracao_seg}s</span>
        </div>
        <p style="margin:0 0 6px;"><strong>Narração:</strong> ${c.narracao}</p>
        <div class="prompt-strip">
          <code style="font-size:12px;word-break:break-word;">${c.prompt_visual}</code>
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="copiarTexto('${escapeAttr(c.prompt_visual)}', 'Prompt da Cena ${c.numero}')">Copiar</button>
        </div>
      </div>`
      )
      .join("");
  }
}

async function iniciarDark(usarSbAtual = false): Promise<void> {
  const resp = await fetch("/api/gerar-dark", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(coletarPayloadDark(usarSbAtual)),
  });
  if (!resp.ok) {
    const errData = (await resp.json()) as { erro?: string };
    alert(errData.erro || "Falha ao renderizar episódio.");
  } else {
    void carregarSeriesInfo();
  }
}

async function iniciarRebrand(): Promise<void> {
  const payload = {
    entrada: getInput("reb-entrada")?.value ?? "",
    hook: getInput("reb-hook")?.value ?? "",
    formato: getSelect("reb-formato")?.value ?? "1",
    ja_tem_legenda: Boolean(getInput("reb-sem-legenda")?.checked),
  };
  const resp = await fetch("/api/rebrand", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    const errData = (await resp.json()) as { erro?: string };
    alert(errData.erro || "Falha ao iniciar rebrand.");
  }
}

async function cancelarPipeline(): Promise<void> {
  await fetch("/api/cancelar", { method: "POST" });
}

function copiarTexto(texto: string, rotulo: string): void {
  void navigator.clipboard.writeText(texto || "").then(() => {
    alert(`${rotulo} copiado.`);
  });
}

async function abrirPastaShort(pasta: string): Promise<void> {
  await fetch("/api/abrir-pasta", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pasta_short: pasta }),
  });
}

async function carregarShorts(): Promise<void> {
  const grid = document.getElementById("shorts-grid");
  if (!grid) return;
  grid.innerHTML = "<p style='color:var(--p-text-muted-color)'>Carregando cortes...</p>";

  const resp = await fetch("/api/shorts");
  const data = (await resp.json()) as { shorts?: ShortItem[] };
  shortsCache = data.shorts || [];

  if (shortsCache.length === 0) {
    grid.innerHTML = "<p style='color:var(--p-text-muted-color)'>Nenhum vídeo encontrado em 3_prontos_shorts_tiktok/.</p>";
    return;
  }

  grid.innerHTML = shortsCache
    .map((s, idx) => {
      const legFull = `${s.legenda_tiktok || ""}\n${s.hashtags || ""}`.trim();
      const tituloCopiar = s.titulo_youtube || s.hook_a || "";
      return `
      <article class="short-item">
        <video id="vid-${idx}" src="${s.video_a}" controls poster="${s.capa || ""}"></video>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <span class="p-tag mono tabular-num">Score ${s.score} • ${s.tipo}</span>
          ${
            s.video_b
              ? `
            <div class="ab-group">
              <button type="button" class="ab-pill is-active" onclick="trocarAB(${idx}, '${escapeAttr(s.video_a)}', '${escapeAttr(s.hook_a)}', this)">A</button>
              <button type="button" class="ab-pill" onclick="trocarAB(${idx}, '${escapeAttr(s.video_b)}', '${escapeAttr(s.hook_b || "")}', this)">B</button>
            </div>`
              : ""
          }
        </div>
        <strong id="hook-${idx}" style="font-size:14px;">${s.hook_a}</strong>
        <p style="margin:0;font-size:12.5px;color:var(--p-text-secondary);">${s.titulo_youtube || s.motivo || ""}</p>
        <div class="button-row">
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="copiarTexto('${escapeAttr(tituloCopiar)}', 'Título')">Título</button>
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="copiarTexto('${escapeAttr(legFull)}', 'Legenda')">Legenda</button>
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="abrirPastaShort('${escapeAttr(s.pasta)}')">Pasta</button>
        </div>
      </article>`;
    })
    .join("");
}

function trocarAB(idx: number, srcVideo: string, hookTxt: string, btn: HTMLElement): void {
  const vid = document.getElementById("vid-" + idx) as HTMLVideoElement | null;
  const hook = document.getElementById("hook-" + idx);
  if (vid) vid.src = srcVideo;
  if (hook) hook.textContent = hookTxt;

  if (btn.parentElement) {
    btn.parentElement.querySelectorAll(".ab-pill").forEach((b) => b.classList.remove("is-active"));
  }
  btn.classList.add("is-active");
}

function popularSelectPerfis(perfis: Record<string, ConfigCanal> | undefined, ativo: string | undefined): void {
  const sel = getSelect("top-perfil-select");
  if (!sel) return;
  const nomes = Object.keys(perfis || {});
  if (!nomes.length) nomes.push("Canal Principal");
  sel.innerHTML = nomes
    .map((n) => `<option value="${n}" ${n === ativo ? "selected" : ""}>${n}</option>`)
    .join("");
}

async function trocarPerfilRapido(nomePerfil: string): Promise<void> {
  const resp = await fetch("/api/perfis/ativar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome_perfil: nomePerfil }),
  });
  if (resp.ok) {
    void carregarHardwareEConfig();
  }
}

async function salvarNovoPerfil(): Promise<void> {
  const nome =
    (getInput("cfg-perfil-nome")?.value || "").trim() ||
    (getInput("cfg-channel-name")?.value || "").trim();
  if (!nome) {
    alert("Informe um nome para o perfil.");
    return;
  }
  await salvarConfiguracoes(false);
  const resp = await fetch("/api/perfis/salvar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome_perfil: nome }),
  });
  if (resp.ok) {
    const data = (await resp.json()) as HardwareConfigResponse;
    popularSelectPerfis(data.perfis, nome);
    alert(`Perfil "${nome}" salvo.`);
  }
}

async function carregarHardwareEConfig(): Promise<void> {
  const resp = await fetch("/api/hardware");
  const data = (await resp.json()) as HardwareConfigResponse;
  const hwInfo = document.getElementById("hw-info");
  if (hwInfo) {
    hwInfo.textContent = JSON.stringify(data.hardware, null, 2);
  }

  const c = data.config_atual || {};
  const nichoAtual = NICHO_META[c.niche_preset || ""] ? (c.niche_preset as string) : "gta";
  popularSelectPerfis(data.perfis, c.perfil_ativo || c.channel_name);

  const perfilNomeEl = getInput("cfg-perfil-nome");
  const nicheEl = getSelect("cfg-niche");
  const hashEl = getInput("cfg-default-hashtags");
  const chNameEl = getInput("cfg-channel-name");
  const chHandleEl = getInput("cfg-channel-handle");
  const chUrlEl = getInput("cfg-channel-url");
  const ollamaEl = getInput("cfg-ollama");
  const whisperEl = getInput("cfg-whisper");
  const bgmPathEl = getInput("cfg-bgm-path");
  const bgmVolEl = getInput("cfg-bgm-vol");
  const bgmDuckEl = getInput("cfg-bgm-ducking");

  if (perfilNomeEl) perfilNomeEl.value = c.perfil_ativo || "";
  if (nicheEl) nicheEl.value = nichoAtual;
  aplicarHashtagsPorNicho(nichoAtual, false);
  if (hashEl) hashEl.value = c.default_hashtags || NICHO_META[nichoAtual].hashtags;
  if (chNameEl) chNameEl.value = c.channel_name || "";
  if (chHandleEl) chHandleEl.value = c.channel_handle || "";
  if (chUrlEl) chUrlEl.value = c.channel_url || "";
  if (ollamaEl) ollamaEl.value = c.modelo_ollama || "qwen2.5:14b";
  if (whisperEl) whisperEl.value = c.modelo_whisper || "large-v3-turbo";
  if (bgmPathEl) bgmPathEl.value = c.bgm_path || "";
  if (bgmVolEl) bgmVolEl.value = String(c.bgm_volume ?? 0.14);
  if (bgmDuckEl) bgmDuckEl.checked = c.bgm_ducking !== false;

  try {
    const temaSalvo = localStorage.getItem("studio_ui_theme");
    if (temaSalvo && TEMAS_VALIDOS.has(temaSalvo as TemaVisual)) {
      aplicarTemaVisual(temaSalvo, false);
    }
  } catch {
    // ignora erro de storage
  }
}

async function aplicarPresetHardware(): Promise<void> {
  const resp = await fetch("/api/hardware/aplicar-preset", { method: "POST" });
  const data = (await resp.json()) as HardwareConfigResponse;
  if (data.ok) {
    const hwInfo = document.getElementById("hw-info");
    if (hwInfo) hwInfo.textContent = JSON.stringify(data.hardware, null, 2);
    alert("Preset aplicado.");
  }
}

async function salvarConfiguracoes(mostrarFeedback = true): Promise<void> {
  const nichoSelecionado = getSelect("cfg-niche")?.value || "gta";
  const hashtagsDigitadas =
    (getInput("cfg-default-hashtags")?.value || "").trim() ||
    (NICHO_META[nichoSelecionado]?.hashtags ?? "");

  const payload = {
    config: {
      niche_preset: nichoSelecionado,
      default_hashtags: hashtagsDigitadas,
      channel_name: getInput("cfg-channel-name")?.value ?? "",
      channel_handle: getInput("cfg-channel-handle")?.value ?? "",
      channel_url: getInput("cfg-channel-url")?.value ?? "",
      modelo_ollama: getInput("cfg-ollama")?.value ?? "qwen2.5:14b",
      modelo_whisper: getInput("cfg-whisper")?.value ?? "large-v3-turbo",
      bgm_path: getInput("cfg-bgm-path")?.value ?? "",
      bgm_volume: parseFloat(getInput("cfg-bgm-vol")?.value || "0.14"),
      bgm_ducking: Boolean(getInput("cfg-bgm-ducking")?.checked),
    },
  };

  const resp = await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (resp.ok && mostrarFeedback) {
    const fb = document.getElementById("cfg-feedback");
    if (fb) {
      fb.textContent = "Configurações salvas.";
      setTimeout(() => {
        fb.textContent = "";
      }, 3000);
    }
  }
}

function conectarWS(): void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/progresso`);
  ws.onmessage = (ev) => {
    atualizarEstadoUI(JSON.parse(ev.data) as EstadoPipeline);
  };
  ws.onclose = () => {
    setTimeout(conectarWS, 1500);
  };
}

window.abrirAba = abrirAba;
window.selecionarModo = selecionarModo;
window.aplicarTemaVisual = aplicarTemaVisual;
window.aplicarHashtagsPorNicho = aplicarHashtagsPorNicho;
window.aoMudarNicho = aoMudarNicho;
window.carregarVideosBrutos = carregarVideosBrutos;
window.iniciarPipeline = iniciarPipeline;
window.cancelarPipeline = cancelarPipeline;
window.carregarShorts = carregarShorts;
window.trocarAB = trocarAB;
window.copiarTexto = copiarTexto;
window.abrirPastaShort = abrirPastaShort;
window.abrirPastaCenas = abrirPastaCenas;
window.preencherElencoSerie = preencherElencoSerie;
window.gerarApenasStoryboard = gerarApenasStoryboard;
window.iniciarDark = iniciarDark;
window.iniciarRebrand = iniciarRebrand;
window.aplicarPresetHardware = aplicarPresetHardware;
window.trocarPerfilRapido = trocarPerfilRapido;
window.salvarNovoPerfil = salvarNovoPerfil;
window.salvarConfiguracoes = salvarConfiguracoes;

if (window.lucide) {
  window.lucide.createIcons();
}

atualizarRodapeVersao();

try {
  const temaInicial = localStorage.getItem("studio_ui_theme");
  if (temaInicial && TEMAS_VALIDOS.has(temaInicial as TemaVisual)) {
    aplicarTemaVisual(temaInicial, false);
  }
} catch {
  // ignora erro de storage
}

conectarWS();
void carregarHardwareEConfig();