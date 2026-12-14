"""Extrait les données commerciales depuis Odoo via JSON-RPC,
exporte un jeu de données nettoyé et génère le tableau de bord des ventes.
Identifiants lus dans les variables d'environnement (jamais dans le code)."""
import csv
import json
import logging
import os
import sys
import urllib.request
from collections import defaultdict

URL = os.environ.get("ODOO_URL", "http://localhost:8069")
DB = os.environ.get("ODOO_DB")
LOGIN = os.environ.get("ODOO_LOGIN")
PASSWORD = os.environ.get("ODOO_PASSWORD")

os.makedirs("output", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler("output/export_dashboard.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger("dashboard")


def rpc(service, method, *args):
    payload = {
        "jsonrpc": "2.0",
        "method": "call",
        "id": 1,
        "params": {"service": service, "method": method, "args": list(args)}
    }
    req = urllib.request.Request(
        f"{URL}/jsonrpc",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if "error" in res:
        raise RuntimeError(res["error"]["data"]["message"])
    return res["result"]


def main():
    if not (DB and LOGIN and PASSWORD):
        sys.exit("Variables ODOO_DB, ODOO_LOGIN et ODOO_PASSWORD requises.")

    try:
        uid = rpc("common", "login", DB, LOGIN, PASSWORD)
    except Exception as e:
        log.error("ERREUR_API connexion impossible : %s", e)
        sys.exit(1)

    if not uid:
        log.error("Authentification refusée.")
        sys.exit(1)

    def call(model, method, *a, **kw):
        return rpc("object", "execute_kw", DB, uid, PASSWORD, model, method, list(a), kw)

    # 1. Extraction des commandes/devis (filtrés sur nos références D01..D20 ou tous)
    orders = call(
        "sale.order", "search_read",
        [["client_order_ref", "!=", False]],
        fields=["id", "name", "client_order_ref", "partner_id", "date_order", "state", "amount_untaxed", "amount_total"]
    )
    if not orders:
        log.warning("Aucune commande avec client_order_ref trouvée.")
        sys.exit(0)

    order_map = {o["id"]: o for o in orders}
    order_ids = list(order_map.keys())

    # 2. Extraction des lignes commerciales associées
    lines = call(
        "sale.order.line", "search_read",
        [["order_id", "in", order_ids]],
        fields=["id", "order_id", "product_id", "product_uom_qty", "price_unit", "price_subtotal"]
    )

    # 3. Nettoyage et structuration des données
    rows_clean = []
    for line in lines:
        oid = line["order_id"][0]
        order = order_map[oid]
        ref_devis = order["client_order_ref"]
        odoo_name = order["name"]
        client = order["partner_id"][1] if order["partner_id"] else "Inconnu"
        date_str = (order["date_order"] or "")[:10]
        periode = date_str[:7]  # YYYY-MM
        etat_odoo = order["state"]
        etat_metier = "confirme" if etat_odoo in ("sale", "done") else "brouillon"
        produit = line["product_id"][1] if line["product_id"] else "Inconnu"
        # Nettoyage éventuel du code produit entre crochets [CODE] Nom
        if "] " in produit:
            produit = produit.split("] ", 1)[1]
        qte = float(line["product_uom_qty"])
        pu = float(line["price_unit"])
        montant_ht = float(line["price_subtotal"])

        rows_clean.append({
            "ref_devis": ref_devis,
            "numero_odoo": odoo_name,
            "client": client,
            "date_devis": date_str,
            "periode": periode,
            "etat": etat_metier,
            "produit": produit,
            "quantite": qte,
            "prix_unitaire": pu,
            "montant_ht": montant_ht
        })

    rows_clean.sort(key=lambda r: (r["ref_devis"], r["produit"]))

    # Export CSV nettoyé
    csv_path = "output/ventes_nettoyees.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows_clean[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows_clean)
    log.info("Jeu de données nettoyé exporté : %s (%d lignes)", csv_path, len(rows_clean))

    # 4. Calcul des indicateurs (Volumes, Montants, Top Clients, Top Produits, Périodes/États)
    nb_devis = len(order_map)
    nb_lignes = len(rows_clean)
    ca_total_ht = sum(r["montant_ht"] for r in rows_clean)

    par_etat = defaultdict(lambda: {"devis": set(), "lignes": 0, "montant": 0.0})
    par_periode = defaultdict(lambda: {"devis": set(), "lignes": 0, "montant": 0.0})
    par_client = defaultdict(lambda: {"devis": set(), "qte": 0.0, "montant": 0.0})
    par_produit = defaultdict(lambda: {"lignes": 0, "qte": 0.0, "montant": 0.0})

    for r in rows_clean:
        par_etat[r["etat"]]["devis"].add(r["ref_devis"])
        par_etat[r["etat"]]["lignes"] += 1
        par_etat[r["etat"]]["montant"] += r["montant_ht"]

        par_periode[r["periode"]]["devis"].add(r["ref_devis"])
        par_periode[r["periode"]]["lignes"] += 1
        par_periode[r["periode"]]["montant"] += r["montant_ht"]

        par_client[r["client"]]["devis"].add(r["ref_devis"])
        par_client[r["client"]]["qte"] += r["quantite"]
        par_client[r["client"]]["montant"] += r["montant_ht"]

        par_produit[r["produit"]]["lignes"] += 1
        par_produit[r["produit"]]["qte"] += r["quantite"]
        par_produit[r["produit"]]["montant"] += r["montant_ht"]

    top_clients = sorted(par_client.items(), key=lambda x: x[1]["montant"], reverse=True)
    top_produits = sorted(par_produit.items(), key=lambda x: x[1]["montant"], reverse=True)

    # Affichage console et contrôle des agrégats
    print("\n=== TABLEAU DE BORD DES VENTES ODOO ===")
    print(f"Volume global : {nb_devis} devis | {nb_lignes} lignes | CA Total HT : {ca_total_ht:,.2f}")
    print("\n--- Répartition par État ---")
    for etat, d in sorted(par_etat.items()):
        print(f"  {etat:<12} : {len(d['devis'])} devis | {d['lignes']} lignes | {d['montant']:,.2f} HT")
    print("\n--- Répartition par Période ---")
    for per, d in sorted(par_periode.items()):
        print(f"  {per:<12} : {len(d['devis'])} devis | {d['lignes']} lignes | {d['montant']:,.2f} HT")
    print("\n--- Classement Clients (CA HT) ---")
    for idx, (cli, d) in enumerate(top_clients, 1):
        print(f"  {idx}. {cli:<18} : {len(d['devis'])} devis | {int(d['qte'])} unités | {d['montant']:,.2f} HT")
    print("\n--- Classement Produits (CA HT) ---")
    for idx, (prod, d) in enumerate(top_produits, 1):
        print(f"  {idx}. {prod:<20} : {d['lignes']} lignes | {int(d['qte'])} unités | {d['montant']:,.2f} HT")

    # 5. Génération du fichier Excel (avec openpyxl si disponible)
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.chart import BarChart, Reference

        wb = openpyxl.Workbook()
        ws_dash = wb.active
        ws_dash.title = "Tableau_de_Bord"

        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
        title_font = Font(bold=True, size=14, color="1F4E78")

        ws_dash["A1"] = "TABLEAU DE BORD DES VENTES ODOO (SUJET 12)"
        ws_dash["A1"].font = title_font

        # KPI globaux
        ws_dash["A3"] = "Indicateur"
        ws_dash["B3"] = "Valeur"
        for cell in (ws_dash["A3"], ws_dash["B3"]):
            cell.font = header_font
            cell.fill = header_fill

        kpis = [
            ("Nombre total de devis", nb_devis),
            ("Nombre de lignes commerciales", nb_lignes),
            ("Chiffre d'affaires Total HT", ca_total_ht),
            ("CA Confirmé HT", par_etat["confirme"]["montant"]),
            ("CA Brouillon HT", par_etat["brouillon"]["montant"]),
        ]
        for i, (k, v) in enumerate(kpis, start=4):
            ws_dash[f"A{i}"] = k
            ws_dash[f"B{i}"] = v

        # Tableau Top Clients
        ws_dash["A10"] = "Client"
        ws_dash["B10"] = "Nb Devis"
        ws_dash["C10"] = "Quantité"
        ws_dash["D10"] = "Montant HT"
        for col in ("A10", "B10", "C10", "D10"):
            ws_dash[col].font = header_font
            ws_dash[col].fill = header_fill

        for idx, (cli, d) in enumerate(top_clients, start=11):
            ws_dash[f"A{idx}"] = cli
            ws_dash[f"B{idx}"] = len(d["devis"])
            ws_dash[f"C{idx}"] = d["qte"]
            ws_dash[f"D{idx}"] = d["montant"]

        # Tableau Top Produits
        start_prod = 11 + len(top_clients) + 2
        ws_dash[f"A{start_prod}"] = "Produit"
        ws_dash[f"B{start_prod}"] = "Nb Lignes"
        ws_dash[f"C{start_prod}"] = "Quantité"
        ws_dash[f"D{start_prod}"] = "Montant HT"
        for col in ("A", "B", "C", "D"):
            ws_dash[f"{col}{start_prod}"].font = header_font
            ws_dash[f"{col}{start_prod}"].fill = header_fill

        for idx, (prod, d) in enumerate(top_produits, start=start_prod + 1):
            ws_dash[f"A{idx}"] = prod
            ws_dash[f"B{idx}"] = d["lignes"]
            ws_dash[f"C{idx}"] = d["qte"]
            ws_dash[f"D{idx}"] = d["montant"]

        # Graphique Top Clients
        chart1 = BarChart()
        chart1.title = "Chiffre d'Affaires HT par Client"
        chart1.y_axis.title = "Montant HT"
        data1 = Reference(ws_dash, min_col=4, min_row=10, max_row=10 + len(top_clients))
        cats1 = Reference(ws_dash, min_col=1, min_row=11, max_row=10 + len(top_clients))
        chart1.add_data(data1, titles_from_data=True)
        chart1.set_categories(cats1)
        ws_dash.add_chart(chart1, "F3")

        # Onglet Données Nettoyées
        ws_data = wb.create_sheet(title="Donnees_Nettoyees")
        headers = list(rows_clean[0].keys())
        ws_data.append(headers)
        for cell in ws_data[1]:
            cell.font = header_font
            cell.fill = header_fill
        for r in rows_clean:
            ws_data.append([r[h] for h in headers])

        xlsx_path = "output/tableau_de_bord_ventes.xlsx"
        wb.save(xlsx_path)
        log.info("Tableau de bord Excel généré : %s", xlsx_path)
    except ImportError:
        log.warning("Module openpyxl non installé : installez-le avec 'pip3 install openpyxl' pour générer le .xlsx.")


if __name__ == "__main__":
    main()