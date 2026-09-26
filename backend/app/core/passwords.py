"""Password policy, enforced on every path that sets a password (create, self change, Creator reset)."""

MIN_LENGTH = 10
MAX_LENGTH = 128

# Short deny-list of the most common passwords that satisfy the length rule
_COMMON = {
    "1234567890", "12345678910", "123456789a", "qwertyuiop", "password12", "password123",
    "password1234", "1q2w3e4r5t", "qwerty1234", "qwerty123456", "abcdefghij", "0987654321",
    "1111111111", "0000000000", "iloveyou12", "administrator", "admin12345", "welcome123",
    "changeme123", "letmein1234", "shalom1234", "p@ssw0rd123", "passw0rd12", "qazwsxedcr",
}


def password_problem(password: str, username: str | None = None) -> str | None:
    """Hebrew description of why the password is rejected, or None if it is acceptable."""
    if len(password) < MIN_LENGTH:
        return f"הסיסמה חייבת להכיל לפחות {MIN_LENGTH} תווים"
    if len(password) > MAX_LENGTH:
        return f"הסיסמה ארוכה מדי (עד {MAX_LENGTH} תווים)"
    if password.strip() != password or not password.strip():
        return "הסיסמה לא יכולה להתחיל או להסתיים ברווח"
    lowered = password.lower()
    if username and username.lower() in lowered:
        return "הסיסמה לא יכולה להכיל את שם המשתמש"
    if lowered in _COMMON or len(set(password)) < 4:
        return "הסיסמה נפוצה או פשוטה מדי"
    return None
