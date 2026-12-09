"""Member registration and lookup."""

from loyalty.exceptions import DuplicateMemberError, MemberNotFoundError
from loyalty.models.member import Member


class MemberRegistry:
    def __init__(self) -> None:
        self._members: dict[str, Member] = {}

    def register(self, member: Member) -> Member:
        if member.member_id in self._members:
            raise DuplicateMemberError(f"member already exists: {member.member_id}")
        self._members[member.member_id] = member
        return member

    def get(self, member_id: str) -> Member:
        try:
            return self._members[member_id]
        except KeyError as error:
            raise MemberNotFoundError(f"member not found: {member_id}") from error

    def all(self) -> tuple[Member, ...]:
        return tuple(self._members.values())