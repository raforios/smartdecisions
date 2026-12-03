# 🧾 Billing-Service 💊

The **billing** service of BearSoft (SmartBilling). It records what a shop buys and sells, and keeps the shelf up to date with every movement. Pharmacies are the first vertical; it is sold alone or with SmartDecisions.

-----

## 🎯 Main Purpose

The **Billing-Service** is a shop's counter system. Its key features:

  * **Catalogue and Batches:** Every product is sold by batch; cost, price and expiry belong to the batch, and the catalogue shows the price of the batch that sells next. The product keeps the distributor's or supplier's `suggested_price`, apart from what each batch charges.
  * **FEFO Sales:** First expiring, first out; a batch with no date sells last. A line can span two batches and each charges its own price: the line keeps which units came from which batch.
  * **Voiding:** A voided note returns its units exactly to the batches they came from, with their cost and expiry.
  * **Purchases:** Supplier delivery notes, which create or top up batches.
  * **Till:** One till per user and day; no sale without today's open till; its expected cash comes from its sales, collections, cash expenses, cash supplier payments and cash refunds; on closing it stores the expected, the counted and the difference. No till opens while a payment voucher due today or earlier is `DUE`; closing the last open till puts the `EXTERNAL` ones not paid back to `DUE`.
  * **Dashboard:** Sold, cost, margin, average ticket, capital on the shelf, batches about to expire and expired, products below minimum and best sellers by amount.
  * **No Overselling:** The stock decrement is one conditioned UPDATE per batch on what is left in it, inside the operation's transaction; if two tills sell the last unit, one gets `INSUFFICIENT_STOCK` before printing.

-----

## 🛠️ Technologies

  * **Language:** Python 3.14 🐍
  * **Web Framework:** FastAPI ✨
  * **ASGI Server:** Uvicorn 🚀
  * **Database:** PostgreSQL (shared RDS instance, own database and user; SQLAlchemy). One transaction per request (`GET_DB_TRANSACTION`); messages to SmartDecisions leave only after the commit.
  * **SIAT:** SOAP client with the WSDLs read from `wsdl/`
  * **Data Validation:** Pydantic V2
  * **Cloud Platform:** AWS Lambda (`Mangum`) behind `api.bearsoft.com.bo`

-----

## 🚀 API Endpoints

The API **endpoints**, grouped by feature. All of them require `Authorization: Bearer <jwt>` unless stated otherwise.

