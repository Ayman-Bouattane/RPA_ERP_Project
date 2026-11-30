"""Importe un CSV de devis dans Odoo via JSON-RPC (maquette de la logique du robot).
Contrôles : champ manquant, valeur invalide, client/produit introuvable, doublon.
Identifiants lus dans les variables d'environnement (jamais dans le code)."""
import csv
import json
import logging
import os
import sys
import urllib.request
from collections import Counter, OrderedDict
from datetime import datetime

URL = os.environ.get("ODOO_URL", "http://localhost:8069")
DB = os.environ.get("ODOO_DB")
LOGIN = os.environ.get("ODOO_LOGIN")
PASSWORD = os.environ.get("ODOO_PASSWORD")
COLONNES = ["ref_devis", "client", "date_devis", "etat",
            "produit", "quantite", "prix_unitaire"]
UID = None

os.makedirs("output", exist_ok=True)
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler("output/import.log", encoding="utf-8"),
              logging.StreamHandler()])
log = logging.getLogger("import")


def rpc(service, method, *args):
    payload = {"jsonrpc": "2.0", "method": "call", "id": 1,
               "params": {"service": service, "method": method,
                          "args": list(args)}}
    req = urllib.request.Request(
        f"{URL}/jsonrpc", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if "error" in res:
        raise RuntimeError(res["error"]["data"]["message"])
    return res["result"]


def call(model, method, *a, **kw):
    return rpc("object", "execute_kw", DB, UID, PASSWORD,
               model, method, list(a), kw)


def valider(l):
    """Retourne (statut, motif) si la ligne est invalide, sinon None."""
    for c in COLONNES:
        if not (l.get(c) or "").strip():
            return "CHAMP_MANQUANT", f"{c} vide"
    try:
        datetime.strptime(l["date_devis"].strip(), "%Y-%m-%d")
    except ValueError:
        return "VALEUR_INVALIDE", "date_devis invalide"
    if l["etat"].strip() not in ("confirme", "brouillon"):
        return "VALEUR_INVALIDE", f"etat inconnu : {l['etat']}"
    try:
        q, p = float(l["quantite"]), float(l["prix_unitaire"])
    except ValueError:
        return "VALEUR_INVALIDE", "quantite ou prix non numerique"
    if q <= 0 or p < 0:
        return "VALEUR_INVALIDE", "quantite <= 0 ou prix < 0"
    return None


def traiter(ref, lignes):
    for l in lignes:
        err = valider(l)
        if err:
            return err[0], err[1], ""
    if call("sale.order", "search", [["client_order_ref", "=", ref]], limit=1):
        return "DOUBLON", "client_order_ref deja present", ""
    t = lignes[0]
    client = t["client"].strip()
    partner = call("res.partner", "search", [["name", "=", client]], limit=1)
    if not partner:
        return "REF_INTROUVABLE", f"client : {client}", ""
    order_lines = []
    for l in lignes:
        nom = l["produit"].strip()
        prod = call("product.product", "search", [["name", "=", nom]], limit=1)
        if not prod:
            return "REF_INTROUVABLE", f"produit : {nom}", ""
        order_lines.append([0, 0, {"product_id": prod[0],
                                   "product_uom_qty": float(l["quantite"]),
                                   "price_unit": float(l["prix_unitaire"])}])
    date = t["date_devis"].strip() + " 00:00:00"
    oid = call("sale.order", "create", {
        "partner_id": partner[0], "client_order_ref": ref,
        "date_order": date, "order_line": order_lines})
    if t["etat"].strip() == "confirme":
        call("sale.order", "action_confirm", [oid])
        call("sale.order", "write", [oid], {"date_order": date})
    return "CREE", t["etat"].strip(), oid


def main():
    global UID
    if len(sys.argv) != 2:
        sys.exit("Usage : python3 odoo/import_devis.py input/devis.csv")
    if not (DB and LOGIN and PASSWORD):
        sys.exit("Variables ODOO_DB, ODOO_LOGIN et ODOO_PASSWORD requises.")
    chemin = sys.argv[1]
    try:
        UID = rpc("common", "login", DB, LOGIN, PASSWORD)
    except Exception as e:
        log.error("ERREUR_API connexion impossible : %s", e)
        sys.exit(1)
    if not UID:
        log.error("Authentification refusee")
        sys.exit(1)

    devis = OrderedDict()
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter=";"):
            devis.setdefault((row.get("ref_devis") or "").strip(),
                             []).append(row)
    log.info("Fichier %s : %d devis, %d lignes", chemin, len(devis),
             sum(len(v) for v in devis.values()))

    resultats = []
    for ref, lignes in devis.items():
        try:
            statut, motif, oid = traiter(ref, lignes)
        except Exception as e:
            statut, motif, oid = "ERREUR_API", str(e), ""
        niveau = logging.INFO if statut == "CREE" else logging.WARNING
        log.log(niveau, "%s | %s | %s | id=%s", ref or "(sans ref)",
                statut, motif, oid)
        resultats.append([ref, statut, motif, oid, len(lignes)])

    sortie = f"output/resultat_{os.path.splitext(os.path.basename(chemin))[0]}.csv"
    with open(sortie, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["ref_devis", "statut", "motif", "odoo_id", "nb_lignes"])
        w.writerows(resultats)
    log.info("Bilan : %s", dict(Counter(r[1] for r in resultats)))
    log.info("Resultats ecrits dans %s", sortie)


if __name__ == "__main__":
    main()