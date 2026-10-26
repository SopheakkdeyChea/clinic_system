"""English and Khmer API messages.

Code keeps writing English messages. The error handler passes every message through
`translate()` and picks the language with `resolve_language()`:

1. the signed-in user's `locale` (changed with PATCH /api/v1/auth/me/),
2. else `?lang=km` or `?lang=en`,
3. else the `Accept-Language` header,
4. else English.

A message that is not in the catalog is returned unchanged, so a missing translation
shows English instead of failing. Add new messages to KM (exact text) or KM_PATTERNS
(text with a number or name in it).
"""

import re

LANGUAGES = ("en", "km")
DEFAULT_LANGUAGE = "en"

KM = {
    # core
    "Some fields are not valid.": "ទិន្នន័យខ្លះមិនត្រឹមត្រូវទេ។",
    "Too many requests. Try again later.": "សំណើច្រើនពេក។ សូមព្យាយាមម្ដងទៀតនៅពេលក្រោយ។",
    "Request failed.": "សំណើបរាជ័យ។",
    "You must change your temporary password first.": "អ្នកត្រូវប្ដូរពាក្យសម្ងាត់បណ្ដោះអាសន្នរបស់អ្នកជាមុនសិន។",
    "Your role does not allow this.": "តួនាទីរបស់អ្នកមិនអនុញ្ញាតសកម្មភាពនេះទេ។",
    # sign-in and sessions
    "Wrong username or password.": "ឈ្មោះអ្នកប្រើ ឬពាក្យសម្ងាត់មិនត្រឹមត្រូវ។",
    "Too many wrong attempts. Try again later or ask an administrator.": "ការព្យាយាមខុសច្រើនពេក។ សូមព្យាយាមម្ដងទៀតនៅពេលក្រោយ ឬទាក់ទងអ្នកគ្រប់គ្រង។",
    "Your account is not active. Contact your administrator.": "គណនីរបស់អ្នកមិនសកម្មទេ។ សូមទាក់ទងអ្នកគ្រប់គ្រង។",
    "Session expired. Sign in again.": "សម័យប្រើប្រាស់បានផុតកំណត់។ សូមចូលម្ដងទៀត។",
    "Session ended for your safety. Sign in again.": "សម័យប្រើប្រាស់ត្រូវបានបញ្ចប់ដើម្បីសុវត្ថិភាពរបស់អ្នក។ សូមចូលម្ដងទៀត។",
    # passwords
    "The current password is not correct.": "ពាក្យសម្ងាត់បច្ចុប្បន្នមិនត្រឹមត្រូវ។",
    "Use change password for your own account.": "សូមប្រើមុខងារប្ដូរពាក្យសម្ងាត់សម្រាប់គណនីផ្ទាល់ខ្លួនរបស់អ្នក។",
    "Use at least 8 characters.": "ប្រើយ៉ាងតិច ៨ តួអក្សរ។",
    "Use both upper and lower case letters.": "ប្រើទាំងអក្សរធំ និងអក្សរតូច។",
    "Include a number.": "បញ្ចូលលេខយ៉ាងតិចមួយ។",
    "Include a symbol.": "បញ្ចូលនិមិត្តសញ្ញាយ៉ាងតិចមួយ។",
    "The password cannot be the same as the username.": "ពាក្យសម្ងាត់មិនអាចដូចឈ្មោះអ្នកប្រើបានទេ។",
    "Use 4 to 32 letters, numbers, dot, dash or underscore.": "ប្រើ ៤ ដល់ ៣២ តួអក្សរ លេខ ចុច សញ្ញាដក ឬសញ្ញាគូសក្រោម។",
    # staff sign-up and users
    "This invite code is not valid.": "លេខកូដអញ្ជើញនេះមិនត្រឹមត្រូវទេ។",
    "This username is already taken.": "ឈ្មោះអ្នកប្រើនេះមានគេប្រើរួចហើយ។",
    "You must accept the terms to continue.": "អ្នកត្រូវយល់ព្រមតាមលក្ខខណ្ឌ ដើម្បីបន្ត។",
    "This request was already reviewed.": "សំណើនេះត្រូវបានពិនិត្យរួចហើយ។",
    "Choose a role for this person.": "សូមជ្រើសរើសតួនាទីសម្រាប់បុគ្គលនេះ។",
    "You cannot change your own role or status.": "អ្នកមិនអាចប្ដូរតួនាទី ឬស្ថានភាពរបស់ខ្លួនឯងបានទេ។",
    "Roles apply to staff accounts only.": "តួនាទីអនុវត្តចំពោះគណនីបុគ្គលិកប៉ុណ្ណោះ។",
    "Unknown role.": "មិនស្គាល់តួនាទីនេះទេ។",
    "There must be at least one active Admin.": "ត្រូវមានអ្នកគ្រប់គ្រងសកម្មយ៉ាងហោចណាស់ម្នាក់។",
    # roles and invite codes
    "The Admin role must keep edit access to Settings.": "តួនាទីអ្នកគ្រប់គ្រងត្រូវតែរក្សាសិទ្ធិកែសម្រួលលើការកំណត់។",
    'Send an object like {"billing": "view"}.': 'សូមផ្ញើវត្ថុដូចជា {"billing": "view"}។',
    "Unknown module.": "មិនស្គាល់ម៉ូឌុលនេះទេ។",
    "Level must be none, view or edit.": "កម្រិតត្រូវតែជា none, view ឬ edit។",
    "This code already exists.": "លេខកូដនេះមានរួចហើយ។",
    "Max uses cannot be lower than the times it was already used.": "ចំនួនប្រើអតិបរមាមិនអាចតិចជាងចំនួនដែលបានប្រើរួចហើយទេ។",
    # Django REST Framework defaults
    "This field is required.": "ត្រូវបំពេញវាលនេះ។",
    "This field may not be blank.": "វាលនេះមិនអាចទទេបានទេ។",
    "This field may not be null.": "វាលនេះមិនអាចគ្មានតម្លៃបានទេ។",
    "Not a valid string.": "មិនមែនជាអក្សរត្រឹមត្រូវទេ។",
    "A valid integer is required.": "ត្រូវបញ្ចូលចំនួនគត់ដែលត្រឹមត្រូវ។",
    "Must be a valid boolean.": "ត្រូវតែជាតម្លៃពិត ឬមិនពិតដែលត្រឹមត្រូវ។",
    "Enter a valid email address.": "សូមបញ្ចូលអ៊ីមែលដែលត្រឹមត្រូវ។",
    "Authentication credentials were not provided.": "មិនទាន់បានផ្ដល់ព័ត៌មានផ្ទៀងផ្ទាត់ភាពត្រឹមត្រូវទេ។",
    "You do not have permission to perform this action.": "អ្នកគ្មានសិទ្ធិអនុវត្តសកម្មភាពនេះទេ។",
    "Not found.": "រកមិនឃើញ។",
}

