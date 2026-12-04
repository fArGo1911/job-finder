"""Your data (J11, J14, J15, J16): the backend behind Settings > Your data. Nothing here knows about screens; the page calls these functions
through jf-r2c's routes (docs: the endpoint shapes are in the hand-over note).
  restore  - check a backup, then Add what is missing / Replace everything, with a safety copy, Undo and 30-day put-back (S23)
  trash    - the Trash list over jf/evidence/trash.py: put back, delete for good, empty, 30 days (S27)
  history  - Settings history: versions of a settings file, differences, put back, Undo (S28)
  erase    - Delete all my data with Undo (S66 E6 over jf/data_reset.py)
  overview - what Settings > Your data shows: last backup, Trash count, Undo upgrade days left, put-back offers (S66, S50, S67)
Every function takes the profile folder it works on; none reads the live profile unless told to."""
