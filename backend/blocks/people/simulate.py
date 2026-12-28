from __future__ import annotations

from engine.base import Scene
from sim.process import Staff

from .schema import People, Roster


def simulate(problem, me: People, mine: Roster, scene: Scene) -> None:
    f = problem.frame
    for a in mine.assignments:
        shift = f.shift[a.shift_id]
        start = f.begin((a.day, a.shift_id))
        scene.staff.append((Staff(a.place_id, start, start + shift.duration_minutes,
                                  shift.work_minutes / shift.duration_minutes), a.day, True))
    gaps = {(g.need_id, g.day, g.shift_id): g.missing for g in mine.gaps}
    for n in me.needs:
        # Only what the plan promises: a gap that is already in the plan is reported there.
        wanted = [(f.begin((d, sh)), n.people - gaps.get((n.id, d, sh), 0))
                  for d in n.days or range(f.days) for sh in n.shift_ids or f.shift]

        def covered(_, present, place=n.place_id, wanted=wanted) -> bool:
            return all(sum(x.station == place and x.start == start for x in present) >= people for start, people in wanted)

        scene.outcomes[n.id] = covered
        scene.due[n.id] = max(n.days or [f.days - 1])
