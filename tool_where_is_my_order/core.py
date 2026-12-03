# core.py: data and logic for the Where Is My Order tool (no web code here).
import csv, os, re
from collections import Counter
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ORDERS_CSV = os.path.join(HERE, "data", "orders.csv")
TICKETS_CSV = os.path.join(HERE, "data", "tickets.csv")

DELAY_DAYS = 7
IN_TRANSIT = ("shipped", "out_for_delivery")


def load_orders():
    return list(csv.DictReader(open(ORDERS_CSV, encoding="utf-8")))


def load_tickets():
    return list(csv.DictReader(open(TICKETS_CSV, encoding="utf-8")))


def newest_first(rows):
    return sorted(rows, key=lambda r: r["created_at"], reverse=True)


# ------------------------------------------------------------------- 3. flags
def is_delayed(order, now=None):
    """Shipped more than 7 days ago and still not delivered.
    orders.csv has no ship date, so the order date (created_at) is used."""
    now = now or datetime.now()
    age = (now - datetime.fromisoformat(order["created_at"])).days
    return order["status"] in IN_TRANSIT and age > DELAY_DAYS


def delayed_orders(orders, now=None):
    return newest_first([o for o in orders if is_delayed(o, now)])


def open_tickets(tickets):
    return [t for t in tickets if t["status"] == "open"]


def multi_ticket_customers(tickets):
    """Phone -> number of open tickets, for customers with more than 1."""
    counts = Counter(t["customer_phone"] for t in open_tickets(tickets))
    return {phone: n for phone, n in counts.items() if n > 1}


# ------------------------------------------------------------------ 1. search
def normalise_phone(text):
    """'+91 98765 00011', '098765-00011' -> '9876500011'."""
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def search(query, orders):
    """Look up by phone number, order ID or AWB.
    Returns (matched_by, phone, that customer's orders newest first)."""
    q = query.strip()
    if not q:
        return None, None, []
    by_id = [o for o in orders if o["order_id"].lower() == q.lower()]
    by_awb = [o for o in orders if o["awb"] and o["awb"].lower() == q.lower()]
    phone = normalise_phone(q)
    if by_id:
        matched_by, phone = "order ID", by_id[0]["customer_phone"]
    elif by_awb:
        matched_by, phone = "AWB", by_awb[0]["customer_phone"]
    elif len(phone) == 10 and any(o["customer_phone"] == phone for o in orders):
        matched_by = "phone"
    else:
        return None, None, []
    return matched_by, phone, newest_first([o for o in orders if o["customer_phone"] == phone])


# --------------------------------------------------------- 2. suggested reply
def latest_order(phone, orders):
    mine = newest_first([o for o in orders if o["customer_phone"] == phone])
    return mine[0] if mine else None


def suggested_reply(order, now=None):
    """Template reply based on the order's status. Delivery times follow kb-004:
    ships in 1-2 business days, delivered in 3-7 business days."""
    if order is None:
        return ("Hi, thanks for reaching out! We couldn't find an order for this number. "
                "Could you please share your order ID so we can check it for you?")
    name = order["customer_name"].split()[0]
    oid, courier, awb = order["order_id"], order["courier"], order["awb"]
    placed = datetime.fromisoformat(order["created_at"]).strftime("%d %b")
    status = order["status"]

    if status == "shipped" and is_delayed(order, now):
        return (f"Hi {name}, we're really sorry for the delay. Your order {oid} (placed {placed}) "
                f"was shipped with {courier} (AWB {awb}) and is taking longer than our usual "
                f"3–7 business days. We're checking with {courier} right now and will get back "
                f"to you with an update.")
    templates = {
        "placed": (f"Hi {name}, thanks for your order {oid}! We've received it and it will ship "
                   f"within 1–2 business days. We'll share the tracking number once it ships."),
        "packed": (f"Hi {name}, your order {oid} ({order['items']}) is packed and will be handed "
                   f"to our courier within 1–2 business days. We'll share the tracking number "
                   f"as soon as it ships."),
        "shipped": (f"Hi {name}, your order {oid} has shipped with {courier} (AWB {awb}). "
                    f"Delivery usually takes 3–7 business days depending on your pin code. "
                    f"You can track it on the {courier} website using the AWB number."),
        "out_for_delivery": (f"Hi {name}, good news! Your order {oid} is out for delivery with "
                             f"{courier} (AWB {awb}) and should reach you today."),
        "delivered": (f"Hi {name}, our records show your order {oid} ({order['items']}) was "
                      f"delivered by {courier} (AWB {awb}). If anything is wrong, such as a "
                      f"damaged, leaking or missing item, please reply with photos of the "
                      f"product and packaging and our team will sort it out."),
        "returned": (f"Hi {name}, your order {oid} has been returned to us (AWB {awb}). Our team "
                     f"is checking the refund for it and will update you shortly."),
        "cancelled": (f"Hi {name}, your order {oid} has been cancelled. If you were charged for "
                      f"it, please reply here and our team will check the refund for you."),
    }
    return templates.get(status, f"Hi {name}, we're checking on your order {oid} and will update you shortly.")


def ticket_queue(orders, tickets, now=None):
    """Open tickets (newest first), each with the customer's latest order and a reply."""
    multi = multi_ticket_customers(tickets)
    queue = []
    for t in newest_first(open_tickets(tickets)):
        order = latest_order(t["customer_phone"], orders)
        queue.append({"ticket": t, "order": order,
                      "order_delayed": bool(order) and is_delayed(order, now),
                      "open_tickets_for_customer": multi.get(t["customer_phone"], 1),
                      "reply": suggested_reply(order, now)})
    return queue
