from dataclasses import dataclass
from typing import Optional


@dataclass
class Player:
    player_name: str
    player_id: int
    role: str
    on_strike: bool = True
    is_out: bool = False
    is_playing: bool = False
    runs_scored: int = 0
    balls_faced: int = 0
    sixes: int = 0
    fours: int = 0
    overs_bowled: int = 0
    wickets: int = 0
    runs_given: int = 0


class LinkedListOfPlayer:
    def __init__(self) -> None:
        self.players: list[Player] = []

    def add_batsman(self, name: str, player_id: int) -> None:
        self.players.append(Player(name, player_id, "BATSMAN"))

    def add_bowler(self, name: str, player_id: int) -> None:
        self.players.append(Player(name, player_id, "BOWLER"))

    def add_allrounder(self, name: str, player_id: int) -> None:
        self.players.append(Player(name, player_id, "ALLROUNDER"))

    def get_all_player(self) -> list[Player]:
        return self.players

    def get_player(self, name: str) -> Optional[Player]:
        up = name.upper()
        return next((p for p in self.players if p.player_name.upper() == up), None)

    def display_available_players_name(self) -> None:
        for p in self.players:
            if not p.is_out and not p.is_playing:
                print(f"{p.player_name} ({p.role.title()})")

    def display_bowlers_and_allrounders_name(self, exclude: Optional[Player]) -> None:
        print("Available bowlers/all-rounders:")
        for p in self.players:
            if p.role in ("BOWLER", "ALLROUNDER") and p is not exclude:
                print(f"{p.player_name} ({p.role.title()})")

    def reset(self) -> None:
        for p in self.players:
            p.on_strike = True
            p.is_out = False
            p.is_playing = False
            p.runs_scored = 0
            p.balls_faced = 0
            p.sixes = 0
            p.fours = 0
            p.overs_bowled = 0
            p.wickets = 0
            p.runs_given = 0


class SimpleStack:
    def __init__(self) -> None:
        self._items: list = []

    def push(self, item) -> None:
        self._items.append(item)

    def pop(self):
        return self._items.pop() if self._items else None

    def is_empty(self) -> bool:
        return not self._items
