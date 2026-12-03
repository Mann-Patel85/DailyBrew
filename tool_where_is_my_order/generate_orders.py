# generate_orders.py: grow the sample orders.csv to ~1,000 realistic rows.
#
#   python generate_orders.py        -> data/orders.csv (1,000 rows) + data/tickets.csv (20 rows)
#
# - The 4 sample orders and 2 sample tickets are kept exactly as given.
# - Fixed random seed, so every run produces the same file.
# - Status depends on order age (as of NOW), following Daily Brew's policy:
#   ships in 1-2 business days, delivered in 3-7 business days (kb-004).
import csv, os, random
from datetime import datetime, timedelta

random.seed(42)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "data")

TOTAL_ROWS = 1000
NOW = datetime(2026, 12, 3, 12, 0)           # "today" for the dataset
START = datetime(2026, 10, 15)               # first generated order
FIRST_NEW_ID = 10235                         # samples use DB10231-DB10234

FIELDS = ["order_id", "customer_phone", "customer_name", "created_at", "status",
          "courier", "awb", "pincode", "items", "total"]

SAMPLE_ORDERS = [
    ["DB10231", "9876500011", "Asha R", "2026-11-20T10:12:00", "shipped", "Delhivery", "DL883201", "560034", "Cold Brew 6-pack x1", "540"],
    ["DB10232", "9876500022", "Rohit K", "2026-11-21T14:40:00", "delivered", "BlueDart", "BD772110", "400050", "Beans 250g x2", "798"],
    ["DB10233", "9876500011", "Asha R", "2026-11-25T09:05:00", "packed", "", "", "560034", "Instant Coffee x3", "747"],
    ["DB10234", "9876500033", "Meera S", "2026-11-18T18:22:00", "returned", "Delhivery", "DL883355", "110017", "Cold Brew 6-pack x1", "540"],
]
SAMPLE_TICKETS = [
    ["T501", "9876500011", "2026-11-26T11:00:00", "whatsapp", "where is my order??", "open"],
    ["T502", "9876500033", "2026-11-26T12:30:00", "email", "I never got my coffee, refund please", "open"],
]

# Unit prices taken from the sample rows: 540 / 6-pack, 399 / 250g beans, 249 / instant.
PRODUCTS = {"Cold Brew 6-pack": 540, "Beans 250g": 399, "Instant Coffee": 249}
PRODUCT_WEIGHTS = [0.45, 0.30, 0.25]

# Couriers and AWB prefixes (sample uses DL... for Delhivery, BD... for BlueDart).
COURIERS = {"Delhivery": "DL", "BlueDart": "BD", "Xpressbees": "XB", "Ecom Express": "EE"}
COURIER_WEIGHTS = [0.45, 0.25, 0.18, 0.12]

# Real Indian pincodes across metros and large cities.
PINCODES = [
    "560034", "560066", "560102", "560001", "560076",   # Bengaluru
    "400050", "400076", "400001", "400703", "400064",   # Mumbai / Navi Mumbai
    "110017", "110092", "110001", "110025", "110085",   # Delhi
    "122001", "122018", "201301", "201304",             # Gurugram / Noida
    "600040", "600001", "600097",                       # Chennai
    "500081", "500001", "500032",                       # Hyderabad
    "411057", "411001", "411014",                       # Pune
    "700091", "700001", "700064",                       # Kolkata
    "380015", "380001", "302001", "302017",             # Ahmedabad / Jaipur
    "226010", "160017", "682024", "641004", "452010",   # Lucknow / Chandigarh / Kochi / Coimbatore / Indore
]

FIRST_NAMES = [
    "Aarav", "Aditi", "Aditya", "Akash", "Amit", "Ananya", "Anjali", "Ankit", "Arjun", "Ayesha",
    "Deepak", "Divya", "Farhan", "Gaurav", "Ishaan", "Isha", "Karan", "Kavya", "Kiran", "Lakshmi",
    "Manish", "Meghna", "Mohit", "Neha", "Nikhil", "Nisha", "Pooja", "Pranav", "Priya", "Rahul",
    "Rajesh", "Ravi", "Riya", "Sahil", "Sanjay", "Sara", "Shreya", "Siddharth", "Simran", "Sneha",
    "Suresh", "Tanvi", "Varun", "Vikram", "Vivek", "Zoya", "Arnav", "Bhavna", "Chetan", "Harsh",
    "Imran", "Jaya", "Kunal", "Lavanya", "Naveen", "Om", "Payal", "Rohan", "Sunita", "Tarun",
]
LAST_INITIALS = "ABCDGIJKMNPRSTVY"


