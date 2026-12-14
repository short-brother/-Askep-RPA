"""Українські слова з правильним відмінюванням."""


def plural(n: int, one: str, few: str, many: str) -> str:
    """plural(1, 'дія', 'дії', 'дій') -> '1 дія'; 2-4 -> few; 5-20, 11-14 -> many; 21 -> one."""
    n = abs(int(n))
    if n % 100 in (11, 12, 13, 14):
        word = many
    elif n % 10 == 1:
        word = one
    elif n % 10 in (2, 3, 4):
        word = few
    else:
        word = many
    return f"{n} {word}"


def plural_actions(n: int) -> str:
    """1 дія, 2 дії, 5 дій, 11 дій, 21 дія, 22 дії ..."""
    return plural(n, "дія", "дії", "дій")
