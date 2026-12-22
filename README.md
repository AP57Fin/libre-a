# Libre à

Site statique : index.html lit data.json.
data.json est recalculé chaque nuit (lundi-vendredi) par .github/workflows/update-data.yml,
qui lance pipeline/update_data.py avec le secret ALPHAVANTAGE_API_KEY.

À mettre à jour à la main : taux du Livret A (février et août), obligations d'État, points de départ du Bitcoin.
