from dataclasses import dataclass
from typing import Optional


@dataclass(eq=False)
class Team:
    team_name: str
    team_id: int
    total_run: int = 0
    over_played: float = 0.0
    wicket_down: int = 0
    target: int = 0
    won: bool = False
    free_hit_active: bool = False

    def reset(self) -> None:
        self.total_run = 0
        self.over_played = 0.0
        self.wicket_down = 0
        self.target = 0
        self.won = False
        self.free_hit_active = False

    @staticmethod
    def get_team_by_id(teams: list["Team"], team_id: int) -> Optional["Team"]:
        return next((t for t in teams if t.team_id == team_id), None)


@dataclass
class Match:
    team1: Team
    team2: Team
    match_id: int
    match_type: str
    inning_overs: int = 0
    match_status: str = "UPCOMING"
