"""Email: one send_email() helper and the simple HTML templates.

SMTP settings come from .env (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, MAIL_FROM, MAIL_FROM_NAME).
If SMTP_HOST is empty nothing is sent: the email is printed and saved in email_log with status 'logged'.
Every email is saved in email_log (status sent / failed / logged).
"""
import os
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

import psycopg

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587") or 587)
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
MAIL_FROM = os.getenv("MAIL_FROM", "").strip() or SMTP_USER or "no-reply@localhost"
MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "PrintSteez").strip()
SITE_URL = (os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",")[0]).strip().rstrip("/")

# main.py sets this to its get_connection()
get_connection = None


def send_email(to, subject, template, html):
    """Sends (or logs) one email. Never raises: a mail problem must not break an order."""
    status, error = "logged", None
    if not SMTP_HOST:
        print("EMAIL (no SMTP_HOST, not sent) to=%s subject=%s template=%s" % (to, subject, template))
    else:
        try:
            msg = EmailMessage()
            msg["From"] = formataddr((MAIL_FROM_NAME, MAIL_FROM))
            msg["To"] = to
            msg["Subject"] = subject
            msg.set_content("Please view this email in an HTML-capable mail app.")
            msg.add_alternative(html, subtype="html")
            if SMTP_PORT == 465:
                server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20)
            else:
                server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20)
                server.starttls()
            with server:
                if SMTP_USER:
                    server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(msg)
            status = "sent"
        except Exception as e:  # any SMTP / network problem
            status, error = "failed", str(e)[:500]
            print("EMAIL FAILED:", repr(e))
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO email_log (to_email, subject, template, status, error, body_html) VALUES (%s, %s, %s, %s, %s, %s)",
                (to, subject[:250], template, status, error, html),
            )
    except psycopg.Error as e:
        print("EMAIL LOG ERROR:", repr(e))
    return status


# ---------------------------------------------------------------- templates
PURPLE, ORANGE = "#6937ed", "#F97316"


def money(v):
    return "$" + format(float(v), ",.2f")


def layout(title, body):
    return (
        '<div style="background:#f5f3ff;padding:24px 0;font-family:Arial,Helvetica,sans-serif;color:#1f2937">'
        '<table role="presentation" width="100%" style="max-width:600px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden">'
        '<tr><td style="background:' + PURPLE + ';padding:18px 28px;font-size:24px;font-weight:700;color:#fff">'
        'Print<span style="color:' + ORANGE + '">Steez</span></td></tr>'
        '<tr><td style="padding:28px"><h1 style="margin:0 0 16px;font-size:22px;color:' + PURPLE + '">' + escape(title) + "</h1>"
        + body + "</td></tr>"
        '<tr><td style="background:#faf5ff;padding:18px 28px;font-size:12px;color:#6b7280">'
        "PrintSteez: original graphic tees, designed in-house.<br>"
        'Questions? <a style="color:' + PURPLE + '" href="' + SITE_URL + '/contact">Contact us</a></td></tr>'
        "</table></div>"
    )


def button(url, text):
    return ('<p style="margin:22px 0"><a href="' + escape(url, quote=True) + '" style="background:' + ORANGE
            + ';color:#fff;padding:12px 22px;border-radius:8px;text-decoration:none;font-weight:700;display:inline-block">'
            + escape(text) + "</a></p>")


def track_url(code, email):
    from urllib.parse import quote_plus
    return SITE_URL + "/track-order?code=" + quote_plus(code) + "&email=" + quote_plus(email)


