"""What is stored instead of a link when a job has none. These words are saved in the database: don't change them."""

# Stored as a job's apply_url when its LinkedIn page was checked and has no employer link
# (typically LinkedIn Easy Apply). Distinguishes "checked, none" from "never checked" (empty).
NO_LINK = "none"
CLICK_CHECKED = "none:clicked"   # also tried by clicking Apply in the logged-in browser; still no link
EASY_APPLY = "none:easy"          # LinkedIn's own Easy Apply form: there is no employer link to find
NO_LINK_MARKERS = (NO_LINK, CLICK_CHECKED, EASY_APPLY)
RECHECKABLE_MARKERS = (NO_LINK, CLICK_CHECKED)   # --recheck-links searches these again; Easy Apply is a final answer