### Dashboard and Settings

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/v1/billing/dashboard` | The counter **dashboard**. |
| `GET` | `/v1/billing/shop` | The **shop**: its own data and parameters, with the next numbers. |
| `PUT` | `/v1/billing/shop` | Creates the shop the first time (with its head office, point of sale 0 and invoicing off) or changes it. |
| `GET` | `/v1/billing/shop/invoicing` | How the shop **invoices**: whether it may, modality, NIT, business name, buyer required, ticket. |
| `PUT` | `/v1/billing/shop/invoicing` | Changes how the shop invoices. |
| `GET` | `/v1/billing/branches` | The shop's **branches** with their points of sale. |
| `POST` | `/v1/billing/branches` | Adds a branch (with its point of sale 0). |
| `PATCH` | `/v1/billing/branches/{branch_id}` | Changes a branch; its SIN number stays. |
| `POST` | `/v1/billing/branches/{branch_id}/points-of-sale` | Adds a **point of sale** to a branch. |
| `PATCH` | `/v1/billing/points-of-sale/{point_id}` | Puts a point of sale in or out of use. |
| `GET` | `/v1/billing/supplier-types` | The shop's **supplier types** (laboratory, drugstore, distributor…). |
| `POST` | `/v1/billing/supplier-types` | Adds a supplier type; `is_manufacturer` marks the ones that make products. |
| `PATCH` | `/v1/billing/supplier-types/{supplier_type_id}` | Changes a supplier type. |
| `GET` | `/v1/billing/suppliers` | The shop's **suppliers**: one table for laboratories and the ones it buys from. |
| `POST` | `/v1/billing/suppliers` | Adds a supplier (type, NIT, contact, credit days). |
| `PATCH` | `/v1/billing/suppliers/{supplier_id}` | Changes a supplier. |
| `GET` | `/v1/billing/categories` | The catalogue's **categories**. |
| `POST` | `/v1/billing/categories` | Adds a category. |
| `PATCH` | `/v1/billing/categories/{category_id}` | Renames a category. |
| `GET` | `/v1/billing/products/{sku}/suppliers` | Who offers a product. |
| `POST` | `/v1/billing/products/{sku}/suppliers` | Records that a supplier offers a product, with its code for it. |
| `POST` | `/v1/billing/inventory/adjustments` | Adjusts stock in a branch: the **initial inventory** (`INITIAL_LOAD`, each line creates a lot), a count, damage, expiry. |
| `POST` | `/v1/billing/inventory/transfers` | Sends units of lots from one branch to another, out and in at once. |
| `GET` | `/v1/billing/inventory/movements` | The **stock card** (kárdex): every movement, by product, branch and days. |

### Products and Batches

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/v1/billing/products` | The **catalogue** with availability. |
| `POST` | `/v1/billing/products` | Registers a **product** (SKU). |
| `GET` | `/v1/billing/products/{sku}` | One **product**. |
| `PATCH` | `/v1/billing/products/{sku}` | Edits a **product**. |
| `GET` | `/v1/billing/products/{sku}/lots` | A product's **batches**, in selling order. |
| `PATCH` | `/v1/billing/products/{sku}/lots/{lot_id}` | Re-prices a **batch**. |

### Purchases

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/billing/purchases` | Records a supplier **delivery note**. Against an order it is paid as the order planned: on the spot its voucher is paid (in cash, out of the receiver's open till) with the supplier's invoice or receipt; on credit its vouchers come into force when the order closes. Without an order it brings its own plan. |
| `GET` | `/v1/billing/purchases` | The **delivery notes** of a period. |
| `GET` | `/v1/billing/purchases/{purchase_id}` | One **delivery note**. |
| `GET` | `/v1/billing/purchase-orders` | The shop's **purchase orders**, by status. |
| `GET` | `/v1/billing/purchase-orders/{order_id}` | One **purchase order**, each line with what it received, and its vouchers. |
| `POST` | `/v1/billing/purchase-orders` | A **purchase order** by hand, as a draft, with any product of the catalogue. |
| `PUT` | `/v1/billing/purchase-orders/{order_id}` | Adjusts a **draft**: supplier, lines, delivery date and payment plan (on the spot or instalments on credit). |
| `POST` | `/v1/billing/purchase-orders/{order_id}/confirm` | Confirms a **draft** with its supplier, delivery date and a plan that holds. |
| `POST` | `/v1/billing/purchase-orders/{order_id}/cancel` | Cancels an **order** and what it had planned; not one on credit with goods received. |
| `GET` | `/v1/billing/payables` | The **accounts payable**; by supplier, what is owed to it (managers). |
| `GET` | `/v1/billing/payables/due` | The **payment vouchers** due today or earlier and not paid, and whether they keep the tills from opening. |
| `GET` | `/v1/billing/payables/{payable_id}` | One **account payable**, with its vouchers (managers). |
| `POST` | `/v1/billing/payables/{payable_id}/vouchers/{number}/take-out` | Takes a `DUE` **voucher** out of `DUE` for the day (`EXTERNAL`), so the tills open (managers). |
| `POST` | `/v1/billing/payables/{payable_id}/vouchers/{number}/pay` | Pays a **voucher** whole from the caller's open till and closes it with the supplier's invoice or receipt. |

### Sales

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/billing/sales` | Sells over the **counter**. |
| `GET` | `/v1/billing/sales` | The **sale notes** of a period. |
| `GET` | `/v1/billing/sales/{sale_id}` | One **sale note**, as it prints. |
| `GET` | `/v1/billing/sales/{sale_id}/qr` | The invoice's **QR** as inline SVG (drawn with `segno` from the stored `qr_url`); `SALE_NOT_INVOICED` for an internal note. |
| `POST` | `/v1/billing/sales/{sale_id}/cancel` | Voids a **note** and returns its units to their batches; an invoice is cancelled at the SIN first, with `reason_code`. |

