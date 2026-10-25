import pytest

from apps.accounts.password_policy import password_problems


@pytest.mark.parametrize("password", ["Str0ng!Pass", "Another-Pass1!", "xY9#longer-password"])
def test_staff_accepts_strong_passwords(password):
    assert password_problems(password, "staff", "someone") == []


@pytest.mark.parametrize(
    "password",
    [
        "Sh0rt!A",
        "alllowercase1!",
        "ALLUPPERCASE1!",
        "NoDigits!!Aa",
        "NoSymbol123Aa",
        "",
    ],
)
def test_staff_rejects_weak_passwords(password):
    assert password_problems(password, "staff") != []


def test_patients_only_need_eight_characters():
    assert password_problems("simplepw", "patient") == []
    assert password_problems("short", "patient") != []


def test_password_cannot_equal_the_username():
    assert password_problems("chenda.lim", "patient", "chenda.lim") != []
