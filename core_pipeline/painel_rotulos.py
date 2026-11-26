import os
import csv
import json
import hashlib
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ARQUIVO_ROTULOS = os.path.join("assets", "dataset_rotulos.json")
ARQUIVO_PESOS_ML = os.path.join("assets", "pesos_ranker_ml.json")
PAINEL_HTML = os.path.join("3_prontos_shorts_tiktok", "painel_rotulos.html")


def gerar_id_estavel_corte(nome_vod, inicio, fim):
    chave = f"{nome_vod}|{round(float(inicio), 1)}|{round(float(fim), 1)}"
    return hashlib.sha1(chave.encode("utf-8")).hexdigest()[:12]


def _carregar_rotulos():
    if os.path.exists(ARQUIVO_ROTULOS):
        try:
            with open(ARQUIVO_ROTULOS, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _salvar_rotulos(dados):
    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_ROTULOS, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def pontuar_com_modelo_ml(features_dict):
    if not os.path.exists(ARQUIVO_PESOS_ML):
        return None
    try:
        with open(ARQUIVO_PESOS_ML, "r", encoding="utf-8") as f:
            modelo = json.load(f)
        pesos = modelo.get("pesos", {})
        bias = float(modelo.get("bias", 0.0))
        soma = bias
        for k, w in pesos.items():
            soma += float(features_dict.get(k, 0.0)) * float(w)
        prob = 1.0 / (1.0 + pow(2.718281828, -max(-15.0, min(15.0, soma))))
        return round(prob * 100.0)
    except Exception:
        return None


def importar_metricas_csv(caminho_csv):
    if not os.path.exists(caminho_csv):
        return 0
    rotulos = _carregar_rotulos()
    atualizados = 0
    with open(caminho_csv, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter=";"):
            cid = (row.get("ID_Estavel") or "").strip()
            views_txt = (row.get("Views_Reais") or "").strip()
            ret_txt = (row.get("Retencao_Media_Pct") or "").strip()
            if not cid or (not views_txt and not ret_txt):
                continue
            views = float(views_txt.replace(".", "").replace(",", ".")) if views_txt else 0.0
            ret = float(ret_txt.replace("%", "").replace(",", ".")) if ret_txt else 0.0
            bom = 1 if (views >= 2500 or ret >= 68.0) else 0
            reg = rotulos.setdefault(cid, {})
            reg.update({"label": bom, "views": views, "retencao": ret})
            atualizados += 1
    _salvar_rotulos(rotulos)
    return atualizados


def treinar_e_comparar_auc():
    rotulos = _carregar_rotulos()
    amostras = [v for v in rotulos.values() if "label" in v and "features" in v]
    if len(amostras) < 10:
        return {"ok": False, "motivo": f"Amostras insuficientes ({len(amostras)}/10 mínimas)."}

    chaves = list(amostras[0]["features"].keys())
    pesos = {k: 0.01 for k in chaves}
    bias = -1.5
    lr = 0.002

    for _ in range(250):
        for a in amostras:
            y = float(a["label"])
            feats = a["features"]
            z = bias + sum(float(feats.get(k, 0.0)) * pesos[k] for k in chaves)
            pred = 1.0 / (1.0 + pow(2.718281828, -max(-15.0, min(15.0, z))))
            erro = y - pred
            bias += lr * erro
            for k in chaves:
                pesos[k] += lr * erro * (float(feats.get(k, 0.0)) / 100.0)

    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_PESOS_ML, "w", encoding="utf-8") as f:
        json.dump({"pesos": pesos, "bias": bias, "total_amostras": len(amostras)}, f, indent=2)
    return {"ok": True, "total_amostras": len(amostras)}


def gerar_painel_html(itens_aprovados, itens_controle=None):
    os.makedirs("3_prontos_shorts_tiktok", exist_ok=True)
    todos = (itens_aprovados or []) + (itens_controle or [])
    cards = []
    for it in todos:
        cards.append(f"""
        <div style="background:#12121d;border:1px solid #232338;border-radius:12px;padding:12px;">
          <video src="{it['video']}" controls style="width:100%;max-height:340px;border-radius:8px;background:#000;"></video>
          <h4 style="margin:8px 0 4px;color:#00f5ff;font-family:sans-serif;">{it['titulo']} (Score {it['score']})</h4>
          <p style="font-size:12px;color:#aaa;font-family:sans-serif;">{it.get('motivo','')}</p>
        </div>""")

    html = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>AI Video Clipper Studio — Painel de Calibração</title></head>
<body style="background:#09090f;color:#fff;font-family:sans-serif;padding:24px;">
  <h2>AI Video Clipper Studio — Revisão de Cortes Gerados</h2>
  <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px;">
    {''.join(cards)}
  </div>
</body></html>"""
    with open(PAINEL_HTML, "w", encoding="utf-8") as f:
        f.write(html)


def iniciar_servidor_rotulos(porta=8765):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory="3_prontos_shorts_tiktok", **kwargs)

        def log_message(self, format, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{porta}/painel_rotulos.html"