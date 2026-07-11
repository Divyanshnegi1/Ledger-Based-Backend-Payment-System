# Backend Ledger

A Node.js/Express backend for a double-entry ledger and payment system, with JWT-based authentication, account management, and idempotent, transactional money transfers backed by MongoDB.

---

## Features

- **Authentication** — Register/login/logout with JWT stored in HTTP-only cookies. Logout blacklists the token (auto-expires from the blacklist after 3 days via a MongoDB TTL index) so it can't be reused before its natural expiry.
- **Accounts** — Each user can create one or more accounts. Balance is never stored directly — it's derived on demand from the ledger (see below).
- **Double-entry ledger** — Every transaction creates two immutable ledger entries: a `DEBIT` on the sender's account and a `CREDIT` on the receiver's account. Ledger entries can never be updated or deleted (enforced at the schema level), which keeps the transaction history tamper-proof and auditable.
- **Idempotent transactions** — Each transaction requires a client-generated `idempotencyKey`. If the same key is sent again (e.g. due to a client retry or network failure), the API returns the existing transaction instead of processing it twice.
- **Atomicity** — Transaction creation and both ledger entries are wrapped in a MongoDB session/transaction, so a transfer either fully succeeds or fully rolls back — there's no way to end up with a debit and no matching credit.
- **System user transfers** — A special `systemUser` flag supports seeding initial funds into user accounts via a separate, restricted route.
- **Email notifications** — Registration and transaction confirmations are sent via Nodemailer (Gmail OAuth2).

---

## Tech Stack

Node.js, Express, MongoDB (Mongoose), JWT, bcrypt, Nodemailer

---

## Project Structure

```
src/
├── config/
│   └── db.js                  # MongoDB connection
├── controllers/
│   ├── auth.controller.js     # register, login, logout
│   ├── account.controller.js  # create account, list accounts, get balance
│   └── transaction.controller.js  # create transfer, seed initial funds
├── middleware/
│   └── auth.middleware.js     # JWT verification + system-user check
├── models/
│   ├── user.model.js
│   ├── account.model.js       # includes getBalance() aggregation
│   ├── transaction.model.js
│   ├── ledger.model.js        # immutable debit/credit entries
│   └── blackList.model.js     # blacklisted tokens (TTL indexed)
├── routes/
│   ├── auth.routes.js
│   ├── account.routes.js
│   └── transaction.routes.js
├── services/
│   └── email.service.js
└── app.js
server.js
```

---

## API Endpoints

### Auth
| Method | Route | Description |
|--------|-------|-------------|
| POST | `/api/auth/register` | Register a new user |
| POST | `/api/auth/login` | Log in and receive a JWT (set as cookie) |
| POST | `/api/auth/logout` | Blacklist the current token |

### Accounts *(protected)*
| Method | Route | Description |
|--------|-------|-------------|
| POST | `/api/accounts/` | Create a new account for the logged-in user |
| GET | `/api/accounts/` | List all accounts for the logged-in user |
| GET | `/api/accounts/balance/:accountId` | Get an account's current balance |

### Transactions *(protected)*
| Method | Route | Description |
|--------|-------|-------------|
| POST | `/api/transactions/` | Transfer funds between two accounts |
| POST | `/api/transactions/system/initial-funds` | Seed funds from the system account *(system-user only)* |

---

## How Balance Works

Account balances are **not stored as a field** — they're computed from the ledger every time they're requested:

```
balance = SUM(CREDIT entries) - SUM(DEBIT entries)
```

This avoids balance drift between a stored number and the actual transaction history — the ledger is always the single source of truth.

---

## Setup

1. Clone the repo and install dependencies:
   ```bash
   npm install
   ```
2. Create a `.env` file in the root with:
   ```
   MONGO_URI=your_mongodb_connection_string
   JWT_SECRET=your_jwt_secret
   EMAIL_USER=your_gmail_address
   CLIENT_ID=your_oauth_client_id
   CLIENT_SECRET=your_oauth_client_secret
   REFRESH_TOKEN=your_oauth_refresh_token
   ```
3. Run in dev mode:
   ```bash
   npm run dev
   ```
   Server starts on `http://localhost:3000`.

---

## Notes

- `ledger` entries are immutable by design — any attempt to update or delete one throws an error at the schema level.
- The `systemUser` flag on the user model is `immutable` and hidden by default (`select: false`) to prevent privilege escalation via normal update routes.
