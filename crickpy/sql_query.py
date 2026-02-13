from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Optional

import mysql.connector

from .data_structures import LinkedListOfPlayer
from .models import Match, Team


DB_CONFIG = {
    "host": os.getenv("CRICKPY_DB_HOST", "localhost"),
    "port": int(os.getenv("CRICKPY_DB_PORT", "8889")),
    "database": os.getenv("CRICKPY_DB_NAME", "cricket Simulation"),
    "user": os.getenv("CRICKPY_DB_USER", "root"),
    "password": os.getenv("CRICKPY_DB_PASSWORD", "root"),
}


@contextmanager
def get_con():
    con = mysql.connector.connect(**DB_CONFIG)
    try:
        yield con
    finally:
        con.close()


def _execute(sql: str, params: tuple = ()) -> None:
    with get_con() as con:
        with con.cursor() as cur:
            cur.execute(sql, params)
        con.commit()


def insert_team(con, team_id: int, name: str, email: str) -> None:
    sql = "INSERT INTO Teams (team_id,team_name,Host_id) VALUES (%s,%s,(select user_id from Users where email=%s))"
    with con.cursor() as cur:
        cur.execute(sql, (team_id, name, email))


def insert_player(con, player_id: int, name: str, role: str, team_name: str) -> None:
    sql = "INSERT INTO Players (player_id, player_name, role, team_id) VALUES (%s,%s,%s,(SELECT team_id FROM Teams WHERE team_name = %s))"
    with con.cursor() as cur:
        cur.execute(sql, (player_id, name, role, team_name))


def insert_schedule(
    con,
    match_id: int,
    team1_id: int,
    team2_id: int,
    email_id: str,
    match_number: int,
    over: int,
    match_type: str,
    type_id: int,
) -> None:
    sql = "INSERT INTO Matches(match_id,Host_Id,team1_id,team2_id,Match_Number,inning_overs,match_type,match_type_id) VALUES (%s,(select user_id from Users where email=%s),%s,%s,%s,%s,%s,%s)"
    with con.cursor() as cur:
        cur.execute(sql, (match_id, email_id, team1_id, team2_id, match_number, over, match_type, type_id))


def insert_tournament(con, tournament_id: int, tournament_name: str, year: int, email: str) -> None:
    sql = "INSERT INTO Tournaments(tournament_name,year,host_id,tournament_id) VALUES (%s,%s,(select user_id from Users where email=%s),%s)"
    with con.cursor() as cur:
        cur.execute(sql, (tournament_name, year, email, tournament_id))


def insert_into_points_table(con, tournament_id: int, team_id: int) -> None:
    with con.cursor() as cur:
        cur.execute("INSERT INTO PointsTable(tournament_id,team_id) VALUES (%s,%s)", (tournament_id, team_id))


def insert_series(con, series_id: int, series_name: str, team1_id: int, team2_id: int, total_matches: int, email: str) -> None:
    sql = "INSERT INTO series(series_id,series_name,host_id,team1_id,team2_id,total_matches) VALUES (%s,%s,(select user_id from Users where email=%s),%s,%s,%s)"
    with con.cursor() as cur:
        cur.execute(sql, (series_id, series_name, email, team1_id, team2_id, total_matches))


def insert_team_match_stats(match_id: int, team_id: int, tournament_id: int) -> None:
    _execute(
        "INSERT INTO TeamMatchStats(tournament_id,match_id,team_id) VALUES (%s,%s,%s)",
        (tournament_id, match_id, team_id),
    )


def insert_player_match_stats(match_id: int, player_id: int) -> None:
    _execute("INSERT INTO PlayerMatchStats(match_id,player_id) VALUES (%s,%s)", (match_id, player_id))


def insert_ball_by_ball(
    match_id: int,
    innings: int,
    over_number: int,
    ball_number: int,
    striker_id: int,
    non_striker_id: int,
    bowler_id: int,
    runs_batsman: int,
    extras_runs: int,
    out_player_id: Optional[int],
    ball_summary: str,
) -> None:
    _execute(
        "CALL insertBallByBall(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            match_id,
            innings,
            over_number,
            ball_number,
            striker_id,
            non_striker_id,
            bowler_id,
            runs_batsman,
            extras_runs,
            out_player_id,
            ball_summary,
        ),
    )


def update_batting_stats(match_id: int, player_id: int, runs: int, ball: int, four: int, six: int) -> None:
    _execute(
        "UPDATE PlayerMatchStats SET runs_scored=%s,balls_faced=%s,fours=%s,sixes=%s WHERE match_id=%s AND player_id=%s",
        (runs, ball, four, six, match_id, player_id),
    )


