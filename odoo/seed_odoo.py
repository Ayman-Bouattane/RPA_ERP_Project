"""Crée les 5 clients et 5 produits du jeu d'essai via l'API JSON-RPC d'Odoo.
Idempotent : un enregistrement déjà présent n'est pas recréé.
Identifiants lus dans les variables d'environnement (jamais dans le code)."""
import json
import os
import sys
import urllib.request

URL = os.environ.get("ODOO_URL", "http://localhost:8069")
DB = os.environ.get("ODOO_DB")
LOGIN = os.environ.get("ODOO_LOGIN")
PASSWORD = os.environ.get("ODOO_PASSWORD")

CLIENTS = ["Atlas Retail", "Maroc Tech", "Sahara Foods",
           "Nord Logistique", "Atlantic Bureau"]
PRODUITS = {"Ordinateur portable": 800, "Ecran 24 pouces": 150,
            "Imprimante": 120, "Clavier": 25, "Souris": 15}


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


def main():
    if not (DB and LOGIN and PASSWORD):
        sys.exit("Variables ODOO_DB, ODOO_LOGIN et ODOO_PASSWORD requises.")
    try:
        uid = rpc("common", "login", DB, LOGIN, PASSWORD)
    except Exception as e:
        sys.exit(f"Connexion impossible : {e}")
    if not uid:
        sys.exit("Authentification refusée (base, login ou mot de passe).")

    def call(model, method, *a, **kw):
        return rpc("object", "execute_kw", DB, uid, PASSWORD,
                   model, method, list(a), kw)

    def ensure(model, name, vals):
        ids = call(model, "search", [["name", "=", name]], limit=1)
        if ids:
            print(f"  = existe déjà : {name} (id {ids[0]})")
            return ids[0]
        new_id = call(model, "create", vals)
        print(f"  + créé        : {name} (id {new_id})")
        return new_id

    print("Clients :")
    for nom in CLIENTS:
        ensure("res.partner", nom,
               {"name": nom, "company_type": "company", "customer_rank": 1})

    print("Produits :")
    for nom, prix in PRODUITS.items():
        ensure("product.product", nom, {"name": nom, "list_price": prix})

    print("Terminé.")


if __name__ == "__main__":
    main()