# Shift planning: a template on the block engine

- The solver is in `blocks/` and `engine/`. A new field needs an entry in `convert.py`, `assumptions.py` and `validate.py`.
- The simulation follows who is on shift, not the planned order of work. What makes a plan hold is time left before each due
  date and spare people at the right place; `blocks/flow/contribute.py` turns both into goals.
- `COMPARISON_NOTE` and `CAUTION` in `report.py` state measured differences. Measure again in the container after changing the search.
