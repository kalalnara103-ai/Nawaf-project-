from dataclasses import dataclass


def xp_for_level(level: int) -> int:
    return 5 * level * level + 50 * level + 100


def total_xp_for_level(level: int) -> int:
    total = 0
    for i in range(level):
        total += xp_for_level(i)
    return total


@dataclass
class LevelInfo:
    level: int
    current_level_xp: int
    needed_for_next: int
    total_for_current: int


def get_level_info(total_xp: int) -> LevelInfo:
    level = 0
    needed = xp_for_level(0)
    acc = 0
    while total_xp >= acc + needed:
        acc += needed
        level += 1
        needed = xp_for_level(level)
    return LevelInfo(
        level=level,
        current_level_xp=total_xp - acc,
        needed_for_next=needed,
        total_for_current=acc,
    )
