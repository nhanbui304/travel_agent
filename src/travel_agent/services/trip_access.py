"""Who may open, edit and share a trip."""

from travel_agent.services.trip_store import TripRecord

_RANK = {None: 0, "none": 0, "view": 1, "edit": 2}


def role_of(trip: TripRecord, email: str | None) -> str | None:
	"""owner, edit, view, or None when this person may not open the trip."""
	if not trip.owner_email:
		# Older trips do not record who made them, so nobody can be allowed to change them.
		return "view" if trip.link_access != "none" else None
	if email and email == trip.owner_email.lower():
		return "owner"
	# Changes always need a signed-in person.
	link = trip.link_access if email or trip.link_access == "none" else "view"
	member = trip.members.get(email) if email else None
	best = max(link, member, key=lambda role: _RANK[role])
	return best if _RANK[best] else None


def sign_in_to_edit(trip: TripRecord, email: str | None) -> bool:
	return not email and bool(trip.owner_email) and trip.link_access == "edit"