### Returns (`/v1/billing/sales/{sale_id}/returns`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/v1/billing/sales/{sale_id}/returns` | Takes back all or part of an accepted **invoice** with a **Nota de Crédito-Débito**. |
| `POST` | `/v1/billing/sales/{sale_id}/exchange` | **Exchanges** a sale for what the buyer leaves with, worth the same or more. For the same amount the sale and its invoice stay and only stock moves; for more, its invoice is cancelled at the SIN (`reason_code`) and the new sale is issued with its own, paid with what the first paid plus the difference (managers). |
| `GET` | `/v1/billing/sales/{sale_id}/returns` | The **notes** of a sale. |
| `GET` | `/v1/billing/sales/{sale_id}/returns/{credit_note_id}/qr` | The note's **QR** as inline SVG. |
| `POST` | `/v1/billing/sales/{sale_id}/returns/{credit_note_id}/cancel` | Cancels a **note** at the SIN, with `reason_code`, and undoes its return. |

### Reversals (`/v1/billing/sales/{sale_id}/...revert-cancellation`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/v1/billing/sales/{sale_id}/revert-cancellation` | Makes a **cancelled invoice** valid again, once. |
| `POST` | `/v1/billing/sales/{sale_id}/returns/{credit_note_id}/revert-cancellation` | Makes a **cancelled note** valid again, once. |

### Till (`/v1/billing/cash`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/billing/cash/sessions` | Opens the caller's **till**. |
| `GET` | `/v1/billing/cash/sessions/current` | The caller's open **till**. |
| `GET` | `/v1/billing/cash/sessions` | The shop's **tills**. |
| `GET` | `/v1/billing/cash/sessions/{session_id}` | One **till** and its count. |
| `POST` | `/v1/billing/cash/sessions/{session_id}/close` | Closes a **till** against the cash counted. |
| `GET` | `/v1/billing/expense-categories` | The shop's **categories of spending**. |
| `POST` | `/v1/billing/expense-categories` | Adds a **category**, saying whether its expenses require the invoice (managers). |
| `PUT` | `/v1/billing/expense-categories/{category_id}` | Renames a **category** or switches it off (managers). |
| `POST` | `/v1/billing/expenses` | Records an **expense** with its voucher; in cash, out of the caller's open till. Its type asks for the invoice number, or else a receipt number or a written reason. |
| `GET` | `/v1/billing/expenses` | The shop's **expenses** (managers). |
| `GET` | `/v1/billing/expenses/{expense_id}` | One **expense** (managers). |
| `POST` | `/v1/billing/expenses/{expense_id}/cancel` | Cancels an **expense**: its payer or a manager; in cash, while its till is open. |
| `GET` | `/v1/billing/cash/alerts` | The **tills** to close now. |

### Customers (`/v1/billing/customers`)

| Method | Route | Description |
|---|---|---|
| `GET` | `/v1/billing/customers` | Every **customer** the shop invoiced. |
| `GET` | `/v1/billing/customers/{document}` | One **customer** by NIT or CI; the counter fills a known buyer with it. |
| `PATCH` | `/v1/billing/customers/{document}` | Corrects a **customer**'s name, document type or e-mail (managers). |