def make_customers(n):
    """Unique customers with a 10-digit mobile number (starts 6-9) and a home pincode."""
    taken = {r[1] for r in SAMPLE_ORDERS}
    customers = []
    while len(customers) < n:
        phone = random.choice("6789") + "".join(random.choice("0123456789") for _ in range(9))
        if phone in taken:
            continue
        taken.add(phone)
        name = f"{random.choice(FIRST_NAMES)} {random.choice(LAST_INITIALS)}"
        customers.append((phone, name, random.choice(PINCODES)))
    return customers


def make_items():
    """1-2 different products, quantity 1-3 each. Returns (items_text, total)."""
    n = 1 if random.random() < 0.8 else 2
    names = []
    while len(names) < n:
        p = random.choices(list(PRODUCTS), PRODUCT_WEIGHTS)[0]
        if p not in names:
            names.append(p)
    parts, total = [], 0
    for p in names:
        qty = random.choices([1, 2, 3], [0.65, 0.25, 0.10])[0]
        parts.append(f"{p} x{qty}")
        total += PRODUCTS[p] * qty
    return "; ".join(parts), total


def pick_status(age_days):
    """Status by order age; includes a few delayed ('stuck') shipments and cancellations."""
    if age_days < 0.5:
        table = {"placed": 0.6, "packed": 0.4}
    elif age_days < 2:
        table = {"packed": 0.4, "shipped": 0.55, "cancelled": 0.05}
    elif age_days < 4:
        table = {"shipped": 0.6, "out_for_delivery": 0.15, "delivered": 0.2, "cancelled": 0.05}
    elif age_days < 9:
        table = {"delivered": 0.62, "shipped": 0.25, "out_for_delivery": 0.06, "cancelled": 0.04,
                 "returned": 0.03}
    else:
        table = {"delivered": 0.86, "returned": 0.05, "shipped": 0.04, "cancelled": 0.05}
    return random.choices(list(table), list(table.values()))[0]


def make_orders():
    n_new = TOTAL_ROWS - len(SAMPLE_ORDERS)
    customers = make_customers(650)
    # Most customers order once; a few are repeat buyers.
    weights = [random.choices([1, 2, 4, 8], [0.6, 0.25, 0.1, 0.05])[0] for _ in customers]

    # Random day, then an hour weighted towards waking hours (few orders 1-7 am).
    hour_w = [2, 1, 1, 1, 1, 1, 2, 4, 6, 8, 9, 9, 9, 8, 8, 8, 8, 9, 10, 11, 12, 11, 8, 4]
    days = (NOW.date() - START.date()).days
    times = []
    while len(times) < n_new:
        t = (START + timedelta(days=random.randint(0, days),
                               hours=random.choices(range(24), hour_w)[0],
                               minutes=random.randint(0, 59)))
        if t < NOW - timedelta(minutes=30):          # nothing in the future
            times.append(t)
    times.sort()

    used_awbs = {r[6] for r in SAMPLE_ORDERS if r[6]}
    rows = []
    for i, t in enumerate(times):
        t = t.replace(second=0, microsecond=0)
        phone, name, pincode = random.choices(customers, weights)[0]
        status = pick_status((NOW - t).total_seconds() / 86400)
        courier = awb = ""
        if status in ("shipped", "out_for_delivery", "delivered", "returned"):
            courier = random.choices(list(COURIERS), COURIER_WEIGHTS)[0]
            while not awb or awb in used_awbs:
                awb = COURIERS[courier] + str(random.randint(100000, 999999))
            used_awbs.add(awb)
        items, total = make_items()
        rows.append([f"DB{FIRST_NEW_ID + i}", phone, name, t.strftime("%Y-%m-%dT%H:%M:%S"),
                     status, courier, awb, pincode, items, total])
    return SAMPLE_ORDERS + rows


