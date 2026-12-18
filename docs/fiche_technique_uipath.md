Fiche Technique — Implémentation UiPath & API Odoo (Sujet 12)
1. Paramètres généraux & Sécurité
Endpoint unique : POST http://localhost:8069/jsonrpc (lu depuis Config.xlsx, clé Odoo_URL)
Header obligatoire : Content-Type: application/json
Gestion des secrets : Aucun identifiant en clair dans les fichiers .xaml. Utiliser l'activité Get Credential pointant vers l'entrée Odoo_Sujet12_Creds du Gestionnaire d'identifiants Windows (Username = login Odoo, Password = SecureString).
Anti-doublon : Stocker systématiquement la référence du CSV (D01..D20) dans le champ Odoo client_order_ref sur le modèle sale.order.
2. Activités UiPath requises par workflow
Workflow	Activités clés à utiliser	Rôle
Main.xaml	Read Range (Config.xlsx), Get Credential, Try/Catch, Invoke Workflow File, Log Message	Orchestration globale et gestion centralisée des erreurs
01_Auth_Odoo.xaml	Assign, HTTP Request, Deserialize JSON, If (uid > 0), Throw	Authentification et récupération de l'entier uid
02_Import_Devis.xaml	Read CSV (devis.csv), For Each Row, If, HTTP Request, Deserialize JSON, Write CSV	Validation métier, contrôle de doublon, création des devis et lignes
03_Export_Dashboard.xaml	HTTP Request, Deserialize JSON, Build Data Table, Add Data Row, Write Range	Extraction des ventes nettoyées et mise à jour du fichier Excel de tableau de bord
3. Corps JSON-RPC exacts (format brut)
Astuce UiPath (VB.NET) : Dans le champ Body de l'activité HTTP Request, encadrez le JSON entre guillemets et doublez chaque guillemet interne ("").

A. Authentification (common → login)
JSON

Tree

Code

{

Copy path
jsonrpc
:
"2.0"

Copy path
method
:
"call"

Copy path
id
:
1

Copy path

params
:
{

Copy path
service
:
"common"

Copy path
method
:
"login"

Copy path

args
:
[

Copy path
0
:
"NOM_BASE"

Copy path
1
:
"LOGIN_ODOO"

Copy path
2
:
"MOT_DE_PASSE"

Copy path
Résultat attendu : {"jsonrpc": "2.0", "id": 1, "result": 2} (extraire jObj("result").ToObject(Of Integer)). Si False ou 0, lever une exception.
B. Contrôle de doublon sur un devis (sale.order → search)
JSON
{
  "jsonrpc": "2.0",
  "method": "call",
  "id": 2,
  "params": {
    "service": "object",
    "method": "execute_kw",
    "args": [
      "NOM_BASE", UID, "MOT_DE_PASSE",
      "sale.order", "search",
      [[["client_order_ref", "=", "D01"]]],
      {"limit": 1}
    ]
  }
}
Logique : Si jObj("result").Count > 0, le devis existe déjà → journaliser DOUBLON et ignorer la création.
C. Recherche Client (res.partner) & Produit (product.product)
Même structure que ci-dessus en remplaçant le modèle et le champ de recherche :
Client : "res.partner", "search", [[["name", "=", "Atlas Retail"]]], {"limit": 1}
Produit : "product.product", "search", [[["name", "=", "Ordinateur portable"]]], {"limit": 1}
Logique : Si result est vide ([]), journaliser REF_INTROUVABLE et rejeter la ligne.
D. Création d'un devis avec ses lignes (sale.order → create)
JSON
{
  "jsonrpc": "2.0",
  "method": "call",
  "id": 3,
  "params": {
    "service": "object",
    "method": "execute_kw",
    "args": [
      "NOM_BASE", UID, "MOT_DE_PASSE",
      "sale.order", "create",
      [{
        "partner_id": 7,
        "client_order_ref": "D01",
        "date_order": "2026-10-05 00:00:00",
        "order_line": [
          [0, 0, {"product_id": 12, "product_uom_qty": 10, "price_unit": 800}],
          [0, 0, {"product_id": 13, "product_uom_qty": 10, "price_unit": 150}]
        ]
      }]
    ]
  }
}
Si etat = "confirme" : enchaîner deux appels execute_kw sur sale.order avec l'oid retourné :
method: "action_confirm", args: [[OID]]
method: "write", args: [[OID], {"date_order": "2026-10-05 00:00:00"}] (pour préserver la date d'origine du devis).
E. Extraction des données pour le tableau de bord (search_read)
Commandes : "sale.order", "search_read", [[["client_order_ref", "!=", false]]], {"fields": ["id", "name", "client_order_ref", "partner_id", "date_order", "state", "amount_untaxed", "amount_total"]}
Lignes : "sale.order.line", "search_read", [[["order_id", "in", [LISTE_IDS]]]], {"fields": ["id", "order_id", "product_id", "product_uom_qty", "price_unit", "price_subtotal"]}
4. Règles de contrôle et chiffres de référence (pour validation)
6 scénarios obligatoires à tester :
input/devis.csv (1er passage) → 20 CREE (14 confirmés, 6 brouillons)
input/devis.csv (2e passage) → 20 DOUBLON
input/anomalies.csv → A01 (CHAMP_MANQUANT), A02 & A05 (VALEUR_INVALIDE), A03 & A04 (REF_INTROUVABLE), D01 (DOUBLON)
URL ou mot de passe erroné → ERREUR_API capturée dans Try/Catch et tracée dans le log
Agrégats attendus après extraction :
Total HT : 36 410,00 (33 070,00 confirmés / 3 340,00 brouillons)
Périodes : 2026-10 = 20 705,00 | 2026-11 = 15 705,00
Top Clients : Atlas Retail (16 025), Maroc Tech (7 060), Atlantic Bureau (5 325), Nord Logistique (4 100), Sahara Foods (3 900)
Top Produits : Ordinateur portable (25 600), Ecran 24 pouces (5 850), Imprimante (2 400), Clavier (1 300), Souris (1 260)