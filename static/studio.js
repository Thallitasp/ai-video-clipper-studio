"use strict";
const UI_VERSION = {
    versao: "v1.6.0",
    data: "2026-11-26",
};
const NICHO_META = {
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
const TEMAS_VALIDOS = new Set(["light", "dark", "vicecity"]);
let modoAtual = "link";
let shortsCache = [];
let seriesCache = {};
function getInput(id) {
    return document.getElementById(id);
}
function getTextArea(id) {
    return document.getElementById(id);
}
function getSelect(id) {
    return document.getElementById(id);
}
function escapeAttr(val) {
    return String(val || "")
        .replace(/\\/g, "\\\\")
        .replace(/'/g, "\\'")
        .replace(/`/g, "");
}
function atualizarRodapeVersao() {
    const tagEl = document.getElementById("ui-version-tag");
    const dateEl = document.getElementById("ui-version-date");
    if (tagEl)
        tagEl.textContent = UI_VERSION.versao;
    if (dateEl)
        dateEl.textContent = `Atualizado em ${UI_VERSION.data}`;
}
function aplicarTemaVisual(tema, salvarLocal = true) {
    const escolhido = TEMAS_VALIDOS.has(tema) ? tema : "light";
    document.body.setAttribute("data-theme", escolhido);
    const topSel = getSelect("top-tema-select");
    const cfgSel = getSelect("cfg-tema-visual");
    if (topSel)
        topSel.value = escolhido;
    if (cfgSel)
        cfgSel.value = escolhido;
    if (salvarLocal) {
        try {
            localStorage.setItem("studio_ui_theme", escolhido);
        }
        catch {
            // ignora erro de storage em modo restrito
        }
    }
}
function aplicarHashtagsPorNicho(nicho, sobrescreverCampo = true) {
    const chave = NICHO_META[nicho] ? nicho : "gta";
    const meta = NICHO_META[chave];
    const hint = document.getElementById("niche-resumo-hint");
    if (hint)
        hint.textContent = meta.resumo;
    const hashInput = getInput("cfg-default-hashtags");
    if (sobrescreverCampo && hashInput) {
        hashInput.value = meta.hashtags;
    }
}
function aoMudarNicho(nicho) {
    aplicarHashtagsPorNicho(nicho, true);
    const meta = NICHO_META[nicho];
    if (meta && meta.temaSugerido) {
        aplicarTemaVisual(meta.temaSugerido, true);
    }
}
function abrirAba(nome, btn) {
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("is-active"));
    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.remove("is-active"));
    const painel = document.getElementById("tab-" + nome);
    if (painel)
        painel.classList.add("is-active");
    btn.classList.add("is-active");
    if (nome === "shorts")
        void carregarShorts();
    if (nome === "dark")
        void carregarSeriesInfo();
    if (nome === "hardware" || nome === "identidade")
        void carregarHardwareEConfig();
}
function selecionarModo(modo, btn) {
    modoAtual = modo;
    document.querySelectorAll(".mode-option").forEach((b) => b.classList.remove("is-active"));
    btn.classList.add("is-active");
    const campoLink = document.getElementById("campo-link");
    if (campoLink) {
        campoLink.style.display = modo === "link" ? "block" : "none";
    }
}
function atualizarEstadoUI(estado) {
    const dot = document.getElementById("status-dot");
    const txt = document.getElementById("status-text");
    const btnIniciar = document.getElementById("btn-iniciar");
    const btnRebrand = document.getElementById("btn-rebrand");
    const btnDark = document.getElementById("btn-dark");
    const cancels = [
        document.getElementById("btn-cancelar"),
        document.getElementById("btn-cancelar-reb"),
        document.getElementById("btn-cancelar-dark"),
    ];
    if (txt)
        txt.textContent = estado.etapa || "Ocioso";
    if (dot) {
        dot.className = "status-dot";
        if (estado.status === "executando")
            dot.classList.add("is-running");
        if (estado.status === "cancelando")
            dot.classList.add("is-canceling");
        if (estado.status === "erro")
            dot.classList.add("is-error");
    }
    const ativo = estado.status === "executando" || estado.status === "cancelando";
    if (btnIniciar)
        btnIniciar.disabled = ativo;
    if (btnRebrand)
        btnRebrand.disabled = ativo;
    if (btnDark)
        btnDark.disabled = ativo;
    cancels.forEach((b) => {
        if (!b)
            return;
        b.style.display = ativo ? "inline-flex" : "none";
        b.disabled = estado.status === "cancelando";
    });
    const pct = estado.progresso || 0;
    const progPct = document.getElementById("prog-pct");
    const progFill = document.getElementById("prog-fill");
    if (progPct)
        progPct.textContent = `${pct}%`;
    if (progFill)
        progFill.style.width = `${pct}%`;
    const logBox = document.getElementById("log-box");
    if (logBox && estado.logs && estado.logs.length > 0) {
        logBox.textContent = estado.logs.join("\n");
        logBox.scrollTop = logBox.scrollHeight;
    }
}
async function iniciarPipeline() {
    const chkLongo = getInput("chk-gerar-longo");
    const payload = {
        modo: modoAtual,
        url: getTextArea("inp-url")?.value ?? "",
        qtd_shorts: parseInt(getInput("inp-qtd")?.value || "6", 10),
        trecho: getInput("inp-trecho")?.value ?? "",
        tema: getInput("inp-tema")?.value ?? "",
        gerar_longo: Boolean(chkLongo?.checked),
    };
    const resp = await fetch("/api/executar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!resp.ok) {
        const errData = (await resp.json());
        alert(errData.erro || "Falha ao iniciar.");
    }
}
async function carregarSeriesInfo() {
    const resp = await fetch("/api/series");
    const data = (await resp.json());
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
function preencherElencoSerie() {
    const nome = (getInput("dark-serie")?.value || "").trim();
    const elencoArea = getTextArea("dark-elenco");
    if (nome && seriesCache[nome]?.elenco && elencoArea) {
        elencoArea.value = seriesCache[nome].elenco || "";
    }
}
async function abrirPastaCenas() {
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
async function gerarApenasStoryboard() {
    const payload = coletarPayloadDark(false);
    const resp = await fetch("/api/storyboard", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    const data = (await resp.json());
    if (!resp.ok || !data.storyboard) {
        alert(data.erro || "Erro ao gerar storyboard.");
        return;
    }
    const sb = data.storyboard;
    const card = document.getElementById("storyboard-card");
    const titulo = document.getElementById("sb-titulo");
    const lista = document.getElementById("sb-cenas-lista");
    if (card)
        card.style.display = "block";
    if (titulo)
        titulo.textContent = `${sb.hook} — ${sb.cenas.length} cenas`;
    if (lista) {
        lista.innerHTML = sb.cenas
            .map((c) => `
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
      </div>`)
            .join("");
    }
}
async function iniciarDark(usarSbAtual = false) {
    const resp = await fetch("/api/gerar-dark", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(coletarPayloadDark(usarSbAtual)),
    });
    if (!resp.ok) {
        const errData = (await resp.json());
        alert(errData.erro || "Falha ao renderizar episódio.");
    }
    else {
        void carregarSeriesInfo();
    }
}
async function iniciarRebrand() {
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
        const errData = (await resp.json());
        alert(errData.erro || "Falha ao iniciar rebrand.");
    }
}
async function cancelarPipeline() {
    await fetch("/api/cancelar", { method: "POST" });
}
function copiarTexto(texto, rotulo) {
    void navigator.clipboard.writeText(texto || "").then(() => {
        alert(`${rotulo} copiado.`);
    });
}
async function abrirPastaShort(pasta) {
    await fetch("/api/abrir-pasta", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pasta_short: pasta }),
    });
}
async function carregarShorts() {
    const grid = document.getElementById("shorts-grid");
    if (!grid)
        return;
    grid.innerHTML = "<p style='color:var(--text-muted)'>Carregando cortes...</p>";
    const resp = await fetch("/api/shorts");
    const data = (await resp.json());
    shortsCache = data.shorts || [];
    if (shortsCache.length === 0) {
        grid.innerHTML = "<p style='color:var(--text-muted)'>Nenhum vídeo encontrado em 3_prontos_shorts_tiktok/.</p>";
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
          ${s.video_b
            ? `
            <div class="ab-group">
              <button type="button" class="ab-pill is-active" onclick="trocarAB(${idx}, '${escapeAttr(s.video_a)}', '${escapeAttr(s.hook_a)}', this)">A</button>
              <button type="button" class="ab-pill" onclick="trocarAB(${idx}, '${escapeAttr(s.video_b)}', '${escapeAttr(s.hook_b || "")}', this)">B</button>
            </div>`
            : ""}
        </div>
        <strong id="hook-${idx}" style="font-size:14px;">${s.hook_a}</strong>
        <p style="margin:0;font-size:12.5px;color:var(--text-secondary);">${s.titulo_youtube || s.motivo || ""}</p>
        <div class="button-row">
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="copiarTexto('${escapeAttr(tituloCopiar)}', 'Título')">Título</button>
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="copiarTexto('${escapeAttr(legFull)}', 'Legenda')">Legenda</button>
          <button type="button" class="p-button p-button-secondary p-button-sm" onclick="abrirPastaShort('${escapeAttr(s.pasta)}')">Pasta</button>
        </div>
      </article>`;
    })
        .join("");
}
function trocarAB(idx, srcVideo, hookTxt, btn) {
    const vid = document.getElementById("vid-" + idx);
    const hook = document.getElementById("hook-" + idx);
    if (vid)
        vid.src = srcVideo;
    if (hook)
        hook.textContent = hookTxt;
    if (btn.parentElement) {
        btn.parentElement.querySelectorAll(".ab-pill").forEach((b) => b.classList.remove("is-active"));
    }
    btn.classList.add("is-active");
}
function popularSelectPerfis(perfis, ativo) {
    const sel = getSelect("top-perfil-select");
    if (!sel)
        return;
    const nomes = Object.keys(perfis || {});
    if (!nomes.length)
        nomes.push("Canal Principal");
    sel.innerHTML = nomes
        .map((n) => `<option value="${n}" ${n === ativo ? "selected" : ""}>${n}</option>`)
        .join("");
}
async function trocarPerfilRapido(nomePerfil) {
    const resp = await fetch("/api/perfis/ativar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nome_perfil: nomePerfil }),
    });
    if (resp.ok) {
        void carregarHardwareEConfig();
    }
}
async function salvarNovoPerfil() {
    const nome = (getInput("cfg-perfil-nome")?.value || "").trim() ||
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
        const data = (await resp.json());
        popularSelectPerfis(data.perfis, nome);
        alert(`Perfil "${nome}" salvo.`);
    }
}
async function carregarHardwareEConfig() {
    const resp = await fetch("/api/hardware");
    const data = (await resp.json());
    const hwInfo = document.getElementById("hw-info");
    if (hwInfo) {
        hwInfo.textContent = JSON.stringify(data.hardware, null, 2);
    }
    const c = data.config_atual || {};
    const nichoAtual = NICHO_META[c.niche_preset || ""] ? c.niche_preset : "gta";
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
    if (perfilNomeEl)
        perfilNomeEl.value = c.perfil_ativo || "";
    if (nicheEl)
        nicheEl.value = nichoAtual;
    aplicarHashtagsPorNicho(nichoAtual, false);
    if (hashEl)
        hashEl.value = c.default_hashtags || NICHO_META[nichoAtual].hashtags;
    if (chNameEl)
        chNameEl.value = c.channel_name || "";
    if (chHandleEl)
        chHandleEl.value = c.channel_handle || "";
    if (chUrlEl)
        chUrlEl.value = c.channel_url || "";
    if (ollamaEl)
        ollamaEl.value = c.modelo_ollama || "qwen2.5:14b";
    if (whisperEl)
        whisperEl.value = c.modelo_whisper || "large-v3-turbo";
    if (bgmPathEl)
        bgmPathEl.value = c.bgm_path || "";
    if (bgmVolEl)
        bgmVolEl.value = String(c.bgm_volume ?? 0.14);
    if (bgmDuckEl)
        bgmDuckEl.checked = c.bgm_ducking !== false;
    try {
        const temaSalvo = localStorage.getItem("studio_ui_theme");
        if (temaSalvo && TEMAS_VALIDOS.has(temaSalvo)) {
            aplicarTemaVisual(temaSalvo, false);
        }
    }
    catch {
        // ignora erro de storage
    }
}
async function aplicarPresetHardware() {
    const resp = await fetch("/api/hardware/aplicar-preset", { method: "POST" });
    const data = (await resp.json());
    if (data.ok) {
        const hwInfo = document.getElementById("hw-info");
        if (hwInfo)
            hwInfo.textContent = JSON.stringify(data.hardware, null, 2);
        alert("Preset aplicado.");
    }
}
async function salvarConfiguracoes(mostrarFeedback = true) {
    const nichoSelecionado = getSelect("cfg-niche")?.value || "gta";
    const hashtagsDigitadas = (getInput("cfg-default-hashtags")?.value || "").trim() ||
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
function conectarWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/progresso`);
    ws.onmessage = (ev) => {
        atualizarEstadoUI(JSON.parse(ev.data));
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
    if (temaInicial && TEMAS_VALIDOS.has(temaInicial)) {
        aplicarTemaVisual(temaInicial, false);
    }
}
catch {
    // ignora erro de storage
}
conectarWS();
void carregarHardwareEConfig();