# Ticket scenarios: (order status to pick from, min order age in days, messages, ticket status).
# Each new ticket belongs to the customer's LATEST order, and its message matches that
# order's state. A message can be (text, product) when it names a product the order
# must contain. Some messages include the order id, most don't (lookup by phone).
TICKET_SCENARIOS = [
    ("shipped", 8, ["where is my order? its been more than a week", "Still haven't received my order {oid}. What is going on?",
                    "mera order kab aayega? bahut din ho gaye", "order abhi tak nahi aaya, please check",
                    "This is ridiculous, ordered ages ago and nothing has arrived!!"], "open"),
    ("shipped", 1, ["tracking link is not updating for {oid}", ("when will my cold brew arrive?", "Cold Brew")], "open"),
    ("out_for_delivery", 0, ["is my order coming today?"], "open"),
    ("packed", 0, ["when will my order ship?", "please cancel my order {oid}, ordered by mistake"], "open"),
    ("delivered", 5, [("one cold brew bottle was leaking when it arrived", "Cold Brew"),
                      ("received wrong item, I ordered beans but got instant coffee", "Beans"),
                      ("order {oid} delivered but one item is missing", ";")], "closed"),
    ("returned", 10, ["what is the status of my refund for {oid}?", "return picked up a week back, refund kab milega?"], "open"),
    ("cancelled", 3, ["why was my order cancelled? I was charged"], "closed"),
]
CHANNELS = ["whatsapp", "whatsapp", "whatsapp", "email", "email"]


def make_tickets(orders):
    """20 tickets total: the 2 samples + one per scenario message + 2 follow-ups."""
    sample_phones = {t[1] for t in SAMPLE_TICKETS}
    used, tickets = set(sample_phones), list(SAMPLE_TICKETS)
    latest = {}                                   # phone -> that customer's latest order
    for o in orders[len(SAMPLE_ORDERS):]:
        latest[o[1]] = o
    for status, min_age, messages, t_status in TICKET_SCENARIOS:
        for msg in messages:
            msg, product = msg if isinstance(msg, tuple) else (msg, "")
            pool = [o for o in latest.values()
                    if o[4] == status and o[1] not in used and product in o[8]
                    and datetime.fromisoformat(o[3]) + timedelta(days=min_age, hours=3) < NOW]
            o = random.choice(pool)
            used.add(o[1])
            # ticket raised at least min_age days after the order, 8 am-11 pm, never in the future
            earliest = datetime.fromisoformat(o[3]) + timedelta(days=min_age, hours=1)
            if status == "out_for_delivery":
                # "is my order coming today?" only makes sense this morning (NOW is noon)
                t = NOW - timedelta(minutes=random.randint(30, 180))
            else:
                for _ in range(200):   # prefer a daytime slot; capped so it can never hang
                    t = earliest + (NOW - earliest) * random.uniform(0.3, 0.95)
                    if 8 <= t.hour < 23:
                        break
            tickets.append([None, o[1], t.replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%S"),
                            random.choice(CHANNELS), msg.format(oid=o[0]), t_status])

    # Follow-ups: 2 customers with a delayed order chase again -> more than 1 open ticket.
    delayed_open = [t for t in tickets[2:2 + len(TICKET_SCENARIOS[0][2])]]
    for t0, msg in zip(random.sample(delayed_open, 2), ["any update on my order??", "koi update? still waiting"]):
        first = datetime.fromisoformat(t0[2])
        for _ in range(200):                      # 4-30 h later, daytime, not in the future
            t = first + timedelta(hours=random.uniform(4, 30))
            if 8 <= t.hour < 23 and t < NOW:
                break
        else:
            t = first + (NOW - first) / 2
        tickets.append([None, t0[1], t.replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%S"),
                        random.choice(CHANNELS), msg, "open"])
    tickets[2:] = sorted(tickets[2:], key=lambda r: r[2])
    for i, t in enumerate(tickets[2:]):
        t[0] = f"T{503 + i}"
    return tickets


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    orders = make_orders()
    tickets = make_tickets(orders)
    write_csv(os.path.join(OUT_DIR, "orders.csv"), FIELDS, orders)
    write_csv(os.path.join(OUT_DIR, "tickets.csv"),
              ["ticket_id", "customer_phone", "created_at", "channel", "message", "status"],
              tickets)
    print(f"orders.csv: {len(orders)} rows, tickets.csv: {len(tickets)} rows -> {OUT_DIR}")
