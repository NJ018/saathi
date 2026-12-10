"""The die. Every player, the user and each companion, rolls this one."""
import secrets


def roll() -> int:
    """An unbiased 1 to 6 from the operating system's randomness."""
    return secrets.randbelow(6) + 1
