"""Які шаблони відмічено хрестиком і в якому порядку їх виконувати."""
from __future__ import annotations

from app.models import Action, Library, Template, action_problems, walk_actions


class Selection:
    def __init__(self):
        self.order: list[str] = []

    def __contains__(self, template_id: str) -> bool:
        return template_id in self.order

    def toggle(self, library: Library, template_id: str) -> None:
        """Відмітити / зняти відмітку. Шаблон тягне за собою всіх своїх нащадків
        (у порядку розміщення); зняття відмітки знімає її й з нащадків."""
        node = library.find(template_id)
        if node is None:
            return
        ids = [n.id for n in node.walk()]
        if template_id in self.order:
            self.order = [i for i in self.order if i not in ids]
        else:
            self.order.extend(i for i in ids if i not in self.order)

    def prune(self, library: Library) -> None:
        self.order = [i for i in self.order if library.find(i) is not None]

    def clear(self) -> None:
        self.order = []

    def position(self, template_id: str) -> int:
        """Порядковий номер виконання (з 1) або 0, якщо не відмічено."""
        return self.order.index(template_id) + 1 if template_id in self.order else 0

    def templates(self, library: Library) -> list[Template]:
        found = (library.find(i) for i in self.order)
        return [t for t in found if t is not None]


def own_actions(templates: list[Template]) -> list[Action]:
    """Дії (верхнього рівня, з гілками всередині) лише самих відмічених шаблонів."""
    result: list[Action] = []
    for t in templates:
        result.extend(t.actions)
    return result


def own_problems(templates: list[Template]) -> list[str]:
    found = []
    for t in templates:
        found.extend(action_problems(t))
    return found