def update_bowling_stats(match_id: int, player_id: int, wickets: int, over: float, runs_conceded: int) -> None:
    _execute(
        "UPDATE PlayerMatchStats SET wickets=%s,overs_bowled=%s,runs_conceded=%s WHERE match_id=%s AND player_id=%s",
        (wickets, over, runs_conceded, match_id, player_id),
    )


def update_team_batting_stats(match_id: int, team_id: int, runs: int, wicket: int, over_played: float) -> None:
    _execute(
        "UPDATE TeamMatchStats SET runs_scored=%s,wickets_lost=%s,overs_played=%s WHERE match_id=%s AND team_id=%s",
        (runs, wicket, over_played, match_id, team_id),
    )


def update_batting_status(match_id: int, player_id: int, status: str) -> None:
    sql = "UPDATE PlayerMatchStats SET BattingStats=%s WHERE match_id=%s AND player_id=%s"
    normalized = status.strip().upper()
    candidates = [normalized]
    if normalized == "NOT OUT":
        candidates.extend(["NOT_OUT", "NOTOUT"])
    elif normalized == "NOT_OUT":
        candidates.extend(["NOT OUT", "NOTOUT"])
    elif normalized == "NOTOUT":
        candidates.extend(["NOT OUT", "NOT_OUT"])

    tried: set[str] = set()
    last_error = None
    for candidate in candidates:
        if candidate in tried:
            continue
        tried.add(candidate)
        try:
            _execute(sql, (candidate, match_id, player_id))
            return
        except mysql.connector.Error as exc:
            # 1265 = data truncated, commonly from enum mismatch (e.g. NOT OUT vs NOTOUT).
            if getattr(exc, "errno", None) == 1265:
                last_error = exc
                continue
            raise
    if last_error:
        raise last_error


def update_match_status(match_id: int, status: str) -> None:
    _execute("UPDATE Matches SET match_status=%s WHERE match_id=%s", (status, match_id))


def update_winner(match_id: int, winning_team_id: int) -> None:
    _execute("UPDATE Matches SET winner_team_id=%s WHERE match_id=%s", (winning_team_id, match_id))


def update_team_match_result(match_id: int, team_id: int, result: str) -> None:
    _execute("UPDATE TeamMatchStats SET result=%s WHERE match_id=%s and team_id=%s", (result, match_id, team_id))


def update_points_table(points: int, matches_won: int, matches_lost: int, matches_drawn: int, nrr: float, team_id: int, tournament_id: int) -> None:
    _execute("CALL updatePointsTable(%s,%s,%s,%s,%s,%s,%s)", (points, matches_won, matches_lost, matches_drawn, nrr, team_id, tournament_id))


def update_ball_by_ball_no_ball(match_id: int, inning: int, over: int, ball: int, scored_run: int, extras: int) -> None:
    _execute("CALL updateBallByBallNoBall(%s,%s,%s,%s,%s,%s)", (match_id, inning, over, ball, scored_run, extras))


def update_ball_by_ball_wicket(match_id: int, out_player_id: int, inning: int, over: int, ball: int, scored_run: int) -> None:
    _execute("CALL updateBallByBallWicket(%s,%s,%s,%s,%s,%s)", (match_id, out_player_id, inning, over, ball, scored_run))


def undo_last_ball_of_match_inning(match_id: int, innings: int) -> None:
    _execute("CALL undoLastBallOfMatchInning(%s,%s)", (match_id, innings))


def get_team_data(email: str) -> list[Team]:
    teams: list[Team] = []
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("CALL getTeamDataByEmail(%s)", (email,))
            for row in cur:
                teams.append(Team(row["team_name"], row["team_id"]))
    return teams


def get_schedule(email: str, teams: list[Team], match_type: str) -> list[Match]:
    schedule: list[Match] = []
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("CALL getScheduleByEmail(%s,%s)", (email, match_type))
            for row in cur:
                t1 = Team.get_team_by_id(teams, row["team1_id"])
                t2 = Team.get_team_by_id(teams, row["team2_id"])
                if not t1 or not t2:
                    continue
                m = Match(t1, t2, row["match_id"], match_type, row["inning_overs"], row["match_status"])
                schedule.append(m)
    return schedule


def get_players_for_teams_in_role_order(team: Team) -> LinkedListOfPlayer:
    all_players = LinkedListOfPlayer()
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("CALL getPlayersForTeam(%s)", (team.team_id,))
            for row in cur:
                name = row["player_name"]
                pid = row["player_id"]
                role = row["role"].upper()
                if role == "BATSMAN":
                    all_players.add_batsman(name, pid)
                elif role == "ALLROUNDER":
                    all_players.add_allrounder(name, pid)
                else:
                    all_players.add_bowler(name, pid)
    return all_players