### SIAT (`/v1/billing/siat`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/v1/billing/siat/codes` | The **CUIS** and **CUFD** in force for the shop's branch and point of sale; asks the SIN only for the ones missing or expired. |
| `POST` | `/v1/billing/siat/catalogs/sync` | Brings the 17 **SIN catalogues** and stores them (managers). |
| `GET` | `/v1/billing/siat/catalogs/{catalog}` | One stored **catalogue** (`LEGENDS`, `PAYMENT_METHODS`, `UNITS_OF_MEASURE`...). |
| `GET` | `/v1/billing/siat/contingency` | Whether the shop's point of sale is **issuing offline**, since when and how many invoices wait. |
| `POST` | `/v1/billing/siat/contingency` | Enters **contingency** by hand with one of the events 1 to 4 (managers). |
| `POST` | `/v1/billing/siat/contingency/recover` | Tries to **leave contingency** now: event, packages and validation (managers). |

### Health

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Service home page. |
| `GET` | `/v1/billing/health` | Service health and configuration check. |
| `GET` | `/v1/billing/health/tables` | State of the service's PostgreSQL tables. |

-----

## 🗄️ Stored Data

Every table is partitioned by **owner** (the shop, taken from the token); the owner is part of every key.

| Table | Partition key | Sort key |
|---|---|---|
| `billing_products` | `owner` | `sku` |
| `billing_lots` | `owner` | `lot_key` = `sku#lot_id` |
| `billing_sales` | `owner` | `sale_id` (starts with the timestamp) |
| `billing_purchases` | `owner` | `purchase_id` |
| `billing_cash_sessions` | `owner` | `session_id` (starts with the opening time) |
| `billing_customers` | `owner` | `document` |
| `billing_settings` | `owner` | `setting_key` |
| `billing_parameters` | `code` | — |

