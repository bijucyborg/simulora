# Shift planning noise (top open issue)

- The search stops at its time limit. In the container (2 CPUs), planning one scenario twice gave costs within about 3%
  but on-time chances up to about 40 percentage points apart. A what-if can therefore look better or worse by luck.
- Fix to try: build several rosters of similar cost, simulate each, keep the best, and report it with a new seed.
- The simulation follows who is on shift, not the planned order of work, so moving work earlier changes nothing.
  The third solve stage therefore brings people in earlier (5% to 25% on time at 10% spare time).
- Measure in the container, not on a faster machine, and repeat each case. Then update `COMPARISON_NOTE` in `report.py`.
