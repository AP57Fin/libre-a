"""
Libre à : mise à jour automatique des performances (data.json)

Récupère les cours, convertit en euros, calcule les rendements annualisés
sur 5, 10 et 20 ans jusqu'au dernier cours connu, et écrit data.json que le
site lit au chargement.

Utilisation :
    # en ligne (clé gratuite Alpha Vantage dans la variable d'environnement)
    set ALPHAVANTAGE_API_KEY=ta_cle        (Windows)
    python update_data.py --out ../data.json

    # hors ligne, à partir de fichiers CSV déjà téléchargés
    python update_data.py --offline raw --out ../data.json

Dépendances : bibliothèque standard uniquement (urllib, csv, json).
Attention : l'offre gratuite Alpha Vantage est limitée (25 requêtes/jour,
1 par seconde) et réservée à un usage non commercial. Pour le site payant,
prendre un abonnement adapté ou un autre fournisseur sous licence.
"""
import argparse, csv, io, json, os, sys, time, urllib.request
from datetime import date, datetime, timezone

HORIZONS = (5, 10, 20)

# ---------------------------------------------------------------- configuration
# Actifs cotés en dollars : séries mensuelles ajustées (dividendes réinvestis),
# converties en euros avec EUR/USD de fin de mois.
MARKET = {
    "sp":    {"name": "Actions US (S&P 500)", "symbol": "SPY",  "proxy": "ETF SPY"},
    "world": {"name": "Actions monde",        "symbol": "URTH", "proxy": "ETF URTH (MSCI World, depuis 2012)",
              # URTH n'a pas 20 ans d'historique : valeur d'indice de secours, datée
              "fallback": {20: {"value": 9.1, "as_of": "2025-12-31", "source": "Curvo, indice MSCI World en EUR"}}},
}
# EUR/USD de fin de mois absent de la série gratuite (commence fin 2007) : BCE
FX_ANCHORS = {"2006-12": 1.3170}

# Bitcoin : dernier cours en euros via l'API, points de départ = clôtures de fin d'année en dollars
BTC_USD_YEAR_END = {2016: 965.0, 2021: 46306.45}

# Livret A : taux moyen annuel (mettre à jour en février et en août)
LIVRET_A = {2006: 2.45, 2007: 2.85, 2008: 3.70, 2009: 1.90, 2010: 1.45, 2011: 2.10, 2012: 2.25,
            2013: 1.60, 2014: 1.15, 2015: 0.90, 2016: 0.75, 2017: 0.75, 2018: 0.75, 2019: 0.75,
            2020: 0.52, 2021: 0.50, 2022: 1.38, 2023: 2.92, 2024: 3.00, 2025: 2.16,
            2026: 1.58}  # 1,5 % de février à juillet, 1,7 % depuis août

# Obligations d'État : saisie manuelle datée, faute de série gratuite fiable
BONDS = {"name": "Obligations d'État", "r": {5: -1.4, 10: -0.6, 20: 3.13}, "as_of": "2025-12-31",
         "source": "eb.rexx Government Germany (5 et 10 ans), Bloomberg Euro Government 10Y (20 ans)"}

# ---------------------------------------------------------------- récupération
def av_csv(params, key):
    q = "&".join(f"{k}={v}" for k, v in {**params, "apikey": key, "datatype": "csv", "outputsize": "full"}.items())
    with urllib.request.urlopen(f"https://www.alphavantage.co/query?{q}", timeout=60) as r:
        text = r.read().decode()
    time.sleep(1.5)  # limite : 1 requête par seconde
    if not text.startswith("timestamp"):
        raise RuntimeError(f"Réponse inattendue pour {params}: {text[:200]}")
    return text

def load(name, offline, key, params):
    if offline:
        with open(os.path.join(offline, f"{name}.csv"), encoding="utf-8") as f:
            return f.read()
    return av_csv(params, key)

def series(text, col):
    """{'AAAA-MM': valeur} à partir d'un CSV Alpha Vantage (plus récent en premier)."""
    out, last = {}, None
    for row in csv.DictReader(io.StringIO(text)):
        m = row["timestamp"][:7]
        out.setdefault(m, float(row[col]))
        last = last or row["timestamp"]
    return out, last

