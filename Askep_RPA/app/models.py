"""Модель даних: дії, шаблони (дерево) і бібліотека шаблонів.

Тут немає жодного коду інтерфейсу - тільки дані та прості операції над ними,
тому цей файл легко перевіряти автотестами.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Iterator, Optional

ACTION_CLICK = "click"    # Клацання
ACTION_PASTE = "paste"    # Вставлення тексту
ACTION_DRAG = "drag"      # Перенесення (затиснути в одній точці, відпустити в іншій)
ACTION_KEY = "key"        # натискання клавіші (Backspace, =, Enter, ctrl+a ...)
ACTION_CONDITION = "condition"   # Умова: гілка дочірніх дій виконується, коли з'явився її елемент


LOCATOR_MARKER = "marker"    # координати задає рухомий квадрат
LOCATOR_IMAGE = "image"      # координати знаходяться за зображенням на екрані (дія чекає на нього)
CONTROL_EMERGENCY = "emergency"   # виконується підряд, зупинка за F8
CONTROL_MANUAL = "manual"         # перед групою таких дій програма чекає на Enter

ACTION_TITLES = {
    ACTION_CLICK: "Клацання",
    ACTION_PASTE: "Вставлення",
    ACTION_DRAG: "Перенесення",
    ACTION_KEY: "Натискання клавіші",
    ACTION_CONDITION: "Умова",
}

# Коротші назви для кнопок вибору типу (щоб усі чотири вміщались у рядок)
ACTION_SHORT_TITLES = {
    ACTION_CLICK: "Клацання",
    ACTION_PASTE: "Вставлення",
    ACTION_DRAG: "Перенесення",
    ACTION_KEY: "Клавіша",
    ACTION_CONDITION: "Умова",
}

_KEY_ALIASES = {
    "return": "enter", "escape": "esc", "del": "delete", "ins": "insert", "pgup": "pageup",
    "pgdn": "pagedown", "pgdown": "pagedown", "control": "ctrl", "windows": "win",
    "plus": "+", "minus": "-", "equals": "=", "equal": "=", "spacebar": "space",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "caps": "capslock", "prtsc": "printscreen", "bksp": "backspace",
}
_NAMED_KEYS = {
    "backspace", "tab", "enter", "esc", "space", "delete", "insert", "home", "end", "pageup",
    "pagedown", "up", "down", "left", "right", "shift", "ctrl", "alt", "win", "capslock",
    "numlock", "scrolllock", "printscreen", "pause", "add", "subtract", "multiply", "divide",
    "decimal",
} | {f"f{i}" for i in range(1, 25)} | {f"num{i}" for i in range(10)}


def _normalize_one_key(part: str) -> Optional[str]:
    part = part.strip()
    if len(part) == 1:
        return part.lower()          # будь-який одиночний символ: літера, цифра, = - , . тощо
    name = part.lower()
    name = _KEY_ALIASES.get(name, name)
    if len(name) == 1 or name in _NAMED_KEYS:
        return name
    return None


def normalize_key(text: str) -> Optional[str]:
    """«Backspace» -> «backspace», «Ctrl + A» -> «ctrl+a», «=» -> «=». Невідома клавіша -> None."""
    text = (text or "").strip()
    if not text:
        return None
    if text == "+":
        return "+"
    parts = [p for p in text.split("+")]
    if len(parts) > 1 and parts[-1].strip() == "":      # «ctrl++» = ctrl і клавіша «+»
        parts = parts[:-2] + ["+"]
    result = []
    for part in parts:
        key = _normalize_one_key(part)
        if key is None:
            return None
        result.append(key)
    return "+".join(result)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Action:
    """Одна дія (квадрат). Для переносу використовуються обидві точки: (x, y) і (x2, y2)."""
    id: str = field(default_factory=new_id)
    name: str = ""
    type: str = ACTION_CLICK
    text: str = ""
    key: str = ""
    x: Optional[int] = None
    y: Optional[int] = None
    x2: Optional[int] = None
    y2: Optional[int] = None
    locator: str = LOCATOR_MARKER         # як визначаються координати
    image: str = ""                       # скріншот елемента (PNG у base64), якщо locator = image
    branch: bool = False                  # чи є гілка дочірніх дій (лише з locator = image)
    children: list = field(default_factory=list)   # дії гілки: виконуються, коли елемент з'явився
    control: str = CONTROL_EMERGENCY      # режим контролю саме цієї дії
    delay_ms: Optional[int] = None        # власна затримка ПЕРЕД дією (мс); None - загальна з налаштувань
    confidence: Optional[float] = None    # точність пошуку зображення (0.1-1.0); None - config.CONFIDENCE
    group: str = ""                       # «Умова»: спільний id сусідніх умов однієї групи

    @property
    def uses_image(self) -> bool:
        return self.locator == LOCATOR_IMAGE

    @property
    def slots(self) -> int:
        """Скільки пронумерованих квадратів займає дія (перенос = 2: «[12»)."""
        return 2 if self.type == ACTION_DRAG else 1

    def set_type(self, new_type: str) -> None:
        if new_type not in ACTION_TITLES:
            raise ValueError(f"Невідомий тип дії: {new_type}")
        self.type = new_type
        if new_type == ACTION_DRAG:
            self.set_locator(LOCATOR_MARKER)      # для переносу зображення не підтримується
        if new_type != ACTION_DRAG:
            self.x2 = self.y2 = None
        if new_type != ACTION_PASTE:
            self.text = ""
        if new_type != ACTION_KEY:
            self.key = ""
        if new_type == ACTION_CONDITION:
            self.locator = LOCATOR_IMAGE           # умова завжди визначається за зображенням
            self.branch = True                     # і завжди має гілку дочірніх дій
            self.x = self.y = None
            if not self.group:
                self.group = new_id()
        else:
            self.group = ""

    def set_locator(self, locator: str) -> None:
        if locator not in (LOCATOR_MARKER, LOCATOR_IMAGE):
            raise ValueError(f"Невідомий спосіб координат: {locator}")
        if locator == LOCATOR_IMAGE and self.type == ACTION_DRAG:
            raise ValueError("Для переносу зображення не підтримується")
        if locator == LOCATOR_MARKER and self.type == ACTION_CONDITION:
            raise ValueError("Умова працює лише за зображенням")
        self.locator = locator
        if locator == LOCATOR_MARKER:
            self.branch = False                   # гілка існує лише за умови «зображення»
            self.children = []

    def problems(self) -> list[str]:
        """Чого бракує, щоб дію можна було виконати."""
        found = []
        if self.type == ACTION_KEY:
            if not self.key.strip():
                found.append("не вказано клавішу")
            elif normalize_key(self.key) is None:
                found.append(f"невідома клавіша «{self.key}»")
            if self.uses_image and not self.image:
                found.append("не додано зображення елемента")
            return found
        if self.type == ACTION_CONDITION:
            if not self.image:
                found.append("не додано зображення елемента, за появою якого виконується умова")
            return found
        if self.type == ACTION_PASTE and not self.text.strip():
            found.append("не вказано текст для вставлення (без нього дія лише клацає)")
        if self.uses_image:
            if not self.image:
                found.append("не додано зображення елемента (клацни по іконці зображення)")
        elif self.x is None or self.y is None:
            found.append("не задано точку (перетягни квадрат-маркер)")
        if self.type == ACTION_DRAG and (self.x2 is None or self.y2 is None):
            found.append("не задано другу точку переносу")
        if self.type == ACTION_PASTE and not self.text:
            found.append("порожній текст для вставлення")
        return found

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "type": self.type, "text": self.text,
            "key": self.key, "x": self.x, "y": self.y, "x2": self.x2, "y2": self.y2,
            "locator": self.locator, "image": self.image, "branch": self.branch,
            "control": self.control, "delay_ms": self.delay_ms, "confidence": self.confidence, "group": self.group,
            "children": [c.to_dict() for c in self.children],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Action":
        kind = data.get("type", ACTION_CLICK)
        removed = kind not in ACTION_TITLES       # напр. прибраний тип «dates» зі старого файлу
        if removed:
            kind = ACTION_CLICK
            data = {**data, "children": [], "branch": False}
        is_condition = kind == ACTION_CONDITION
        return cls(
            id=str(data.get("id") or new_id()),
            name=str(data.get("name") or ""),
            type=kind,
            text=str(data.get("text") or ""),
            key=str(data.get("key") or ""),
            x=_int_or_none(data.get("x")), y=_int_or_none(data.get("y")),
            x2=_int_or_none(data.get("x2")), y2=_int_or_none(data.get("y2")),
            locator=LOCATOR_IMAGE if (is_condition or data.get("locator") == LOCATOR_IMAGE)
            else LOCATOR_MARKER,
            image=str(data.get("image") or ""),
            branch=True if is_condition else bool(data.get("branch", False)),
            group=str(data.get("group") or (new_id() if is_condition else "")),
            control=CONTROL_MANUAL if data.get("control") == CONTROL_MANUAL else CONTROL_EMERGENCY,
            delay_ms=_delay_or_none(data.get("delay_ms")),
            confidence=_confidence_or_none(data.get("confidence")),
            children=[Action.from_dict(c) for c in data.get("children", [])
                      if isinstance(c, dict)] if isinstance(data.get("children", []), list) else [],
        )

    def copy(self) -> "Action":
        return Action.from_dict(self.to_dict())

    def clone(self) -> "Action":
        """Копія з новими id (для дублювання й імпорту): сама дія і вся її гілка."""
        twin = Action.from_dict(self.to_dict())
        for node in walk_actions([twin]):
            node.id = new_id()
        return twin

    def describe(self) -> str:
        """Короткий опис функції дії для списків: «Вставлення: Привіт», «Клавіша: Enter»."""
        if self.type == ACTION_PASTE:
            text = " ".join(self.text.split())
            body = (text[:40] + "…") if len(text) > 40 else text
            kind = f"Вставлення: «{body}»" if body else "Вставлення"
        elif self.type == ACTION_KEY:
            kind = f"Клавіша: {self.key}" if self.key else "Клавіша"
        elif self.type == ACTION_CONDITION:
            kind = "Умова"
        else:
            kind = ACTION_SHORT_TITLES.get(self.type, self.type)
        where = "за зображенням" if self.uses_image else (
            f"({self.x}, {self.y})" if self.x is not None and self.type != ACTION_KEY else "")
        label = f"{self.name} · " if self.name else ""
        return f"{label}{kind} {where}".strip()


def _screen_or_none(value) -> Optional[tuple[int, int]]:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            return int(value[0]), int(value[1])
        except (TypeError, ValueError):
            return None
    return None


def _confidence_or_none(value):
    try:
        return None if value is None else min(1.0, max(0.1, round(float(value), 2)))
    except (TypeError, ValueError):
        return None


def _delay_or_none(value):
    try:
        return None if value is None else max(0, int(value))
    except (TypeError, ValueError):
        return None


def _int_or_none(value) -> Optional[int]:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def walk_actions(actions: list[Action]) -> Iterator[Action]:
    """Усі дії разом з гілками в порядку виконання: дія, потім її гілка, потім наступна."""
    for action in actions:
        yield action
        yield from walk_actions(action.children)


def count_actions(actions: list[Action]) -> int:
    return sum(1 for _ in walk_actions(actions))


def condition_group(items: list[Action], index: int) -> list[Action]:
    """Усі сусідні умови однієї групи, до якої належить items[index] (у порядку розміщення)."""
    first = items[index]
    if first.type != ACTION_CONDITION:
        return [first]
    start = index
    while start > 0 and _same_group(items[start - 1], first):
        start -= 1
    end = index
    while end + 1 < len(items) and _same_group(items[end + 1], first):
        end += 1
    return items[start:end + 1]


def _same_group(a: Action, b: Action) -> bool:
    return a.type == ACTION_CONDITION and b.type == ACTION_CONDITION and a.group == b.group


def slot_numbers(actions: list[Action]) -> list[int]:
    """Номер першого квадрата кожної дії (у порядку walk_actions):
    [клік, перенос, клік] -> [1, 2, 4]. Усі умови однієї групи мають один спільний номер."""
    numbers: list[int] = []
    current = 1

    def visit(items: list[Action]) -> None:
        nonlocal current
        previous: Optional[Action] = None
        shared = 0
        for action in items:
            if previous is not None and _same_group(previous, action):
                numbers.append(shared)                   # ще одна умова тієї ж групи
            else:
                shared = current
                numbers.append(current)
                current += action.slots
            previous = action
            visit(action.children)

    visit(actions)
    return numbers


def restrict_tree(actions: list[Action], ids: set) -> list[Action]:
    """Копія дерева дій, у якій лишились тільки дії з ids (для тестового запуску).
    Відмічена дія, батько якої не відмічений, стає дією верхнього рівня."""
    result: list[Action] = []
    for action in actions:
        inner = restrict_tree(action.children, ids)
        if action.id in ids:
            copy = Action.from_dict({**action.to_dict(), "children": []})
            copy.children = inner
            copy.branch = bool(inner) and action.branch
            result.append(copy)
        else:
            result.extend(inner)
    return result


def find_action_list(actions: list[Action], action_id: str):
    """(список, індекс) дії з таким id у дереві або None."""
    for index, action in enumerate(actions):
        if action.id == action_id:
            return actions, index
        found = find_action_list(action.children, action_id)
        if found:
            return found
    return None


def move_group(actions: list[Action], old: int, new: int, group: set) -> bool:
    """Як move_action, але разом із рядком переносяться всі виділені дії (group - їхні id).
    Виділені дії, що лежать у гілці виділеної, їдуть разом зі своїм батьком."""
    flat = list(walk_actions(actions))
    if old == new or not (0 <= old < len(flat)) or not (0 <= new < len(flat)):
        return False
    moved = flat[old]
    if moved.id not in group or len(group) < 2:
        return move_action(actions, old, new)
    # корені виділення: виділені дії, предки яких не виділені (їх гілки їдуть разом із ними)
    roots: list[Action] = []

    def collect(items: list[Action]) -> None:
        for item in items:
            if item.id in group:
                roots.append(item)
            else:
                collect(item.children)

    collect(actions)
    inside = {n.id for r in roots for n in walk_actions([r])}
    order = flat[:]
    order.insert(new, order.pop(old))
    position = order.index(moved)
    anchor = None
    for candidate in order[position + 1:]:
        if candidate.id not in inside:
            anchor = candidate
            break
    for root in roots:
        source, index = find_action_list(actions, root.id)
        del source[index]
    if anchor is None:
        actions.extend(roots)
    else:
        target, anchor_index = find_action_list(actions, anchor.id)
        target[anchor_index:anchor_index] = roots
    return True


def move_action(actions: list[Action], old: int, new: int) -> bool:
    """Переставляє рядок old -> new у плоскому порядку walk_actions (з усією його гілкою).
    Нове місце: перед дією, що опиняється одразу після перенесеної (у її списку), інакше - у кінець.
    Повертає True, якщо щось змінилось."""
    flat = list(walk_actions(actions))
    if old == new or not (0 <= old < len(flat)) or not (0 <= new < len(flat)):
        return False
    moved = flat[old]
    inside = {a.id for a in walk_actions([moved])}
    order = flat[:]
    order.insert(new, order.pop(old))
    position = order.index(moved)
    anchor = order[position + 1] if position + 1 < len(order) else None
    if anchor is not None and anchor.id in inside:
        return False                                  # кинули всередину власної гілки
    source, index = find_action_list(actions, moved.id)
    del source[index]
    if anchor is None:
        actions.append(moved)
    else:
        target, anchor_index = find_action_list(actions, anchor.id)
        target.insert(anchor_index, moved)
    return True


@dataclass
class Template:
    """Шаблон: власні дії + дочірні шаблони (будь-якої глибини)."""
    id: str = field(default_factory=new_id)
    name: str = ""
    actions: list[Action] = field(default_factory=list)
    children: list["Template"] = field(default_factory=list)
    expanded: bool = True
    screen: Optional[tuple[int, int]] = None     # розмір екрана, для якого записано координати

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "expanded": self.expanded,
            "screen": list(self.screen) if self.screen else None,
            "actions": [a.to_dict() for a in self.actions],
            "children": [c.to_dict() for c in self.children],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Template":
        return cls(
            id=str(data.get("id") or new_id()),
            name=str(data.get("name") or ""),
            expanded=bool(data.get("expanded", True)),
            screen=_screen_or_none(data.get("screen")),
            actions=[Action.from_dict(a) for a in data.get("actions", [])],
            children=[Template.from_dict(c) for c in data.get("children", [])],
        )

    def walk(self) -> Iterator["Template"]:
        """Цей шаблон, а потім усі нащадки (вглиб, зверху вниз)."""
        yield self
        for child in self.children:
            yield from child.walk()


class Library:
    """Весь перелік шаблонів з файлу (корінь = материнські шаблони)."""

    def __init__(self, templates: Optional[list[Template]] = None,
                 screen: Optional[tuple[int, int]] = None):
        self.templates: list[Template] = templates or []
        self.screen = screen  # розмір екрана, для якого записані координати

    # --- пошук ---
    def find(self, template_id: str) -> Optional[Template]:
        for root in self.templates:
            for node in root.walk():
                if node.id == template_id:
                    return node
        return None

    def parent_of(self, template_id: str) -> Optional[Template]:
        """Батько шаблону; None - якщо це материнський шаблон (або такого немає)."""
        for root in self.templates:
            for node in root.walk():
                if any(c.id == template_id for c in node.children):
                    return node
        return None

    def siblings_of(self, template_id: str) -> list[Template]:
        parent = self.parent_of(template_id)
        return self.templates if parent is None else parent.children

    # --- зміни ---
    def attach(self, template: Template, parent_id: Optional[str] = None) -> None:
        """Додає шаблон у кінець списку материнських або дочірніх."""
        if parent_id is None:
            self.templates.append(template)
            return
        parent = self.find(parent_id)
        if parent is None:
            raise KeyError("Материнський шаблон не знайдено")
        parent.children.append(template)
        parent.expanded = True

    def remove(self, template_id: str) -> bool:
        siblings = self.siblings_of(template_id)
        for index, node in enumerate(siblings):
            if node.id == template_id:
                del siblings[index]
                return True
        return False

    # --- нумерація «Шаблон 1.2» ---
    def numbering(self) -> dict[str, str]:
        result: dict[str, str] = {}

        def visit(items: list[Template], prefix: str) -> None:
            for index, node in enumerate(items, start=1):
                number = f"{prefix}{index}"
                result[node.id] = number
                visit(node.children, number + ".")

        visit(self.templates, "")
        return result

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "screen": list(self.screen) if self.screen else None,
            "templates": [t.to_dict() for t in self.templates],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Library":
        screen = data.get("screen")
        screen_tuple = None
        if isinstance(screen, (list, tuple)) and len(screen) == 2:
            try:
                screen_tuple = (int(screen[0]), int(screen[1]))
            except (TypeError, ValueError):
                screen_tuple = None
        return cls(
            templates=[Template.from_dict(t) for t in data.get("templates", [])],
            screen=screen_tuple,
        )


def flatten_actions(template: Template) -> list[Action]:
    """Порядок виконання: дії шаблону, потім дії дочірніх (по черзі, вглиб)."""
    result: list[Action] = []
    for node in template.walk():
        result.extend(walk_actions(node.actions))
    return result


def problems_in(template: Template) -> list[str]:
    """Перелік проблем у шаблоні й нащадках, щоб показати користувачу до старту."""
    found = []
    for node in template.walk():
        found.extend(action_problems(node))
    return found


def action_problems(template: Template) -> list[str]:
    """Проблеми лише власних дій шаблону (разом з гілками)."""
    found = []
    label = template.name or "без назви"
    for action, number in zip(walk_actions(template.actions), slot_numbers(template.actions)):
        for text in action.problems():
            found.append(f"Шаблон «{label}», дія {number}: {text}")
    return found
