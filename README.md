# Odoo sales dashboard: UiPath robot + Odoo JSON-RPC

> **Status: in progress.** Final project of the RPA & ERP module (Big Data Analytics, EIDIA – UEMF, 2026/2027), done in pairs. The Odoo stack, test data and the Python versions of the robot's logic are here; the UiPath Studio project (XAML), the Excel dashboard and the report are being built.

## The brief

Pull commercial data out of an Odoo ERP with a UiPath robot, export a clean dataset and build a sales dashboard (volumes, amounts, top clients and products), with documented filters and data limits.

Rules set by the brief:

- UiPath Studio against a local Odoo instance; at least one Excel input file.
- Every read and write goes through Odoo's **JSON-RPC API** with authentication, never through SQL.
- Errors are handled and every run writes a results file and a log.
- No credentials in the code or the deliverables.

## How it works

```
input/devis.csv ──► robot (UiPath, mirrored in odoo/import_devis.py) ──► Odoo sale.order / sale.order.line
                         │                                                    │
                         └── output/import.log + per-quote status             ▼
                                                    odoo/export_dashboard.py ──► clean dataset + Excel dashboard
```

| Step | File | What it does |
|---|---|---|
| Stack | `odoo/docker-compose.yaml` | Odoo 18 + PostgreSQL 17 in Docker |
| Seed | `odoo/seed_odoo.py` | Creates the 5 test clients and 5 products through the API |
| Import | `odoo/import_devis.py` | Validates each quote, then creates and confirms it in Odoo (`sale.order`, `res.partner`, `product.product`) |
| Extract | `odoo/export_dashboard.py` | Reads quotes and order lines back, cleans them and builds the dashboard tables |

**Test data:** 20 quotes and 30 order lines over 5 clients, 5 products, two months and two states (draft / confirmed), plus `input/anomalies.csv` with one row per failure case.

**Checks** (each rejected quote gets a status and a reason in the log):

| Case | Status |
|---|---|
| Missing field | `CHAMP_MANQUANT` |
| Bad date, unknown state, non-numeric or negative quantity/price | `VALEUR_INVALIDE` |
| Client or product not found in Odoo | `REF_INTROUVABLE` |
| Quote already imported (second run) | `DOUBLON` |
| API down or unexpected response | `ERREUR_API` |

## Run it

```bash
cp .env.example .env            # set DB_PASSWORD
cd odoo && docker compose up -d # Odoo on http://localhost:8069
export ODOO_DB=... ODOO_LOGIN=... ODOO_PASSWORD=...
python3 odoo/seed_odoo.py
python3 odoo/import_devis.py input/devis.csv
python3 odoo/export_dashboard.py
```

## To do

- [ ] UiPath Studio project (HTTP Request, Deserialize JSON, For Each Row, Try/Catch) replacing the Python mock-up
- [ ] Excel dashboard: volumes, amounts, top clients and products
- [ ] Expected vs observed results for every test case
- [ ] Report and slides
