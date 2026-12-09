from sklearn.decomposition import FactorAnalysis
from sklearn.discriminant_analysis import QuadraticDiscriminantAnalysis
from sklearn.preprocessing import StandardScaler


def infer(rows,values):
    training=[r["response"] for r in rows]
    scaler=StandardScaler().fit(training)
    baseline=scaler.transform(training)
    factor=FactorAnalysis(n_components=2,random_state=88).fit(baseline)
    embedded=factor.transform(baseline)
    classifier=QuadraticDiscriminantAnalysis(reg_param=0.25).fit(embedded,[r["density"] for r in rows])
    place=factor.transform(scaler.transform([values]))
    probabilities=classifier.predict_proba(place)[0]
    idx=int(probabilities.argmax())
    return {"predicted":str(classifier.classes_[idx]),"confidence":float(probabilities[idx]),
            "projection":[float(value) for value in place[0]],"training_rows":len(rows)}
