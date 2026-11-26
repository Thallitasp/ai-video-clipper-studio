import html
import math
from typing import Any, Dict, List
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

MIN_AMOSTRAS_TREINO = 100


def sigmoid_estavel(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def rotular_amostras_relativo(amostras: List[Dict[str, Any]]) -> List[int]:
    if not amostras:
        return []
    metricas = [
        max(float(a.get("views", 0)), float(a.get("retencao", 0.0)))
        for a in amostras
    ]
    mediana = float(np.median(metricas))
    return [1 if m >= mediana else 0 for m in metricas]


def treinar_e_comparar_auc(
    X: List[List[float]],
    y: List[int],
) -> Dict[str, Any]:
    if len(X) < MIN_AMOSTRAS_TREINO or len(y) < MIN_AMOSTRAS_TREINO:
        raise ValueError(
            f"Amostras insuficientes para treinar com segurança: mínimo de {MIN_AMOSTRAS_TREINO}, recebido {len(X)}."
        )

    X_arr = np.asarray(X, dtype=np.float64) / 100.0
    y_arr = np.asarray(y, dtype=int)

    if len(np.unique(y_arr)) < 2:
        raise ValueError("É necessário haver pelo menos duas classes (0 e 1) nos rótulos para calcular AUC.")

    modelo = make_pipeline(
        StandardScaler(),
        LogisticRegression(max_iter=1000, random_state=42),
    )
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    probs_oof = cross_val_predict(modelo, X_arr, y_arr, cv=cv, method="predict_proba")[:, 1]
    auc_cv = float(roc_auc_score(y_arr, probs_oof))

    modelo.fit(X_arr, y_arr)
    return {
        "amostras": int(len(y_arr)),
        "auc_cv": round(auc_cv, 4),
        "modelo": modelo,
    }


def gerar_painel_html(itens: List[Dict[str, Any]]) -> str:
    linhas = []
    for it in itens:
        titulo_seguro = html.escape(str(it.get("titulo") or "Sem título"))
        score_seguro = html.escape(str(it.get("score") or 0))
        linhas.append(f"<li><strong>{titulo_seguro}</strong> — Score: {score_seguro}</li>")
    return f"<!DOCTYPE html><html lang='pt-BR'><body><ul>{''.join(linhas)}</ul></body></html>"