def get_top_teams(tournament_id: int) -> list[Team]:
    teams: list[Team] = []
    sql = "SELECT t.team_id, t.team_name FROM PointsTable pt JOIN Teams t ON pt.team_id=t.team_id WHERE pt.tournament_id=%s ORDER BY pt.points DESC, pt.net_run_rate DESC LIMIT 4"
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(sql, (tournament_id,))
            for row in cur:
                teams.append(Team(row["team_name"], row["team_id"]))
    return teams


def _bool_select(sql: str, val: int, key: str = "result") -> bool:
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(sql, (val,))
            row = cur.fetchone()
            return bool(row and row.get(key))


def is_tournament(tid: int) -> bool:
    return _bool_select("SELECT is_tournament(%s) as result", tid)


def is_tournament_done(tid: int) -> bool:
    return _bool_select("SELECT all_matches_done(%s) as result", tid)


def get_tournament_id(email: str) -> int:
    sql = "SELECT tournament_id FROM Tournaments WHERE host_id=(select user_id from Users where email=%s) and tournament_status <> 'COMPLETED'"
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(sql, (email,))
            row = cur.fetchone()
            return int(row["tournament_id"]) if row else -1


def get_series_id(email: str) -> int:
    sql = "SELECT series_id FROM series WHERE host_id=(select user_id from Users where email=%s) and series_status <> 'COMPLETED'"
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(sql, (email,))
            row = cur.fetchone()
            return int(row["series_id"]) if row else -1


def are_playoffs_scheduled(tournament_id: int) -> bool:
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("SELECT COUNT(*) as match_count FROM Matches WHERE match_type_id=%s AND match_type <> 'TOURNAMENT'", (tournament_id,))
            row = cur.fetchone()
            return bool(row and row["match_count"] > 0)


def get_tournament_over(tournament_id: int) -> int:
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("SELECT DISTINCT inning_overs FROM Matches WHERE match_type_id=%s", (tournament_id,))
            row = cur.fetchone()
            return int(row["inning_overs"]) if row else 2


def get_match_winner(match_type: str, tournament_id: int) -> Optional[Team]:
    sql = "SELECT team_id, team_name FROM teams WHERE team_id=(SELECT winner_team_id FROM matches WHERE match_type=%s and match_type_id=%s)"
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(sql, (match_type, tournament_id))
            row = cur.fetchone()
            return Team(row["team_name"], row["team_id"]) if row else None


def is_final_added(tournament_id: int) -> bool:
    with get_con() as con:
        with con.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM Matches WHERE match_type_id=%s AND match_type='FINAL'", (tournament_id,))
            return cur.fetchone()[0] > 0


def update_tournament_complete(tournament_id: int, winner_id: int) -> None:
    _execute("UPDATE tournaments SET tournament_status='COMPLETED',winner_team_id=%s where tournament_id=%s", (winner_id, tournament_id))


def update_completed_matches(series_id: int) -> None:
    _execute("UPDATE series SET completed_matches = completed_matches + 1 WHERE series_id = %s", (series_id,))


def _count_check(sql: str, email: str, key: str) -> int:
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(sql, (email,))
            row = cur.fetchone()
            return int(row[key]) if row else 0


def is_single_match_already_set(email: str) -> bool:
    sql = "SELECT COUNT(match_id) AS match_count FROM matches WHERE Host_Id=(select user_id from Users where email=%s) AND match_type='SINGLE' AND match_status <>'COMPLETED'"
    return _count_check(sql, email, "match_count") > 0


def is_tournament_already_set(email: str) -> bool:
    sql = "SELECT COUNT(tournament_id) as tournament_count FROM tournaments WHERE Host_Id=(select user_id from Users where email=%s) AND tournament_status <> 'COMPLETED'"
    return _count_check(sql, email, "tournament_count") == 1


def is_series_already_set(email: str) -> bool:
    sql = "SELECT COUNT(series_id) AS seriesCount FROM series WHERE host_id=(select user_id from Users where email=%s) and series_status <> 'COMPLETED'"
    return _count_check(sql, email, "seriesCount") > 0


def display_points_table(tournament_id: int) -> None:
    query = "SELECT t.team_name, pt.matches_played, pt.matches_won, pt.matches_lost, pt.matches_drawn, pt.points, pt.net_run_rate FROM pointstable pt JOIN teams t ON pt.team_id = t.team_id WHERE pt.tournament_id=%s ORDER BY pt.points DESC, pt.net_run_rate DESC"
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(query, (tournament_id,))
            print("Team Name" + " " * 17 + "P    W    L    D    Points  NRR")
            print("-" * 65)
            for r in cur:
                team_name = r["team_name"]
                print(
                    f"{team_name:<26}{r['matches_played']:<5}{r['matches_won']:<5}{r['matches_lost']:<5}{r['matches_drawn']:<5}{r['points']:<8}{r['net_run_rate']:.3f}"
                )