# (regex, Khmer template). \1, \2 ... are the groups captured from the English text.
KM_PATTERNS = [
    (re.compile(r"^Invalid module or level: (.+)\.$"), r"ម៉ូឌុល ឬកម្រិតមិនត្រឹមត្រូវ៖ \1។"),
    (re.compile(r'^"(.+)" is not a valid choice\.$'), r'"\1" មិនមែនជាជម្រើសត្រឹមត្រូវទេ។'),
    (
        re.compile(r"^Ensure this field has no more than (\d+) characters?\.$"),
        r"វាលនេះមិនអាចលើសពី \1 តួអក្សរបានទេ។",
    ),
    (
        re.compile(r"^Ensure this value is greater than or equal to (\d+)\.$"),
        r"តម្លៃនេះត្រូវតែធំជាង ឬស្មើ \1។",
    ),
    (
        re.compile(r"^Ensure this value is less than or equal to (\d+)\.$"),
        r"តម្លៃនេះត្រូវតែតូចជាង ឬស្មើ \1។",
    ),
]


def resolve_language(request) -> str:
    """Pick en or km for this request (see the module docstring for the order)."""
    if request is None:
        return DEFAULT_LANGUAGE
    try:
        user = request.user
        locale = getattr(user, "locale", None) if user and user.is_authenticated else None
    except Exception:  # a bad token must not break the error response
        locale = None
    if locale in LANGUAGES:
        return locale

    params = getattr(request, "query_params", None) or getattr(request, "GET", {})
    lang = (params.get("lang") or "").lower()
    if lang in LANGUAGES:
        return lang

    header = getattr(request, "META", {}).get("HTTP_ACCEPT_LANGUAGE", "")
    for part in header.split(","):
        tag = part.split(";")[0].strip().lower()[:2]
        if tag in LANGUAGES:
            return tag
    return DEFAULT_LANGUAGE


def translate(value, lang: str):
    """Translate a message, or every message inside a list or dict. Unknown text is kept."""
    if lang != "km":
        return value
    if isinstance(value, str):
        text = str(value)
        if text in KM:
            return KM[text]
        for pattern, template in KM_PATTERNS:
            if pattern.match(text):
                return pattern.sub(template, text)
        return text
    if isinstance(value, list):
        return [translate(v, lang) for v in value]
    if isinstance(value, dict):
        return {k: translate(v, lang) for k, v in value.items()}
    return value