def order_confirmation(order, items, address):
    rows = "".join(
        '<tr><td style="padding:6px 0">%s<br><small style="color:#6b7280">%s Qty %d</small></td>'
        '<td align="right">%s</td></tr>'
        % (escape(i["title"]), escape(" / ".join(x for x in (i["color_name"], i["size_code"]) if x)) + " &middot; " if (i["color_name"] or i["size_code"]) else "", i["quantity"], money(i["line_total"]))
        for i in items
    )
    totals = [("Subtotal", money(order["item_subtotal"]))]
    if float(order["discount_total"]) > 0:
        totals.append(("Discount", "-" + money(order["discount_total"])))
    totals.append(("Shipping", "FREE" if float(order["shipping_total"]) == 0 else money(order["shipping_total"])))
    totals.append(("Tax", money(order["tax_total"])))
    totals_html = "".join('<tr><td style="padding:3px 0">%s</td><td align="right">%s</td></tr>' % t for t in totals)
    addr = ""
    if address:
        addr = "<p><b>Shipping to</b><br>%s<br>%s%s, %s %s</p>" % (
            escape(address["recipient_name"]), escape(address["line_1"]) + "<br>",
            escape(address["city"]), escape(address["state_region"]), escape(address["postal_code"]))
    body = (
        "<p>Thanks for your order! We will start printing it right away.</p>"
        '<p style="font-size:16px"><b>Order ' + escape(order["order_public_code"]) + "</b></p>"
        '<table role="presentation" width="100%" style="border-top:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb">' + rows + "</table>"
        '<table role="presentation" width="100%" style="margin-top:8px">' + totals_html
        + '<tr><td style="padding-top:6px"><b>Total</b></td><td align="right" style="padding-top:6px"><b>'
        + money(order["order_total"]) + "</b></td></tr></table>" + addr
        + button(track_url(order["order_public_code"], order["contact_email"]), "Track your order")
    )
    return "Your PrintSteez order " + order["order_public_code"], layout("Order confirmed", body)


def order_shipped(code, email, carrier, tracking_number, tracking_link):
    link = ('<p>Tracking number: <a href="' + escape(tracking_link, quote=True) + '">' + escape(tracking_number) + "</a></p>"
            if tracking_link else "<p>Tracking number: <b>" + escape(tracking_number) + "</b></p>")
    body = ("<p>Good news: your order <b>" + escape(code) + "</b> is on its way.</p><p>Carrier: <b>" + escape(carrier) + "</b></p>"
            + link + button(tracking_link or track_url(code, email), "Track your package"))
    return "Your order " + code + " has shipped", layout("Your order has shipped", body)


def order_delivered(code, email, items):
    links = "".join(
        '<li style="margin:6px 0">%s &mdash; <a style="color:%s" href="%s">Write a review</a></li>'
        % (escape(i["title"]), PURPLE, escape(SITE_URL + "/designs/" + i["public_design_code"] + "#write-review", quote=True))
        for i in items if i.get("public_design_code")
    )
    body = ("<p>Your order <b>" + escape(code) + "</b> has been delivered. We hope you love it!</p>"
            + ("<p>How did we do? A short review helps other shoppers:</p><ul>" + links + "</ul>" if links else "")
            + button(track_url(code, email), "View your order"))
    return "Your order " + code + " was delivered", layout("Delivered!", body)


def welcome(name):
    body = ("<p>Hi " + escape(name) + ",</p><p>Welcome to PrintSteez. Your account is ready: save designs, "
            "track orders and check out faster.</p>" + button(SITE_URL + "/designs", "Browse designs"))
    return "Welcome to PrintSteez", layout("Welcome!", body)


def password_reset(name, link):
    body = ("<p>Hi " + escape(name) + ",</p><p>We got a request to reset your password. This link works for one hour "
            "and can be used once.</p>" + button(link, "Choose a new password")
            + "<p style=\"color:#6b7280\">If you did not ask for this, you can ignore this email.</p>")
    return "Reset your PrintSteez password", layout("Reset your password", body)


def contact_autoreply(name):
    body = ("<p>Hi " + escape(name) + ",</p><p>Thanks for writing to us. We got your message and usually reply "
            "within 1&ndash;2 business days.</p>")
    return "We got your message", layout("Thanks for contacting us", body)


def return_decision(code, approved, note):
    if approved:
        text = ("<p>Your return request for order <b>%s</b> was <b>approved</b>. We will send you the next steps "
                "and your refund will follow.</p>" % escape(code))
    else:
        text = "<p>We could not approve the return request for order <b>%s</b>.</p>" % escape(code)
    if note:
        text += "<p><b>Note from our team:</b><br>" + escape(note) + "</p>"
    return "Your return request for order " + code, layout("Return request " + ("approved" if approved else "update"), text)
