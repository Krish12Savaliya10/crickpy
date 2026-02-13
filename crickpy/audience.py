from __future__ import annotations

from .match_simulation import get_valid_choice
from .sql_query import get_con


class Audience:
    def __init__(self) -> None:
        self.choice = 0

    def audience_menu(self) -> None:
        while True:
            print("\nEnter 1 for single matches")
            print("Enter 2 for series matches")
            print("Enter 3 for tournaments matches")
            print("Enter 4 for exit")
            self.choice = get_valid_choice("", 1, 4)
            if self.choice == 1:
                self._single_match_menu()
            elif self.choice == 2:
                self._series_match_menu()
            elif self.choice == 3:
                self._tournament_match_menu()
            else:
                print("Thank You")
                break

    def _single_match_menu(self) -> None:
        while True:
            print("Enter 1 for live matches stats")
            print("Enter 2 for completed matches stats")
            print("Enter 3 for back")
            c = get_valid_choice("", 1, 3)
            if c == 1:
                self._display_match_ids("LIVE", "SINGLE")
            elif c == 2:
                self._display_match_ids("COMPLETED", "SINGLE")
            else:
                break

    def _series_match_menu(self) -> None:
        while True:
            print("Enter 1 for live series stats")
            print("Enter 2 for upcoming series stats")
            print("Enter 3 for completed series stats")
            print("Enter 4 for back")
            c = get_valid_choice("", 1, 4)
            if c == 1:
                self._display_series_ids("LIVE")
            elif c == 2:
                self._display_series_ids("UPCOMING")
            elif c == 3:
                self._display_series_ids("COMPLETED")
            else:
                break

    def _tournament_match_menu(self) -> None:
        while True:
            print("Enter 1 for live tournament stats")
            print("Enter 2 for upcoming tournament stats")
            print("Enter 3 for completed tournament stats")
            print("Enter 4 for back")
            c = get_valid_choice("", 1, 4)
            if c == 1:
                self._display_tournament_ids("LIVE")
            elif c == 2:
                self._display_tournament_ids("UPCOMING")
            elif c == 3:
                self._display_tournament_ids("COMPLETED")
            else:
                break

    def _display_match_ids(self, status: str, mtype: str) -> None:
        sql = (
            "SELECT m.match_id, t1.team_name AS team1_name, t2.team_name AS team2_name "
            "FROM matches m JOIN teams t1 ON m.team1_id=t1.team_id "
            "JOIN teams t2 ON m.team2_id=t2.team_id "
            "WHERE m.match_status=%s AND m.match_type=%s"
        )
        with get_con() as con:
            with con.cursor(dictionary=True) as cur:
                cur.execute(sql, (status, mtype))
                print("Match Id  Team1          Team2")
                for r in cur:
                    mid = str(r["match_id"])
                    t1 = r["team1_name"]
                    t2 = r["team2_name"]
                    print(f"{mid:<10}{t1:<15}{t2}")

    def _display_series_ids(self, status: str) -> None:
        sql = "SELECT series_id,series_name,total_matches,completed_matches,year FROM series WHERE series_status=%s"
        with get_con() as con:
            with con.cursor(dictionary=True) as cur:
                cur.execute(sql, (status,))
                print("Id        Year  Total  Completed  Name")
                for r in cur:
                    print(f"{r['series_id']}  {r['year']}    {r['total_matches']}        {r['completed_matches']}      {r['series_name']}")

    def _display_tournament_ids(self, status: str) -> None:
        sql = "SELECT tournament_id,tournament_name,year FROM tournaments WHERE tournament_status=%s"
        with get_con() as con:
            with con.cursor(dictionary=True) as cur:
                cur.execute(sql, (status,))
                print("Id        Year  Name")
                for r in cur:
                    print(f"{r['tournament_id']}   {r['year']}   {r['tournament_name']}")
