"""In which order modules start: after the modules they depend on."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .registry import RegisteredModule


def topological(records: list[RegisteredModule]) -> list[RegisteredModule]:
    """Order records so every module starts after the modules it depends on.

    Ties keep the (priority, name) order, so behaviour stays predictable across
    boots. A dependency cycle cannot be ordered, so those records keep their
    priority position instead of failing the whole chassis.
    """
    by_name = {record.spec.name: record for record in records}
    order: dict[str, int] = {}
    position = 0

    def visit(record: RegisteredModule, trail: tuple[str, ...]) -> None:
        nonlocal position
        name = record.spec.name
        if name in order or name in trail:
            return
        for dependency in record.spec.depends_on:
            target = by_name.get(dependency)
            if target is not None:
                visit(target, (*trail, name))
        order[name] = position
        position += 1

    for record in records:
        visit(record, ())
    return sorted(
        records,
        key=lambda record: (
            order.get(record.spec.name, 0),
            record.spec.priority,
            record.spec.name,
        ),
    )


def dependency_cycles(records: list[RegisteredModule]) -> list[str]:
    """Return the dependency edges that close a cycle, if any."""
    by_name = {record.spec.name: record for record in records}
    finished: set[str] = set()
    visiting: set[str] = set()
    edges: list[str] = []

    def walk(record: RegisteredModule) -> None:
        visiting.add(record.spec.name)
        for dependency in record.spec.depends_on:
            target = by_name.get(dependency)
            if target is None:
                continue
            if target.spec.name in visiting:
                edges.append(f"{record.spec.name} -> {target.spec.name}")
            elif target.spec.name not in finished:
                walk(target)
        visiting.discard(record.spec.name)
        finished.add(record.spec.name)

    for record in records:
        if record.spec.name not in finished:
            walk(record)
    return sorted(set(edges))


__all__ = ["dependency_cycles", "topological"]
