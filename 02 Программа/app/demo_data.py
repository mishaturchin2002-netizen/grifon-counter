"""Create an example journal in the isolated demo dataset."""
from event_store import DB_NAME, open_session
from occupancy import Occupancy
from project_paths import DATA


def seed(data):
    target = data / "demo"
    if (target / DB_NAME).exists():
        return
    state = Occupancy(2)
    with open_session(target, "Демонстрационная площадка", state.initial) as journal:
        journal.record(state)
        for track, direction in enumerate(("in", "in", "out", "in"), 1):
            state.record(direction)
            journal.record(state, direction=direction, track=track)
        state = journal.correct(state, 3, "Контрольный ручной пересчёт")
        journal.record(state)


if __name__ == "__main__":
    seed(DATA)
