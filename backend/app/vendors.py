"""Adding a vendor to the master. Every field is checked before it is saved, because the rules engine
trusts the master: a wrong GSTIN, state or bank account here would wrongly approve or reject invoices.

PAN, state and state code are not typed in; they are read from the GSTIN, so they cannot disagree with it.
A new vendor is always APPROVED: blocking is something that happens later to an existing vendor (KYC expiry).
"""
import re

from .rules.checks import gstin_valid

STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh",
    "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}


class VendorError(ValueError):
    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors                    # field -> message, so the form can show each next to its box


def clean(raw, existing, buyer_gstin):
    """Return the vendor row to save, or raise VendorError listing every problem at once."""
    v = {k: (str(raw.get(k) or "").strip()) for k in (
        "legal_name", "gstin", "city", "address", "payment_terms_days",
        "contact_phone", "bank_name", "account_number", "ifsc", "remit_email")}
    v["gstin"], v["ifsc"] = v["gstin"].upper(), v["ifsc"].upper()
    v["account_number"] = v["account_number"].replace(" ", "")
    e = {}

    if len(v["legal_name"]) < 3:
        e["legal_name"] = "Enter the vendor's legal name"
    elif any(x["legal_name"].casefold() == v["legal_name"].casefold() for x in existing):
        e["legal_name"] = "A vendor with this name is already in the master"

    g = v["gstin"]
    if g == "__SKIP__":                         # update() reuses these checks; the GSTIN never changes there
        pass
    elif not gstin_valid(g):
        e["gstin"] = "Not a valid GSTIN (15 characters, and the last one is a check digit)"
    elif g[:2] not in STATES:
        e["gstin"] = f"State code {g[:2]} is not an Indian state"
    elif g == buyer_gstin:
        e["gstin"] = "This is Kestrel's own GSTIN"
    elif any(x["gstin"] == g for x in existing):
        other = next(x for x in existing if x["gstin"] == g)
        e["gstin"] = f"Already in the master as {other['vendor_id']} ({other['legal_name']})"

    if not v["city"]:
        e["city"] = "Enter the city"
    if len(v["address"]) < 10:
        e["address"] = "Enter the full registered address"

    try:
        days = int(v["payment_terms_days"] or 30)
        if not 0 <= days <= 180:
            raise ValueError
        v["payment_terms_days"] = days
    except ValueError:
        e["payment_terms_days"] = "Payment terms must be 0 to 180 days"

    if v["contact_phone"] and not re.fullmatch(r"\+?[\d\s-]{8,16}", v["contact_phone"]):
        e["contact_phone"] = "Not a valid phone number"
    if len(v["bank_name"]) < 3:
        e["bank_name"] = "Enter the bank's name"
    if not re.fullmatch(r"\d{9,18}", v["account_number"]):
        e["account_number"] = "Account numbers are 9 to 18 digits"
    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", v["ifsc"]):
        e["ifsc"] = "IFSC is 11 characters: 4 letters, a zero, then 6 letters or digits"
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["remit_email"]):
        e["remit_email"] = "Enter the email the vendor's remittance advice goes to"

    if e:
        raise VendorError(e)
    if g == "__SKIP__":
        return v
    v["pan"], v["state_code"], v["state"] = g[2:12], g[:2], STATES[g[:2]]
    v["status"], v["status_reason"] = "APPROVED", ""
    return v


EDITABLE = ("legal_name", "address", "city", "payment_terms_days", "contact_phone", "remit_email", "bank_name",
            "account_number", "ifsc", "status", "status_reason")
BANK = ("bank_name", "account_number", "ifsc")
LABELS = {"legal_name": "Legal name", "address": "Address", "city": "City", "payment_terms_days": "Payment terms",
          "contact_phone": "Phone", "remit_email": "Remittance email", "bank_name": "Bank",
          "account_number": "Account number", "ifsc": "IFSC", "status": "Status", "status_reason": "Blocked because"}


def update(raw, current, existing, buyer_gstin):
    """Edit a vendor. Returns (row to save, [(field, old, new)]), or raises VendorError.

    Only the fields that change are checked, so older data (a missing city, say) never blocks an unrelated edit.
    The GSTIN can't change: it is who the vendor is for GST, and a new GSTIN is a new vendor. Changing bank
    details is how most vendor fraud works ("we have a new account"), so it needs a note saying how the new
    account was verified, and so does blocking or unblocking. Every change is logged."""
    others = [x for x in existing if x["vendor_id"] != current["vendor_id"]]
    e = {}
    g = str(raw.get("gstin") or current["gstin"]).strip().upper()
    if g != current["gstin"]:
        e["gstin"] = "The GSTIN can't be changed: a different GSTIN is a different vendor. Add it as a new one"
    new = dict(current)
    for k in EDITABLE:
        if k in raw:
            new[k] = str(raw.get(k) if raw.get(k) is not None else "").strip()
    new["ifsc"] = new["ifsc"].upper()
    new["account_number"] = new["account_number"].replace(" ", "")
    new["status"] = (new["status"] or "APPROVED").upper()
    try:
        new["payment_terms_days"] = int(new["payment_terms_days"])
    except (TypeError, ValueError):
        pass
    changed = [k for k in EDITABLE if str(new[k]) != str(current[k] if current[k] is not None else "")]

    # check what changed with the same rules as a new vendor
    probe = {**{k: new[k] for k in ("legal_name", "city", "address", "payment_terms_days", "contact_phone",
                                    "bank_name", "account_number", "ifsc", "remit_email")}, "gstin": "__skip__"}
    try:
        clean(probe, others, buyer_gstin)
    except VendorError as ve:
        e.update({k: m for k, m in ve.errors.items() if k in changed or (k == "ifsc" and set(BANK) & set(changed))})
    if new["status"] not in ("APPROVED", "BLOCKED"):
        e["status"] = "Status is approved or blocked"
    if new["status"] == "BLOCKED" and not new["status_reason"]:
        e["status_reason"] = "Say why the vendor is blocked"
    if new["status"] == "APPROVED":
        new["status_reason"] = ""
        changed = [k for k in changed if k != "status_reason"] + (["status_reason"] if current["status_reason"] else [])
    note = str(raw.get("note") or "").strip()
    if set(BANK) & set(changed) and len(note) < 5:
        e["note"] = "Say how the new bank account was verified (e.g. called the known number)"
    elif "status" in changed and len(note) < 5:
        e["note"] = "Say why the vendor is being " + ("blocked" if new["status"] == "BLOCKED" else "unblocked")
    if not changed and not e:
        e["form"] = "Nothing changed"
    if e:
        raise VendorError(e)
    return new, [(k, current[k], new[k]) for k in dict.fromkeys(changed)], note


def masked(field, value):
    """Account numbers are logged in full but shown as the last four digits."""
    v = "" if value is None else str(value)
    return f"••••{v[-4:]}" if field == "account_number" and v else v


def next_id(existing):
    """V111 after V110: one past the highest number in use."""
    nums = [int(m.group(1)) for x in existing if (m := re.fullmatch(r"V(\d+)", x["vendor_id"]))]
    return f"V{max(nums, default=0) + 1:03d}"
