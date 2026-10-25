MODULES = ("patient_records", "consult_notes", "billing", "pharmacy", "reports", "settings")
LEVELS = ("none", "view", "edit")

# Roles a person may ask for at sign-up. Admin is never self-requested, only granted
# by another Admin when approving.
REQUESTABLE_ROLES = ("front_desk", "nurse", "doctor", "pharmacist", "cashier")

USERNAME_REGEX = r"^[a-z0-9._-]{4,32}$"

DEFAULT_ROLES = [
    ("front_desk", "Front desk", "អ្នកទទួលភ្ញៀវ"),
    ("nurse", "Nurse", "គិលានុបដ្ឋាយិកា"),
    ("doctor", "Doctor", "គ្រូពេទ្យ"),
    ("pharmacist", "Pharmacist", "ឱសថការី"),
    ("cashier", "Cashier", "ថ្នាក់គិតលុយ"),
    ("admin", "Admin", "អ្នកគ្រប់គ្រង"),
]

# Default permission matrix (same as the Settings screen). Admin can change any cell.
DEFAULT_PERMISSIONS = {
    "front_desk": dict(
        patient_records="edit",
        consult_notes="none",
        billing="view",
        pharmacy="none",
        reports="none",
        settings="none",
    ),
    "nurse": dict(
        patient_records="edit",
        consult_notes="view",
        billing="none",
        pharmacy="none",
        reports="none",
        settings="none",
    ),
    "doctor": dict(
        patient_records="edit",
        consult_notes="edit",
        billing="view",
        pharmacy="view",
        reports="view",
        settings="none",
    ),
    "pharmacist": dict(
        patient_records="view",
        consult_notes="none",
        billing="none",
        pharmacy="edit",
        reports="none",
        settings="none",
    ),
    "cashier": dict(
        patient_records="view",
        consult_notes="none",
        billing="edit",
        pharmacy="none",
        reports="view",
        settings="none",
    ),
    "admin": dict(
        patient_records="edit",
        consult_notes="edit",
        billing="edit",
        pharmacy="edit",
        reports="edit",
        settings="edit",
    ),
}
