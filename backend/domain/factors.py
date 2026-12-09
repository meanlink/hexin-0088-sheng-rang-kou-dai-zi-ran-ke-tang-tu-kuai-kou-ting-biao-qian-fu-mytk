import hashlib
import threading

from sklearn.decomposition import FactorAnalysis
from sklearn.discriminant_analysis import QuadraticDiscriminantAnalysis
from sklearn.preprocessing import StandardScaler

# 标准固定：参照库不变时，标准化/因子/判别模型只拟合一次并复用。
_lock = threading.Lock()
_cache: dict[str, dict] = {}


def _fingerprint(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(str(row["fingerprint"]).encode())
        digest.update(str(row["density"]).encode())
        digest.update(repr(list(row["response"])).encode())
    return digest.hexdigest()


def _model(rows):
    key = _fingerprint(rows)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    with _lock:
        cached = _cache.get(key)
        if cached is not None:
            return cached
        training = [r["response"] for r in rows]
        scaler = StandardScaler().fit(training)
        baseline = scaler.transform(training)
        factor = FactorAnalysis(n_components=2, random_state=88).fit(baseline)
        embedded = factor.transform(baseline)
        classifier = QuadraticDiscriminantAnalysis(reg_param=0.25).fit(
            embedded, [r["density"] for r in rows]
        )
        cached = {"scaler": scaler, "factor": factor, "classifier": classifier}
        _cache.clear()
        _cache[key] = cached
        return cached


def infer(rows, values):
    bundle = _model(rows)
    place = bundle["factor"].transform(bundle["scaler"].transform([values]))
    probabilities = bundle["classifier"].predict_proba(place)[0]
    idx = int(probabilities.argmax())
    return {
        "predicted": str(bundle["classifier"].classes_[idx]),
        "confidence": float(probabilities[idx]),
        "projection": [float(value) for value in place[0]],
        "training_rows": len(rows),
    }