# ---------------------------------------------------------------- calculs
def cagr(v0, v1, years):
    return round(((v1 / v0) ** (1 / years) - 1) * 100, 2)

def back(month, years):
    y, m = map(int, month.split("-"))
    return f"{y - years:04d}-{m:02d}"

def market_returns(px, fx, latest_month):
    """Rendements annualisés en EUR, du même mois N années plus tôt jusqu'au dernier cours."""
    eur = lambda m: px[m] / fx[m] if m in px and m in fx else None
    v1, res = eur(latest_month), {}
    # point de départ : fin du mois de décembre précédent la fenêtre, ou même mois N ans avant
    for h in HORIZONS:
        start = back(latest_month, h)
        v0 = eur(start)
        res[h] = cagr(v0, v1, h) if v0 and v1 else None
    return res

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", help="dossier de CSV (SPY.csv, URTH.csv, EURUSD.csv)")
    ap.add_argument("--btc-eur", type=float, help="dernier cours BTC en euros (sinon via l'API)")
    ap.add_argument("--out", default="data.json")
    a = ap.parse_args()
    key = os.environ.get("ALPHAVANTAGE_API_KEY")
    if not a.offline and not key:
        sys.exit("Définis ALPHAVANTAGE_API_KEY ou utilise --offline")

    fx, fx_last = series(load("EURUSD", a.offline, key, {"function": "FX_MONTHLY", "from_symbol": "EUR", "to_symbol": "USD"}), "close")
    fx.update({k: v for k, v in FX_ANCHORS.items() if k not in fx})
    latest = fx_last[:7]

    assets = {}
    for k, c in MARKET.items():
        px, last = series(load(c["symbol"], a.offline, key, {"function": "TIME_SERIES_MONTHLY_ADJUSTED", "symbol": c["symbol"]}), "adjusted close")
        r = market_returns(px, fx, last[:7])
        as_of = {h: last for h in HORIZONS}
        for h, fb in c.get("fallback", {}).items():
            if r.get(h) is None:
                r[h], as_of[h] = fb["value"], fb["as_of"]
        assets[k] = {"name": c["name"], "r": r, "as_of": as_of, "source": f"{c['proxy']}, Alpha Vantage, converti en euros"}

    # Bitcoin
    if a.btc_eur:
        btc_eur, btc_date = a.btc_eur, fx_last
    else:
        t, btc_date = series(load("BTC", a.offline, key, {"function": "DIGITAL_CURRENCY_MONTHLY", "symbol": "BTC", "market": "EUR"}), "close")
        btc_eur = t[btc_date[:7]]
    y_now = int(btc_date[:4])
    btc = {}
    for h in HORIZONS:
        y0 = y_now - h
        if y0 in BTC_USD_YEAR_END and f"{y0}-12" in fx:
            v0 = BTC_USD_YEAR_END[y0] / fx[f"{y0}-12"]
            btc[h] = cagr(v0, btc_eur, h)
        else:
            btc[h] = None
    assets["btc"] = {"name": "Crypto (Bitcoin)", "r": btc, "as_of": {h: btc_date for h in HORIZONS},
                     "source": "clôtures de fin d'année en dollars, dernier cours en euros (Alpha Vantage)"}

    # Livret A : moyenne des N dernières années, année en cours incluse
    yl = max(LIVRET_A)
    assets["la"] = {"name": "Livret A",
                    "r": {h: round(sum(LIVRET_A[y] for y in range(yl - h + 1, yl + 1)) / h, 2) for h in HORIZONS},
                    "as_of": {h: f"{yl}" for h in HORIZONS}, "source": "taux moyens annuels"}

    assets["bund"] = {"name": BONDS["name"], "r": BONDS["r"], "as_of": {h: BONDS["as_of"] for h in HORIZONS}, "source": BONDS["source"]}

    data = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "latest_market_date": fx_last, "assets": assets}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for k, v in assets.items():
        print(f"{v['name']:<24}", {h: v['r'][h] for h in HORIZONS})

if __name__ == "__main__":
    main()