**A till:** `user_email`, `status` (`OPEN`, `CLOSED`), `business_day`, `opened_at`, `opening_cash` and, on closing, `closed_at`, `closed_by`, `counted_cash`, `expected_cash`, `difference`, `note`. **An expense** (`billing_expenses`), what the shop pays to keep running: its voucher (`series`, `number`), a category of the shop, `payment_method` (never `CREDIT`), `amount`, `expense_date`, the till it left when in cash, the supplier's receipt, `status` (`ACTIVE`, `CANCELLED`) and who paid or cancelled it and when. A cash refund is not an expense: it counts against its till while its credit note stands. **An account payable** (`billing_payables`) hangs from its purchase order or, without one, from its delivery; its **payment vouchers** (`billing_payable_installments`) are `SCHEDULED` until the goods arrive, `DUE` once in force, `EXTERNAL` when a manager takes them out of `DUE` for the day, `PAID` with the payment method, the till, the supplier's document and who paid, or `CANCELLED` with their order. Payment methods: `CASH` (SIN 1), `BANK_TRANSFER` (bank to bank, SIN 7), `MOBILE_WALLET` (an app to the shop's account or back, SIN 32), `DEBIT_CARD` and `CREDIT_CARD` (both SIN 2). Till rules: one test per rule in `tests/test_billing_cash.py`.

**SIAT codes and catalogues** live in `billing_settings`: `siat#codes#<branch>#<point_of_sale>` (CUIS, CUFD, control code, validity) and `siat#catalog#<catalogue>` (rows with `code`, `description`, `activity_code`).

**Invoicing a sale.** With `invoicing_enabled` on in the settings, `POST /v1/billing/sales` turns every sale into an invoice sent with `recepcionFactura`. Before any stock moves it requires the buyer's document and document type, the shop's `municipality`, the three SIN codes on every product and a legend of the product's activity in the synced `LEGENDS`. Then it draws the stock down, takes the invoice number (`counter#invoice#<branch>#<point_of_sale>`), builds the CUF with the day's control code and the XML, and sends it. If the SIN refuses it or cannot be reached, the units go back and the sale is not issued. The accepted invoice is stored on the sale as `invoice` (`number`, `cuf`, `cufd`, `issued_at`, `legend`, `address`, `branch`, `point_of_sale`, `state`, `reception_code`, `siat_state`, `qr_url`, `cancellation_reason`); `qr_url` points at `SIAT_QR_URL`. Off, the sale is an internal note as before.

**Customers.** Every accepted invoice remembers its buyer in `billing_customers` with one conditional update: a new document is created, a known one only gets the fields it had empty (`if_not_exists`), so an invoice never undoes a correction made with `PATCH`. The buyer carries an optional `email`, where the invoice will be sent.

**Contingency.** An invoice that cannot reach the SIN (no answer or a timeout) is issued **offline** instead: emission type 2 in the CUF, the offline legend on the ticket, `codigoExcepcion` 1 for a NIT, and the point of sale enters contingency (`siat#contingency#<branch>#<point_of_sale>` in `billing_settings`) with the CUFD in force; the next sales go offline without trying the SIN. With the CUFD due and the SIN away, the last CUFD serves up to 72 hours. Every sale keeps its invoice XML in `invoice_xml`. The EventBridge rule `billing-siat-contingency` (`ci/api/create_schedules.sh`, every 5 minutes, `{"task": "siat_contingency"}`) checks each contingency once `BILLING_OFFLINE_RETRY_MINUTES` passed: when the SIN answers it asks for a new CUFD, registers the significant event, cancels any cut online sending the SIN did register, sends the offline invoices in packages of up to 500 (a TAR of the XMLs, GZIPped) and validates them; a package still pending (901) is kept as `siat#package#<reception_code>` and asked about on the next run. Invoices end `ACCEPTED`, or `OBSERVED` with the SIN's messages when the package comes back 904.

**Combined payments.** A sale may send `payments` (up to three `{method, amount}`, each method once, adding up to the total) instead of a single `payment_method`; the note keeps both, `payment_method` being the part that paid the most. The invoice's `codigoMetodoPago` is the SIN's entry for that combination, found by its parts' names in the synced PAYMENT_METHODS catalogue (`services/billing_payments.py`); a combination the SIN does not have is refused before stock moves. A card number travels when any part is a card. Tills and reports count each part in its own method.

**Invoice mail.** When the buyer gave an `email`, the invoice is mailed right after the sale (online or offline) through Amazon SES from `MAIL_SENDER` (`.env`, with `MAIL_REGION`): the PDF (`services/billing_invoice_pdf.py`, fpdf2, the till's 80 mm roll with the QR) and the XML the SIN received. A failed send never undoes the sale; `invoice.emailed_at` stays empty and `POST /sales/{id}/invoice/mail` sends it again (`BUYER_WITHOUT_EMAIL`, `MAIL_NOT_SENT`). Cancelling an invoice mails the buyer its number, CUF and the reason as the SIN's CANCELLATION_REASONS names it. Every word of the PDF and the mail is a `BILLING_PDF_*` / `BILLING_MAIL_*` parameter of `billing_parameters` (`docs/parametros.md`). Bounces and complaints rely on SES's account-level suppression list. The Lambda role may send only from that address (`BillingSesSendInvoices`).

**Manual contingency invoices (CAFC).** For events 5–7 (software or hardware failure, power cut) the shop issues paper invoices printed under a CAFC. `POST /v1/billing/siat/cafc` registers a CAFC with its range; `POST /siat/manual-contingencies` opens one (CAFC, event, start, end) and keeps the CUFD in force at its start, read from the CUFD history (`billing_siat_codes.codes_at`, `BILLING_CUFD_HISTORY_DAYS`); `POST /siat/manual-contingencies/{id}/invoices` transcribes a paper invoice as a sale with the paper's number, moment, prices and CAFC — it takes stock and no till; `POST /siat/manual-contingencies/{id}/send` gets a new CUFD, registers the event with the old CUFD and sends the packages with the CAFC (`services/billing_manual.py`). The automatic contingency never takes a transcribed invoice. Managers only. Error codes in `schemas/billing_manual.py` (`ManualError`).

**Cancellation deadline.** An invoice can be cancelled until the 9th of the month after its issue; later, `CANCELLATION_DEADLINE_PASSED` and the SIN is not asked.

**Returns (Nota de Crédito-Débito).** `POST /v1/billing/sales/{sale_id}/returns` with `{"lines": [{"sku", "quantity"}]}` takes back what the buyer returns of an accepted invoice (`services/billing_returns.py`). Before the SIN is asked it refuses a return when the shop takes none (`returns_enabled`), past the hours the shop chose after the sale (`return_window_hours`, one of `BILLING_RETURN_WINDOW_HOURS`), a sale with a part on credit, a cancelled sale, an internal note, an invoice not accepted, more than 18 months after the invoice, a SKU not sold or more units than are left to return, and a till of the caller without the cash. Then it takes the note number (`counter#credit_note#<branch>#<point_of_sale>`), builds the CUF (invoice type 3, sector document 24) and the XML against `docs/siat/notaComputarizadaCreditoDebito.xsd` (original details with `codigoDetalleTransaccion` 1, returned ones with 2) and sends it with `recepcionDocumentoAjuste`, online only. Accepted, the units go back to the batches they left (last taken first), the money goes back by each means in proportion to what it paid, and the cash part leaves the caller's till as a `REFUND`. The note is stored inside its sale (`credit_notes`, with its XML), mailed with its PDF (`services/billing_credit_note_pdf.py`, the SIN's graphic format) when the buyer gave an email, and counted by the dashboard, which reads each sale net of its returns. Cancelling it (`anulacionDocumentoAjuste`, until the ninth of the next month, while the refund's till is open) takes the units again and voids the refund. Error codes in `schemas/billing_returns.py` (`ReturnError`).

**Reverting a cancellation.** The SIN lets a cancelled invoice or note become valid again once, until the ninth of the month after its issue, and a reverted document can never be cancelled again (`services/billing_reversals.py`, `reversionAnulacionFactura` and `reversionAnulacionDocumentoAjuste`). Before the SIN is asked it refuses a document not cancelled, reverted already, past the deadline, an invoice cancelled only here (one the SIN had observed), or a till already closed (the sale's, or the refund's). A sale takes its units off the shelf again before the SIN is asked and gets them back if it refuses; accepted, it is issued again and counts in its till. A note must still fit what the sale sold next to the returns in force and its till must hold the cash; accepted, its units come back to the shelf and its refund leaves the till as a new `REFUND`. The buyer with an email is told. A sale with returns in force is not cancelled (`SALE_HAS_RETURNS`): its notes are cancelled first. Error codes in `schemas/billing_reversals.py` (`ReversalError`).

**Cancelling an invoice.** `POST /v1/billing/sales/{sale_id}/cancel` takes an optional body `{"reason_code": <CANCELLATION_REASONS code>}`. An invoiced note requires it and is cancelled with `anulacionFactura` first, with the codes in force; if the SIN refuses, the note stays issued and nothing moves. An internal note needs no body.

**Exchanges.** `POST /v1/billing/sales/{sale_id}/exchange` (`services/billing_exchanges.py`) with the shop's `exchanges_enabled` on and within its `return_window_hours`, never on a sale with a part on credit. The sale's units go back to their batches, what the buyer leaves with is priced, and less than the sale was worth is refused (`EXCHANGE_FOR_LESS`) before the SIN is asked. For the same amount the sale keeps its number, invoice and payments: its lines become what the buyer leaves with, whose units leave the shelf, and nothing goes to the SIN, the till or SmartDecisions' sales (only the stock is shared). For more, its invoice, if any, is cancelled at the SIN and a new sale is issued, paid with every means of the first plus the difference, at once (`payment_method`, never `CREDIT`). The new sale carries `replaces_sale_id` and the old one `replaced_by_sale_id`. A till counts the replaced sale where its money came in, on its day, and the new sale only for the difference, apart as the surplus of a modified sale (`modified_sales`), so a closed till keeps what it counted. An internal note (no invoice) may be replaced by less: the partial return of a note, with `returns_enabled` on; the difference goes back by the means it was paid with, the cash out of the caller's till, which must hold it. The full return of a note is its cancellation. Error codes in `schemas/billing_exchanges.py` (`ExchangeError`).

**Sending to SmartDecisions.** With `send_to_smartdecisions` on in the settings (off by default), every sale issued or transcribed is posted to `POST /v1/commercial/sales/live` (one line per product, the cards as `CARD`) and every product created or edited to `POST /v1/commercial/products` (the laboratory as `manufacturer`, the unit as its catalogue code), with the caller's `Authorization` header. The request is not sent over HTTP (a Lambda freezes once it answers): it is queued in the FIFO queue `commercial-live-requests.fifo` (`COMMERCIAL_LIVE_QUEUE_URL`), grouped by shop, which COMMERCIAL drains in order. Queuing never holds the sale back; a failure is logged. A cancellation, a return, a cancelled credit note and either reversion go the same way to `POST /v1/commercial/reversals`, built from the sale as stored: the cancellation (reversal id = the note's number, with the SIN's reason) or the return (`NC-<number>`), whether it still stands, and the sale's lines as they now stand, so SmartDecisions counts net sales. With the same switch, every sale, cancellation, return, cancelled credit note, reversion and purchase sends its month to FINANCE (`POST /v1/finance/loads`, monthly rows, queue `finance-live-requests.fifo`, `FINANCE_LIVE_QUEUE_URL`): every account of the bridge rebuilt from what BILLING stored —sales with and without invoice, products and services, returns, purchases with and without invoice, opening and closing inventory— for that month and each one after it. The accounts are business values (`BILLING_FINANCE_*` in `billing_parameters`); the closing inventory is rebuilt backwards from today's lots. Every movement of the shelf (`services/billing_movements.py`) also sends today's shelf —units, average cost and the price of the batch that leaves first, per product— to `POST /v1/commercial/stock/live`, and every purchase its lines to `POST /v1/commercial/purchases/live`, so SmartDecisions' Inventory and Purchases read the real stock. A product's `category` travels to the product master, its laboratory as the `manufacturer` (neither the brand nor the supplier); an edit also goes as a correction (`PATCH /v1/commercial/products/{sku}`), since SmartBilling is where the shop's products are kept. The shelf carries each product's cost also without the VAT of invoiced purchases (`unit_cost_net`), valued as FINANCE values it. Units are a closed catalogue (`ProductUnit`: `UNIT`, `PACK`, `BOX`, `DOZEN`, `KILOGRAM`, `GRAM`, `LITER`, `MILLILITER`, `METER`, `SERVICE`), the same as COMMERCIAL's.

Error codes: `SIAT_REFUSED`, `BUYER_WITHOUT_EMAIL`, `MAIL_NOT_SENT`, `SIAT_ISSUER_INCOMPLETE`, `CATALOG_NOT_SYNCED`, `LEGEND_NOT_FOUND`, `CANCELLATION_REASON_REQUIRED`, `CANCELLATION_DEADLINE_PASSED`, `PAYMENTS_DO_NOT_ADD_UP`, `PAYMENT_REPEATED`, `PAYMENT_COMBINATION_UNKNOWN`, `SALE_NOT_INVOICED`, `CUSTOMER_NOT_FOUND`, `INVOICE_NOT_YET_AT_SIN`, `BUYER_DOCUMENT_NOT_NUMERIC`, `PRODUCT_NOT_HOMOLOGATED`, `BUYER_REQUIRED`, `INSUFFICIENT_STOCK`, `PRODUCT_NOT_FOUND`, `DUPLICATE_LINE`, `DISCOUNTS_DISABLED`, `SALE_ALREADY_CANCELLED`, `SETTINGS_NOT_FOUND`, among others.

-----

## ⚙️ Business Values

The service's business values live in the `billing_parameters` table (one item per code),
not in `.env`. They are read by `load_parameters`, from the SERVICE PARAMETERS
block at the end of `core/utils.py`, once per container; a value changed in
the table is picked up by the containers that start afterwards. If one is
missing, the service does not start. What each shop sets (for example the till-closing alert time) lives in `billing_settings`. Definition: the `billing` rows of
`docs/parametros.md`. Seed:

```shell
python -m tools.seeds.seed_service_parameters billing --yes
```

-----

## 🗂️ Service Structure

```txt
billing/
├── controllers/
│   ├── __init__.py
│   ├── billing.py
│   ├── billing_cash.py
│   ├── billing_customers.py
│   ├── billing_manual.py
│   ├── billing_returns.py
│   ├── billing_reversals.py
│   └── billing_siat.py
├── models/
│   ├── __init__.py
│   └── billing.py
├── routes/
│   ├── __init__.py
│   ├── billing.py
│   ├── billing_cash.py
│   ├── billing_customers.py
│   ├── billing_manual.py
│   ├── billing_returns.py
│   ├── billing_reversals.py
│   └── billing_siat.py
├── schemas/
│   ├── __init__.py
│   ├── billing.py
│   ├── billing_cash.py
│   ├── billing_customers.py
│   ├── billing_manual.py
│   ├── billing_returns.py
│   ├── billing_reversals.py
│   ├── billing_siat.py
│   └── health.py
├── services/
│   ├── __init__.py
│   ├── api_exceptions.py
│   ├── billing.py
│   ├── billing_cash.py
│   ├── billing_contingency.py
│   ├── billing_credit_note_pdf.py
│   ├── billing_credit_note_xml.py
│   ├── billing_customers.py
│   ├── billing_invoice_pdf.py
│   ├── billing_invoice_xml.py
│   ├── billing_invoicing.py
│   ├── billing_mail.py
│   ├── billing_manual.py
│   ├── billing_payments.py
│   ├── billing_purchases.py
│   ├── billing_reports.py
│   ├── billing_returns.py
│   ├── billing_reversals.py
│   ├── billing_sales.py
│   ├── billing_sale_checks.py
│   ├── billing_siat.py
│   ├── billing_siat_client.py
│   ├── billing_siat_codes.py
│   ├── billing_siat_packages.py
│   ├── billing_stock.py
│   ├── crud.py
│   ├── db_connection.py
│   ├── environment.py
│   ├── exceptions.py
│   ├── logger_config.py
│   ├── security.py
│   └── utils.py
├── wsdl/
│   ├── <service>.wsdl          # codigos, facturacion, sincronizacion, operaciones, ajuste, compras
│   ├── <service>_types.wsdl    # the half each one imports, kept on disk
│   └── LEEME.md
├── tests/
├── .dockerignore
├── .env
├── .gitignore
├── deploy.config
├── main.py
├── README.md
└── requirements.txt
```

-----

## 📀 Local Setup

To run the service locally:

1.  **Install the dependencies:**

```shell
pip install -r requirements.txt
```

2.  **Configure the environment:** Create the `.env` file with `HOST`, `PORT`, `APP_ENV`, `SECRET_KEY`, `ALGORITHM`, `TARGET_TIMEZONE`, `API_URL`, the database connection (`DB_*`) and the SIAT connection (`SIAT_*`). The tables are created by SQLAlchemy from the models (`models/`) when the service starts; the business values are seeded with `models/billing_parameters.sql`.

3.  **Start the API server:**

```shell
python main.py
```

4.  **Run the tests:**

```shell
python -m pytest -q
pylint --fail-under=10.0 .
```

The full check, from the repository root: `python tools/verification/verify_service.py services/billing`.

-----

## 👤 Created By

**Rafael Ríos Bascón**
[raforios@gmail.com](mailto:raforios@gmail.com)
