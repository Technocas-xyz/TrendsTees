# TrendsTees - Deploy on an Ubuntu VPS

## Before you start
- Ubuntu 22.04 or 24.04 VPS (2 GB RAM or more), with SSH access.
- A domain (e.g. `shop.example.com`) whose DNS **A record** points to the server IP.
  Without a domain you can test on the IP, but logins need https on the live site.

## Install (first time)
```bash
ssh root@YOUR_SERVER_IP
curl -fsSL https://raw.githubusercontent.com/Technocas-xyz/TrendsTees/main/deploy/install.sh -o install.sh
sudo bash install.sh
```
It asks for: domain, repo/branch, first Super Admin email + password, and an email for SSL.
Then it installs everything, creates the database **automatically**, builds the site and starts it.

Open `https://YOUR_DOMAIN` (store) and `https://YOUR_DOMAIN/admin-login` (admin).

## Update (after pushing new code to `main`)
```bash
sudo bash /opt/trendstees/deploy/install.sh
```
New database changes in `backend/db/migrations/` run by themselves.

## How the database setup works
`backend/db_setup.py` runs every time the API starts (and once during install):
1. creates the database if it does not exist
2. runs new files from `backend/db/migrations/` (tables, rules, indexes)
3. runs new files from `backend/db/seeds/` (products, variants, discounts, interests, countries)
4. creates the first Super Admin from `ADMIN_EMAIL` / `ADMIN_PASSWORD` if there is no admin
Applied files are remembered in the `schema_migrations` table, so nothing runs twice.

**Adding a database change later:** create the next numbered file, e.g.
`backend/db/migrations/0005_add_wishlist_notes.sql`. Never edit a file that already ran.

## Useful commands
| What | Command |
|---|---|
| API logs | `sudo journalctl -u trendstees-api -f` |
| Website logs | `sudo journalctl -u trendstees-web -f` |
| Restart | `sudo systemctl restart trendstees-api trendstees-web` |
| Run DB setup by hand | `cd /opt/trendstees/backend && sudo -u trendstees venv/bin/python db_setup.py` |
| Database backup | `sudo -u postgres pg_dump trendstees_db > backup_$(date +%F).sql` |

## Before launch (checklist)
Do these on the live server, in this order, and tick them off:

1. **Remove the TeePublic demo designs** (copyrighted, testing only):
   - in `backend/.env` set `SEED_DEMO_DESIGNS=false`
   - `sudo -u postgres psql trendstees_db -f /opt/trendstees/backend/db/remove_teepublic_demo.sql`
   - `sudo rm -rf /opt/trendstees/backend/media/designs/teepublic`
   - remove the testing password (basic auth) from Nginx if you added one
2. **Disable test / demo accounts** in Admin > Users & Roles (e.g. `admin-demo@trendstees.example`) and
   delete test orders, reviews and customers made while testing.
3. **Real designs imported** (Admin > Designs > Bulk import, transparent PNGs) and some set as Editor's Picks.
4. **Banners**: no copyrighted characters (check the Anime banner).
5. **Payments**: in `backend/.env` set `PAYMENT_MODE=stripe`, the LIVE `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`
   (webhook URL: `https://DOMAIN/api/payments/stripe/webhook`). Place one real order with a real card and refund it.
6. **Emails**: fill `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` and send yourself a test order.
7. **Tax**: decide `TAX_MODE` / `TAX_RATES_JSON` (or keep `none`).
8. **Domain + SSL**: the site opens on `https://DOMAIN` and `COOKIE_SECURE=true` in `backend/.env`.
9. **Admin > Settings**: free-shipping amount, shipping prices/days, support email, social links.
10. **Legal pages** (Privacy, Terms, Cookies, Returns, DMCA) read and approved by the business owner.
11. **Google**: add the site in Google Search Console and submit `https://DOMAIN/sitemap.xml`.
12. **Backups**: daily database backup (`pg_dump`, see Useful commands) copied off the server.

After every `.env` change: `sudo systemctl restart trendstees-api`.

## Google Analytics / Meta Pixel (optional)
They load only after a visitor clicks **Accept** in the cookie banner. To turn them on:
```
echo "NEXT_PUBLIC_GA_ID=G-XXXXXXXXXX" | sudo tee /etc/trendstees/frontend.env
echo "NEXT_PUBLIC_META_PIXEL_ID=1234567890" | sudo tee -a /etc/trendstees/frontend.env
sudo bash /opt/trendstees/deploy/install.sh   # rebuilds the website with them
```
After launch, add the site in Google Search Console and submit `https://DOMAIN/sitemap.xml`.

## Never on the live site
- TeePublic demo designs (`SEED_DEMO_DESIGNS=true`) - copyrighted, testing server only.
- Committing `backend/.env` or `backend/media/`.

Location data: dr5hn/countries-states-cities-database (ODbL).
