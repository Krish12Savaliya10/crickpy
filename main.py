from __future__ import annotations

import builtins
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd
import streamlit as st
from mysql.connector import IntegrityError

from crickpy.exceptions import InvalidEmailException, InvalidNameException, InvalidPasswordException
from crickpy.models import Team
from crickpy.sql_query import (
    get_con,
    get_players_for_teams_in_role_order,
    insert_ball_by_ball,
    insert_player_match_stats,
    insert_team_match_stats,
    update_batting_stats,
    update_batting_status,
    update_bowling_stats,
    update_match_status,
    update_points_table,
    update_team_batting_stats,
    update_team_match_result,
    update_winner,
)
from crickpy.tournament import organize_match


SIM_STATE_FILE = Path(".sim_state_store.json")


def validate_name(name: str) -> str:
    value = " ".join(name.strip().upper().split())
    if not value:
        raise InvalidNameException("Name cannot be empty")
    if len(value) < 2:
        raise InvalidNameException("Name must have at least 2 characters")
    if len(value) > 17:
        raise InvalidNameException("Maximum 17 characters allowed")
    if not all(c.isalpha() or c == " " for c in value):
        raise InvalidNameException("Only letters and spaces are allowed")
    return value


def validate_email(email: str) -> str:
    value = email.strip().lower()
    if not value:
        raise InvalidEmailException("Email cannot be empty")
    if not value.endswith("@gmail.com"):
        raise InvalidEmailException("Email must end with @gmail.com")
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789.@")
    if any(c not in allowed for c in value):
        raise InvalidEmailException("Email can only contain letters, numbers, dots, and @")
    return value


def validate_password(password: str) -> str:
    specials = set("!@#$%^&()_+-=[]{};:'\".,<>/?\\|`~")
    if len(password) < 8 or len(password) > 100:
        raise InvalidPasswordException("Password must be between 8 and 100 characters long")
    if not any(c.islower() for c in password):
        raise InvalidPasswordException("Password must contain at least one lowercase letter")
    if not any(c.isupper() for c in password):
        raise InvalidPasswordException("Password must contain at least one uppercase letter")
    if not any(c.isdigit() for c in password):
        raise InvalidPasswordException("Password must contain at least one digit")
    if not any(c in specials for c in password):
        raise InvalidPasswordException("Password must contain at least one special character")
    return password


def _names_from_text(value: str) -> list[str]:
    return [line.strip().upper() for line in value.splitlines() if line.strip()]


@contextmanager
def patched_input(values: Iterable[str]):
    iterator = iter(values)
    original_input = builtins.input

    def _fake_input(_prompt: str = "") -> str:
        try:
            return str(next(iterator))
        except StopIteration as exc:
            raise RuntimeError("Not enough values were supplied to complete setup flow.") from exc

    builtins.input = _fake_input
    try:
        yield
    finally:
        builtins.input = original_input


def run_with_inputs(func: Callable, args: tuple, values: list[str]) -> None:
    with patched_input(values):
        func(*args)


def fetch_df(query: str, params: tuple = ()) -> pd.DataFrame:
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return pd.DataFrame(rows)


def _load_state_store() -> dict:
    if not SIM_STATE_FILE.exists():
        return {}
    try:
        return json.loads(SIM_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state_store(data: dict) -> None:
    SIM_STATE_FILE.write_text(json.dumps(data), encoding="utf-8")


def _state_key(email: str, match_id: int) -> str:
    return f"{email.lower()}::{match_id}"


def _save_state_checkpoint(email: str, state: dict) -> None:
    store = _load_state_store()
    store[_state_key(email, int(state["match_id"]))] = state
    _save_state_store(store)


def _normalize_state(raw: dict) -> dict | None:
    if not raw:
        return None
    normalized = dict(raw)
    teams = {}
    for tid, team_state in raw.get("teams", {}).items():
        team_copy = dict(team_state)
        players = {}
        for pid, p_state in team_state.get("players", {}).items():
            players[int(pid)] = p_state
        team_copy["players"] = players
        teams[int(tid)] = team_copy
    normalized["teams"] = teams
    return normalized


def _load_state_checkpoint(email: str, match_id: int) -> dict | None:
    store = _load_state_store()
    return _normalize_state(store.get(_state_key(email, match_id)))


def _delete_state_checkpoint(email: str, match_id: int) -> None:
    store = _load_state_store()
    key = _state_key(email, match_id)
    if key in store:
        del store[key]
        _save_state_store(store)


def _persist_or_clear_checkpoint(email: str, state: dict) -> None:
    if state.get("phase") == "completed":
        _delete_state_checkpoint(email, int(state["match_id"]))
    else:
        _save_state_checkpoint(email, state)


def _all_live_checkpoint_states() -> list[dict]:
    store = _load_state_store()
    states: list[dict] = []
    for raw in store.values():
        state = _normalize_state(raw)
        if not state:
            continue
        if state.get("phase") == "completed":
            continue
        if not state.get("teams"):
            continue
        states.append(state)
    return states


def render_signup() -> None:
    st.subheader("Create Account")
    with st.form("signup_form"):
        full_name = st.text_input("Full Name")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        role = st.selectbox("Role", ("HOST", "AUDIENCE"))
        submitted = st.form_submit_button("Signup")

    if not submitted:
        return

    try:
        final_name = validate_name(full_name)
        final_email = validate_email(email)
        final_password = validate_password(password)
    except (InvalidNameException, InvalidEmailException, InvalidPasswordException) as exc:
        st.error(str(exc))
        return

    try:
        with get_con() as con:
            with con.cursor() as cur:
                cur.execute(
                    "INSERT INTO Users (full_name, email, password, role) VALUES (%s, %s, %s, %s)",
                    (final_name, final_email, final_password, role),
                )
                con.commit()
        st.success("Signup successful. Please login.")
    except IntegrityError:
        st.error("Email already exists. Please login.")
    except Exception as exc:
        st.error(f"Signup failed: {exc}")


def render_login() -> None:
    st.subheader("Login")
    with st.form("login_form"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Login")

    if not submitted:
        return

    try:
        final_email = validate_email(email)
    except InvalidEmailException as exc:
        st.error(str(exc))
        return

    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("SELECT full_name, email, role FROM Users WHERE email=%s AND password=%s", (final_email, password))
            row = cur.fetchone()

    if not row:
        st.error("Invalid credentials.")
        return

    st.session_state.user = {"name": row["full_name"], "email": row["email"], "role": row["role"].upper()}
    st.rerun()


def render_team_player_inputs(prefix: str, total_players: int) -> dict:
    team_name = st.text_input("Team Name", key=f"{prefix}_team_name").strip().upper()
    batsmen = st.text_area("Batsmen (one name per line)", key=f"{prefix}_batsmen")
    all_rounders = st.text_area("All-rounders (one name per line)", key=f"{prefix}_allrounders")
    bowlers = st.text_area("Bowlers (one name per line)", key=f"{prefix}_bowlers")

    b_names = _names_from_text(batsmen)
    a_names = _names_from_text(all_rounders)
    bo_names = _names_from_text(bowlers)

    return {
        "team_name": team_name,
        "batsmen": b_names,
        "all_rounders": a_names,
        "bowlers": bo_names,
        "valid_count": (len(b_names) + len(a_names) + len(bo_names)) == total_players,
    }


def build_team_input_sequence(team: dict) -> list[str]:
    values = [str(len(team["batsmen"])), str(len(team["all_rounders"])), str(len(team["bowlers"]))]
    values.extend(team["batsmen"])
    values.extend(team["all_rounders"])
    values.extend(team["bowlers"])
    return values


def render_host_new_match(email: str) -> None:
    st.subheader("Create New Match Setup")
    match_type = st.selectbox("Match Type", ("SINGLE", "SERIES", "TOURNAMENT"))
    overs = st.number_input("Overs per innings", min_value=2, max_value=50, value=20)

    if match_type in ("SINGLE", "SERIES"):
        if match_type == "SERIES":
            series_name = st.text_input("Series Name").strip().upper()
            match_count = st.number_input("Number of Matches", min_value=2, max_value=5, value=3)
        else:
            series_name = ""
            match_count = 1

        player_count = st.number_input("Players per Team", min_value=6, max_value=11, value=11)
        st.caption("Each team must include at least 2 batsmen and 2 bowlers.")

        with st.expander("Team 1", expanded=True):
            team1 = render_team_player_inputs("single_team1", int(player_count))
        with st.expander("Team 2", expanded=True):
            team2 = render_team_player_inputs("single_team2", int(player_count))

        if st.button("Create Setup", type="primary"):
            if not team1["team_name"] or not team2["team_name"]:
                st.error("Team names are required.")
                return
            if not (team1["valid_count"] and team2["valid_count"]):
                st.error(f"Each team must contain exactly {player_count} players.")
                return
            if len(team1["batsmen"]) < 2 or len(team2["batsmen"]) < 2:
                st.error("Each team must have at least 2 batsmen.")
                return
            if len(team1["bowlers"]) < 2 or len(team2["bowlers"]) < 2:
                st.error("Each team must have at least 2 bowlers.")
                return
            if match_type == "SERIES" and not series_name:
                st.error("Series name is required.")
                return

            input_values = [("1" if match_type == "SINGLE" else "2")]
            if match_type == "SERIES":
                input_values.extend([series_name, str(match_count)])
            input_values.extend([str(player_count), team1["team_name"], team2["team_name"]])
            input_values.extend(build_team_input_sequence(team1))
            input_values.extend(build_team_input_sequence(team2))
            input_values.append(str(overs))

            try:
                run_with_inputs(organize_match, (email,), input_values)
                st.success(f"{match_type.title()} setup created successfully.")
            except Exception as exc:
                st.error(f"Unable to create setup: {exc}")
    else:
        tournament_name = st.text_input("Tournament Name").strip().upper()
        team_count = st.number_input("Number of Teams", min_value=6, max_value=12, value=6, step=2)
        player_count = st.number_input("Players per Team", min_value=6, max_value=11, value=11, key="tour_player_count")
        group_mode = st.selectbox(
            "Tournament Type",
            (
                "Non group tournament",
                "Group tournament",
            ),
        )
        group_choice = None
        if group_mode == "Group tournament":
            group_choice = st.selectbox(
                "Group Match Pattern",
                (
                    "1. Same Group Matches Only",
                    "2. Other Group Matches Only",
                    "3. 1 match with group and 2 match with other group",
                    "4. 2 match with group and 1 match with other group",
                    "5. Play with all other teams twice",
                ),
            )

        teams: list[dict] = []
        for i in range(int(team_count)):
            with st.expander(f"Team {i + 1}", expanded=(i < 2)):
                teams.append(render_team_player_inputs(f"tour_team_{i}", int(player_count)))

        if st.button("Create Tournament Setup", type="primary"):
            if not tournament_name:
                st.error("Tournament name is required.")
                return
            for idx, team in enumerate(teams, start=1):
                if not team["team_name"]:
                    st.error(f"Team {idx} name is required.")
                    return
                if not team["valid_count"]:
                    st.error(f"Team {idx} must contain exactly {player_count} players.")
                    return
                if len(team["batsmen"]) < 2 or len(team["bowlers"]) < 2:
                    st.error(f"Team {idx} must have at least 2 batsmen and 2 bowlers.")
                    return

            input_values = ["3", tournament_name, str(team_count), str(player_count)]
            for team in teams:
                input_values.append(team["team_name"])
                input_values.extend(build_team_input_sequence(team))

            if group_mode == "Non group tournament":
                input_values.append("1")
            else:
                input_values.append("2")
                input_values.append(group_choice.split(".")[0])
            input_values.append(str(overs))

            try:
                run_with_inputs(organize_match, (email,), input_values)
                st.success("Tournament setup created successfully.")
            except Exception as exc:
                st.error(f"Unable to create tournament: {exc}")


def _overs_float(legal_balls: int) -> float:
    return (legal_balls // 6) + ((legal_balls % 6) / 10.0)


def _overs_text(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def _fetch_host_live_matches(email: str) -> pd.DataFrame:
    query = """
        SELECT
            m.match_id,
            m.match_type,
            m.match_type_id,
            m.inning_overs,
            m.match_status,
            t1.team_id AS team1_id,
            t1.team_name AS team1_name,
            t2.team_id AS team2_id,
            t2.team_name AS team2_name
        FROM Matches m
        JOIN Teams t1 ON m.team1_id=t1.team_id
        JOIN Teams t2 ON m.team2_id=t2.team_id
        WHERE m.host_id=(SELECT user_id FROM Users WHERE email=%s)
          AND m.match_status IN ('UPCOMING', 'LIVE')
        ORDER BY m.match_id
    """
    return fetch_df(query, (email,))


def _build_team_state(team_id: int, team_name: str) -> dict:
    players_ll = get_players_for_teams_in_role_order(Team(team_name, team_id))
    players = {}
    for p in players_ll.get_all_player():
        players[p.player_id] = {
            "player_id": p.player_id,
            "player_name": p.player_name,
            "role": p.role,
            "on_strike": False,
            "is_out": False,
            "is_playing": False,
            "runs_scored": 0,
            "balls_faced": 0,
            "sixes": 0,
            "fours": 0,
            "overs_bowled_balls": 0,
            "wickets": 0,
            "runs_given": 0,
        }

    return {
        "team_id": team_id,
        "team_name": team_name,
        "total_run": 0,
        "wicket_down": 0,
        "legal_balls": 0,
        "players": players,
    }


def _create_sim_state(row: pd.Series) -> dict:
    team1 = _build_team_state(int(row["team1_id"]), str(row["team1_name"]))
    team2 = _build_team_state(int(row["team2_id"]), str(row["team2_name"]))
    return {
        "match_id": int(row["match_id"]),
        "match_type": str(row["match_type"]),
        "match_type_id": int(row["match_type_id"]) if row["match_type_id"] is not None else 0,
        "inning_overs": int(row["inning_overs"]),
        "current_innings": 1,
        "phase": "toss",
        "batting_team_id": None,
        "bowling_team_id": None,
        "target": 0,
        "free_hit_next_ball": False,
        "striker_id": None,
        "non_striker_id": None,
        "bowler_id": None,
        "prev_bowler_id": None,
        "pending_new_batter": False,
        "new_batter_position": "striker",
        "winner_team_id": None,
        "result_text": "",
        "teams": {team1["team_id"]: team1, team2["team_id"]: team2},
    }


def _ensure_match_stats_created(state: dict) -> None:
    for team_id, team_state in state["teams"].items():
        try:
            insert_team_match_stats(state["match_id"], team_id, state["match_type_id"])
        except Exception:
            pass
        for player_id in team_state["players"]:
            try:
                insert_player_match_stats(state["match_id"], player_id)
            except Exception:
                pass


def _team_by_id(state: dict, team_id: int) -> dict:
    return state["teams"][team_id]


def _player_by_id(state: dict, team_id: int, player_id: int) -> dict:
    return state["teams"][team_id]["players"][player_id]


def _rotate_strike(state: dict) -> None:
    state["striker_id"], state["non_striker_id"] = state["non_striker_id"], state["striker_id"]


def _start_second_innings(state: dict) -> None:
    state["current_innings"] = 2
    first_batting = state["batting_team_id"]
    first_runs = state["teams"][first_batting]["total_run"]
    state["target"] = first_runs + 1
    state["batting_team_id"], state["bowling_team_id"] = state["bowling_team_id"], state["batting_team_id"]
    state["free_hit_next_ball"] = False
    state["striker_id"] = None
    state["non_striker_id"] = None
    state["bowler_id"] = None
    state["prev_bowler_id"] = None
    state["pending_new_batter"] = False
    state["new_batter_position"] = "striker"


def _complete_match(state: dict) -> None:
    team_ids = list(state["teams"].keys())
    team_a = state["teams"][team_ids[0]]
    team_b = state["teams"][team_ids[1]]

    if team_a["total_run"] > team_b["total_run"]:
        winner = team_a
        loser = team_b
        result = f"Won by {team_a['total_run'] - team_b['total_run']} runs"
    elif team_b["total_run"] > team_a["total_run"]:
        winner = team_b
        loser = team_a
        wickets_left = (len(winner["players"]) - 1) - winner["wicket_down"]
        result = f"Won by {wickets_left} wickets"
    else:
        winner = None
        loser = None
        result = "Match Draw"

    for team_state in (team_a, team_b):
        update_team_batting_stats(
            state["match_id"],
            team_state["team_id"],
            team_state["total_run"],
            team_state["wicket_down"],
            _overs_float(team_state["legal_balls"]),
        )
        for p in team_state["players"].values():
            update_batting_stats(
                state["match_id"],
                p["player_id"],
                p["runs_scored"],
                p["balls_faced"],
                p["fours"],
                p["sixes"],
            )
            update_bowling_stats(
                state["match_id"],
                p["player_id"],
                p["wickets"],
                _overs_float(p["overs_bowled_balls"]),
                p["runs_given"],
            )
            if p["balls_faced"] > 0 and not p["is_out"]:
                update_batting_status(state["match_id"], p["player_id"], "NOT OUT")

    if winner:
        state["winner_team_id"] = winner["team_id"]
        state["result_text"] = f"{winner['team_name']} {result}"
        update_winner(state["match_id"], winner["team_id"])
        update_team_match_result(state["match_id"], winner["team_id"], result)
        update_team_match_result(state["match_id"], loser["team_id"], "Lost")
        if state["match_type"] in ("TOURNAMENT", "SEMI1", "SEMI2", "FINAL"):
            update_points_table(2, 1, 0, 0, 0.0, winner["team_id"], state["match_type_id"])
            update_points_table(0, 0, 1, 0, 0.0, loser["team_id"], state["match_type_id"])
    else:
        state["winner_team_id"] = None
        state["result_text"] = "Match Draw"
        update_team_match_result(state["match_id"], team_a["team_id"], "Draw")
        update_team_match_result(state["match_id"], team_b["team_id"], "Draw")

    update_match_status(state["match_id"], "COMPLETED")
    state["phase"] = "completed"


def _check_innings_or_match_end(state: dict) -> None:
    batting = _team_by_id(state, state["batting_team_id"])
    max_wickets = len(batting["players"]) - 1
    overs_done = batting["legal_balls"] >= state["inning_overs"] * 6
    all_out = batting["wicket_down"] >= max_wickets
    chase_done = state["current_innings"] == 2 and batting["total_run"] >= state["target"]

    if not (overs_done or all_out or chase_done):
        return

    if state["current_innings"] == 1:
        _start_second_innings(state)
    else:
        _complete_match(state)


def _apply_legal_run(state: dict, runs: int) -> None:
    batting = _team_by_id(state, state["batting_team_id"])
    bowling = _team_by_id(state, state["bowling_team_id"])
    striker = _player_by_id(state, batting["team_id"], state["striker_id"])
    non_striker = _player_by_id(state, batting["team_id"], state["non_striker_id"])
    bowler = _player_by_id(state, bowling["team_id"], state["bowler_id"])

    striker["runs_scored"] += runs
    striker["balls_faced"] += 1
    if runs == 4:
        striker["fours"] += 1
    if runs == 6:
        striker["sixes"] += 1
    bowler["runs_given"] += runs
    batting["total_run"] += runs
    batting["legal_balls"] += 1
    bowler["overs_bowled_balls"] += 1

    current_ball = batting["legal_balls"] % 6
    over_number = (batting["legal_balls"] - 1) // 6 + 1
    ball_number = 6 if current_ball == 0 else current_ball
    insert_ball_by_ball(
        state["match_id"],
        state["current_innings"],
        over_number,
        ball_number,
        striker["player_id"],
        non_striker["player_id"],
        bowler["player_id"],
        runs,
        0,
        None,
        str(runs),
    )

    if runs % 2 == 1:
        _rotate_strike(state)

    end_of_over = batting["legal_balls"] % 6 == 0
    if end_of_over:
        _rotate_strike(state)
        state["prev_bowler_id"] = state["bowler_id"]
        state["bowler_id"] = None

    state["free_hit_next_ball"] = False
    _check_innings_or_match_end(state)


def _apply_wicket(state: dict) -> tuple[bool, str]:
    if state["free_hit_next_ball"]:
        return False, "Free hit active. Wicket is not allowed."

    batting = _team_by_id(state, state["batting_team_id"])
    bowling = _team_by_id(state, state["bowling_team_id"])
    striker = _player_by_id(state, batting["team_id"], state["striker_id"])
    non_striker = _player_by_id(state, batting["team_id"], state["non_striker_id"])
    bowler = _player_by_id(state, bowling["team_id"], state["bowler_id"])

    striker["balls_faced"] += 1
    striker["is_out"] = True
    striker["is_playing"] = False
    batting["wicket_down"] += 1
    batting["legal_balls"] += 1
    bowler["wickets"] += 1
    bowler["overs_bowled_balls"] += 1
    update_batting_status(state["match_id"], striker["player_id"], "OUT")

    current_ball = batting["legal_balls"] % 6
    over_number = (batting["legal_balls"] - 1) // 6 + 1
    ball_number = 6 if current_ball == 0 else current_ball
    insert_ball_by_ball(
        state["match_id"],
        state["current_innings"],
        over_number,
        ball_number,
        striker["player_id"],
        non_striker["player_id"],
        bowler["player_id"],
        0,
        0,
        striker["player_id"],
        "W",
    )

    end_of_over = batting["legal_balls"] % 6 == 0
    if end_of_over:
        state["striker_id"] = state["non_striker_id"]
        state["non_striker_id"] = None
        state["new_batter_position"] = "non_striker"
        state["prev_bowler_id"] = state["bowler_id"]
        state["bowler_id"] = None
    else:
        state["striker_id"] = None
        state["new_batter_position"] = "striker"

    state["pending_new_batter"] = True
    state["free_hit_next_ball"] = False
    _check_innings_or_match_end(state)
    return True, "Wicket recorded."


def _apply_wide(state: dict, extra_runs: int) -> None:
    batting = _team_by_id(state, state["batting_team_id"])
    bowling = _team_by_id(state, state["bowling_team_id"])
    striker = _player_by_id(state, batting["team_id"], state["striker_id"])
    non_striker = _player_by_id(state, batting["team_id"], state["non_striker_id"])
    bowler = _player_by_id(state, bowling["team_id"], state["bowler_id"])

    total_extras = 1 + extra_runs
    batting["total_run"] += total_extras
    bowler["runs_given"] += total_extras

    over_number = batting["legal_balls"] // 6 + 1
    ball_number = batting["legal_balls"] % 6 + 1
    summary = f"W/{extra_runs}" if extra_runs else "W"
    insert_ball_by_ball(
        state["match_id"],
        state["current_innings"],
        over_number,
        ball_number,
        striker["player_id"],
        non_striker["player_id"],
        bowler["player_id"],
        0,
        total_extras,
        None,
        summary,
    )
    _check_innings_or_match_end(state)


def _apply_no_ball(state: dict, bat_runs: int) -> None:
    batting = _team_by_id(state, state["batting_team_id"])
    bowling = _team_by_id(state, state["bowling_team_id"])
    striker = _player_by_id(state, batting["team_id"], state["striker_id"])
    non_striker = _player_by_id(state, batting["team_id"], state["non_striker_id"])
    bowler = _player_by_id(state, bowling["team_id"], state["bowler_id"])

    batting["total_run"] += 1 + bat_runs
    bowler["runs_given"] += 1 + bat_runs
    striker["runs_scored"] += bat_runs
    if bat_runs == 4:
        striker["fours"] += 1
    if bat_runs == 6:
        striker["sixes"] += 1

    over_number = batting["legal_balls"] // 6 + 1
    ball_number = batting["legal_balls"] % 6 + 1
    insert_ball_by_ball(
        state["match_id"],
        state["current_innings"],
        over_number,
        ball_number,
        striker["player_id"],
        non_striker["player_id"],
        bowler["player_id"],
        bat_runs,
        1,
        None,
        f"No/{bat_runs}",
    )

    if bat_runs % 2 == 1:
        _rotate_strike(state)
    state["free_hit_next_ball"] = True
    _check_innings_or_match_end(state)


def _render_scoreboard(state: dict) -> None:
    if state.get("batting_team_id") is None or state.get("bowling_team_id") is None:
        teams = list(state.get("teams", {}).values())
        if len(teams) >= 2:
            st.markdown(f"### {teams[0]['team_name']} vs {teams[1]['team_name']}")
        st.info("Match is at toss stage. Live score will appear after innings starts.")
        return

    batting = _team_by_id(state, state["batting_team_id"])
    bowling = _team_by_id(state, state["bowling_team_id"])
    striker = batting["players"].get(state["striker_id"]) if state["striker_id"] else None
    non_striker = batting["players"].get(state["non_striker_id"]) if state["non_striker_id"] else None
    bowler = bowling["players"].get(state["bowler_id"]) if state["bowler_id"] else None
    legal_balls = batting["legal_balls"]
    overs_text = _overs_text(legal_balls)
    balls_max = state["inning_overs"] * 6
    balls_left = max(balls_max - legal_balls, 0)
    wickets_left = max((len(batting["players"]) - 1) - batting["wicket_down"], 0)
    crr = (batting["total_run"] * 6.0 / legal_balls) if legal_balls > 0 else 0.0

    st.markdown(f"### {batting['team_name']} vs {bowling['team_name']} | Innings {state['current_innings']}")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Score", f"{batting['total_run']}/{batting['wicket_down']}")
    m2.metric("Overs", f"{overs_text} / {state['inning_overs']}")
    m3.metric("Current RR", f"{crr:.2f}")
    m4.metric("Wickets Left", str(wickets_left))

    if state["current_innings"] == 2:
        remaining = max(state["target"] - batting["total_run"], 0)
        rrr = (remaining * 6.0 / balls_left) if balls_left > 0 else 0.0
        chase_1, chase_2, chase_3 = st.columns(3)
        chase_1.metric("Target", str(state["target"]))
        chase_2.metric("Runs Needed", str(remaining))
        chase_3.metric("Req RR", f"{rrr:.2f}" if balls_left else "-")
        st.caption(f"Balls left: {balls_left}")

    bat_rows = []
    for p in batting["players"].values():
        if not p["is_playing"] and p["balls_faced"] == 0 and not p["is_out"]:
            continue
        name = p["player_name"]
        if p["player_id"] == state["striker_id"]:
            name = f"{name} *"
        elif p["player_id"] == state["non_striker_id"]:
            name = f"{name} (NS)"
        status = "OUT" if p["is_out"] else ("BATTING" if p["is_playing"] else "DNB")
        sr = (p["runs_scored"] * 100.0 / p["balls_faced"]) if p["balls_faced"] else 0.0
        bat_rows.append(
            {
                "Batter": name,
                "R": p["runs_scored"],
                "B": p["balls_faced"],
                "4s": p["fours"],
                "6s": p["sixes"],
                "SR": round(sr, 2),
                "Status": status,
            }
        )

    bowl_rows = []
    for p in bowling["players"].values():
        if p["role"] not in ("BOWLER", "ALLROUNDER"):
            continue
        if p["overs_bowled_balls"] == 0 and p["runs_given"] == 0 and p["wickets"] == 0:
            continue
        eco = (p["runs_given"] * 6.0 / p["overs_bowled_balls"]) if p["overs_bowled_balls"] else 0.0
        name = p["player_name"] + (" *" if p["player_id"] == state["bowler_id"] else "")
        bowl_rows.append(
            {
                "Bowler": name,
                "O": _overs_text(p["overs_bowled_balls"]),
                "R": p["runs_given"],
                "W": p["wickets"],
                "Eco": round(eco, 2),
            }
        )

    t1, t2 = st.columns(2)
    with t1:
        st.markdown("#### Batting")
        if bat_rows:
            st.dataframe(pd.DataFrame(bat_rows), use_container_width=True, hide_index=True)
        else:
            st.info("No batting data yet.")
    with t2:
        st.markdown("#### Bowling")
        if bowler:
            st.caption(f"Current bowler: {bowler['player_name']}")
        if bowl_rows:
            st.dataframe(pd.DataFrame(bowl_rows), use_container_width=True, hide_index=True)
        else:
            st.info("No bowling data yet.")

    if state["free_hit_next_ball"]:
        st.info("Free hit on next legal delivery.")


def _render_openers_selector(state: dict, email: str) -> None:
    batting = _team_by_id(state, state["batting_team_id"])
    available = [p for p in batting["players"].values() if not p["is_out"] and not p["is_playing"]]
    names = [f"{p['player_name']} ({p['role']})" for p in available]
    map_name_to_id = {f"{p['player_name']} ({p['role']})": p["player_id"] for p in available}
    st.subheader("Select Opening Batters")
    c1, c2 = st.columns(2)
    with c1:
        p1_name = st.selectbox("Opener 1", names, key=f"op1_{state['match_id']}_{state['current_innings']}")
    with c2:
        p2_choices = [n for n in names if n != p1_name]
        p2_name = st.selectbox("Opener 2", p2_choices, key=f"op2_{state['match_id']}_{state['current_innings']}")
    if st.button("Confirm Openers", key=f"confirm_openers_{state['match_id']}_{state['current_innings']}"):
        p1_id = map_name_to_id[p1_name]
        p2_id = map_name_to_id[p2_name]
        batting["players"][p1_id]["is_playing"] = True
        batting["players"][p2_id]["is_playing"] = True
        state["striker_id"] = p1_id
        state["non_striker_id"] = p2_id
        _persist_or_clear_checkpoint(email, state)
        st.rerun()


def _render_new_batter_selector(state: dict, email: str) -> None:
    batting = _team_by_id(state, state["batting_team_id"])
    available = [p for p in batting["players"].values() if not p["is_out"] and not p["is_playing"]]
    if not available:
        state["pending_new_batter"] = False
        _check_innings_or_match_end(state)
        _persist_or_clear_checkpoint(email, state)
        st.rerun()
        return
    options = [f"{p['player_name']} ({p['role']})" for p in available]
    label_to_id = {f"{p['player_name']} ({p['role']})": p["player_id"] for p in available}
    selected = st.selectbox("Next Batter", options, key=f"next_batter_{state['match_id']}_{state['current_innings']}")
    if st.button("Send Batter", key=f"send_batter_{state['match_id']}_{state['current_innings']}"):
        player_id = label_to_id[selected]
        batting["players"][player_id]["is_playing"] = True
        if state["new_batter_position"] == "non_striker":
            state["non_striker_id"] = player_id
        else:
            state["striker_id"] = player_id
        state["new_batter_position"] = "striker"
        state["pending_new_batter"] = False
        _persist_or_clear_checkpoint(email, state)
        st.rerun()


def _render_bowler_selector(state: dict, email: str) -> None:
    bowling = _team_by_id(state, state["bowling_team_id"])
    options = []
    label_to_id = {}
    for p in bowling["players"].values():
        if p["role"] not in ("BOWLER", "ALLROUNDER"):
            continue
        if p["player_id"] == state["prev_bowler_id"]:
            continue
        label = f"{p['player_name']} ({p['role']})"
        options.append(label)
        label_to_id[label] = p["player_id"]
    if not options:
        options = [f"{p['player_name']} ({p['role']})" for p in bowling["players"].values() if p["role"] in ("BOWLER", "ALLROUNDER")]
        label_to_id = {f"{p['player_name']} ({p['role']})": p["player_id"] for p in bowling["players"].values() if p["role"] in ("BOWLER", "ALLROUNDER")}
    selected = st.selectbox("Select Bowler", options, key=f"bowler_{state['match_id']}_{state['current_innings']}_{_overs_text(_team_by_id(state, state['batting_team_id'])['legal_balls'])}")
    if st.button("Confirm Bowler", key=f"confirm_bowler_{state['match_id']}_{state['current_innings']}"):
        state["bowler_id"] = label_to_id[selected]
        _persist_or_clear_checkpoint(email, state)
        st.rerun()


def _render_ball_controls(state: dict, email: str) -> None:
    st.subheader("Ball Event")
    run_cols = st.columns(7)
    for run in range(7):
        if run_cols[run].button(str(run), key=f"run_{run}_{state['match_id']}_{state['current_innings']}_{_overs_text(_team_by_id(state, state['batting_team_id'])['legal_balls'])}"):
            _apply_legal_run(state, run)
            _persist_or_clear_checkpoint(email, state)
            st.rerun()

    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("Wicket", type="primary", key=f"wkt_{state['match_id']}_{state['current_innings']}"):
            ok, msg = _apply_wicket(state)
            if not ok:
                st.warning(msg)
            _persist_or_clear_checkpoint(email, state)
            st.rerun()
    with c2:
        wide_extras = st.selectbox("Wide extras", [0, 1, 2, 3, 4], key=f"wide_extra_{state['match_id']}_{state['current_innings']}")
        if st.button("Wide", key=f"wide_btn_{state['match_id']}_{state['current_innings']}"):
            _apply_wide(state, int(wide_extras))
            _persist_or_clear_checkpoint(email, state)
            st.rerun()
    with c3:
        nb_runs = st.selectbox("No-ball bat runs", [0, 1, 2, 3, 4, 6], key=f"nb_runs_{state['match_id']}_{state['current_innings']}")
        if st.button("No Ball", key=f"nb_btn_{state['match_id']}_{state['current_innings']}"):
            _apply_no_ball(state, int(nb_runs))
            _persist_or_clear_checkpoint(email, state)
            st.rerun()


def render_host_live_simulation(email: str) -> None:
    st.subheader("Live Ball-by-Ball Simulation")
    live_df = _fetch_host_live_matches(email)
    if live_df.empty:
        st.info("No UPCOMING/LIVE matches available for simulation.")
        return

    options = [
        f"{int(row.match_id)} | {row.team1_name} vs {row.team2_name} | {row.match_type} | {row.match_status}"
        for row in live_df.itertuples(index=False)
    ]
    selected = st.selectbox("Select Match", options, key="sim_match_selector")
    match_id = int(selected.split("|")[0].strip())
    saved_state = _load_state_checkpoint(email, match_id)

    active = st.session_state.get("sim_state")
    if not active or active.get("match_id") != match_id:
        c1, c2 = st.columns(2)
        with c1:
            if saved_state and st.button("Resume Saved Session", type="primary"):
                st.session_state.sim_state = saved_state
                st.rerun()
            if not saved_state and st.button("Start Simulation Session", type="primary"):
                row = live_df[live_df["match_id"] == match_id].iloc[0]
                st.session_state.sim_state = _create_sim_state(row)
                _ensure_match_stats_created(st.session_state.sim_state)
                update_match_status(match_id, "LIVE")
                _save_state_checkpoint(email, st.session_state.sim_state)
                st.rerun()
        with c2:
            if saved_state and st.button("Start Fresh Session"):
                _delete_state_checkpoint(email, match_id)
                row = live_df[live_df["match_id"] == match_id].iloc[0]
                st.session_state.sim_state = _create_sim_state(row)
                _ensure_match_stats_created(st.session_state.sim_state)
                update_match_status(match_id, "LIVE")
                _save_state_checkpoint(email, st.session_state.sim_state)
                st.rerun()
        if saved_state:
            st.caption("Saved progress found for this match. You can resume or start fresh.")
        return

    state = st.session_state.sim_state
    if st.button("Save Progress Now"):
        _save_state_checkpoint(email, state)
        st.success("Progress saved.")

    teams = list(state["teams"].values())
    if state["phase"] == "toss":
        st.markdown("### Toss")
        toss_winner = st.selectbox(
            "Toss winner",
            [teams[0]["team_name"], teams[1]["team_name"]],
            key=f"toss_winner_{state['match_id']}",
        )
        toss_decision = st.selectbox("Decision", ["BAT", "BALL"], key=f"toss_decision_{state['match_id']}")
        if st.button("Start Match", type="primary", key=f"start_match_{state['match_id']}"):
            winner_team_id = teams[0]["team_id"] if teams[0]["team_name"] == toss_winner else teams[1]["team_id"]
            other_team_id = teams[1]["team_id"] if winner_team_id == teams[0]["team_id"] else teams[0]["team_id"]
            if toss_decision == "BAT":
                state["batting_team_id"] = winner_team_id
                state["bowling_team_id"] = other_team_id
            else:
                state["batting_team_id"] = other_team_id
                state["bowling_team_id"] = winner_team_id
            state["phase"] = "playing"
            _persist_or_clear_checkpoint(email, state)
            st.rerun()
        return

    if state["phase"] == "completed":
        st.success(f"Match Completed: {state['result_text']}")
        if st.button("Clear Session", key=f"clear_session_{state['match_id']}"):
            _delete_state_checkpoint(email, int(state["match_id"]))
            st.session_state.pop("sim_state", None)
            st.rerun()
        return

    _render_scoreboard(state)

    if state["striker_id"] is None and not state["pending_new_batter"]:
        _render_openers_selector(state, email)
        return

    if state["pending_new_batter"]:
        st.subheader("Select Next Batter")
        _render_new_batter_selector(state, email)
        return

    if state["bowler_id"] is None:
        st.subheader("Select Bowler")
        _render_bowler_selector(state, email)
        return

    _render_ball_controls(state, email)


def render_host_saved(email: str) -> None:
    st.subheader("Saved Matches")
    query = """
        SELECT
            m.match_id,
            m.match_number,
            m.match_type,
            m.match_status,
            m.inning_overs,
            t1.team_name AS team_1,
            t2.team_name AS team_2
        FROM Matches m
        JOIN Teams t1 ON m.team1_id=t1.team_id
        JOIN Teams t2 ON m.team2_id=t2.team_id
        WHERE m.host_id=(SELECT user_id FROM Users WHERE email=%s)
        ORDER BY m.match_status, m.match_number, m.match_id
    """
    df = fetch_df(query, (email,))
    if df.empty:
        st.info("No saved matches found.")
        return

    type_options = ["ALL", "SINGLE", "SERIES", "TOURNAMENT", "SEMI1", "SEMI2", "FINAL"]
    c1, c2, c3 = st.columns(3)
    with c1:
        selected_type = st.selectbox("Match Type", type_options, key="host_saved_type_filter")
    with c2:
        selected_status = st.selectbox("Match Status", ["ALL", "UPCOMING", "LIVE", "COMPLETED"], key="host_saved_status_filter")
    with c3:
        sort_by = st.selectbox(
            "Sort By",
            ["Match ID (Newest)", "Match ID (Oldest)", "Match Number", "Match Type", "Match Status"],
            key="host_saved_sort_by",
        )

    filtered = df.copy()
    if selected_type != "ALL":
        filtered = filtered[filtered["match_type"].astype(str).str.upper() == selected_type]
    if selected_status != "ALL":
        filtered = filtered[filtered["match_status"].astype(str).str.upper() == selected_status]

    if sort_by == "Match ID (Newest)":
        filtered = filtered.sort_values(by="match_id", ascending=False)
    elif sort_by == "Match ID (Oldest)":
        filtered = filtered.sort_values(by="match_id", ascending=True)
    elif sort_by == "Match Number":
        filtered = filtered.sort_values(by="match_number", ascending=True)
    elif sort_by == "Match Type":
        filtered = filtered.sort_values(by="match_type", ascending=True)
    else:
        filtered = filtered.sort_values(by="match_status", ascending=True)

    if filtered.empty:
        st.info("No matches found for current filters.")
        return

    st.dataframe(filtered, use_container_width=True, hide_index=True)
    st.caption("Use `Live Simulation` in Host Menu to run ball-by-ball simulation.")


def render_audience() -> None:
    st.subheader("Audience Dashboard")
    mode = st.selectbox("View", ("Live Scores", "All Match Types", "Series", "Tournaments"))

    if mode == "Live Scores":
        live_states = _all_live_checkpoint_states()
        if not live_states:
            st.info("No live score available right now.")
            return

        summary_rows = []
        state_map = {}
        for state in live_states:
            team_ids = list(state["teams"].keys())
            team1 = state["teams"][team_ids[0]]
            team2 = state["teams"][team_ids[1]]
            batting = state["teams"].get(state.get("batting_team_id"))
            if batting:
                score_text = f"{batting['total_run']}/{batting['wicket_down']} ({_overs_text(batting['legal_balls'])})"
            else:
                score_text = "-"
            summary_rows.append(
                {
                    "match_id": state["match_id"],
                    "match_type": state["match_type"],
                    "teams": f"{team1['team_name']} vs {team2['team_name']}",
                    "innings": state["current_innings"],
                    "phase": state["phase"],
                    "live_score": score_text,
                }
            )
            state_map[int(state["match_id"])] = state

        st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)
        selected_mid = st.selectbox(
            "Select Live Match",
            [int(r["match_id"]) for r in summary_rows],
            format_func=lambda mid: f"{mid} | {next((r['teams'] for r in summary_rows if int(r['match_id']) == mid), '')}",
        )
        selected_state = state_map[int(selected_mid)]
        st.markdown("---")
        _render_scoreboard(selected_state)
        st.caption("Use Refresh on your browser to fetch the latest live updates.")
    elif mode == "All Match Types":
        c1, c2, c3 = st.columns(3)
        with c1:
            mtype = st.selectbox("Match Type", ("ALL", "SINGLE", "SERIES", "TOURNAMENT", "SEMI1", "SEMI2", "FINAL"))
        with c2:
            status = st.selectbox("Status", ("ALL", "UPCOMING", "LIVE", "COMPLETED"))
        with c3:
            sort_by = st.selectbox("Sort By", ("Match ID (Newest)", "Match ID (Oldest)", "Match Type", "Match Status"))

        query = """
            SELECT
                m.match_id,
                m.match_type,
                m.match_status,
                t1.team_name AS team_1,
                t2.team_name AS team_2
            FROM Matches m
            JOIN Teams t1 ON m.team1_id=t1.team_id
            JOIN Teams t2 ON m.team2_id=t2.team_id
            ORDER BY m.match_id DESC
        """
        df = fetch_df(query)
        if mtype != "ALL":
            df = df[df["match_type"].astype(str).str.upper() == mtype]
        if status != "ALL":
            df = df[df["match_status"].astype(str).str.upper() == status]

        if sort_by == "Match ID (Newest)":
            df = df.sort_values(by="match_id", ascending=False)
        elif sort_by == "Match ID (Oldest)":
            df = df.sort_values(by="match_id", ascending=True)
        elif sort_by == "Match Type":
            df = df.sort_values(by="match_type", ascending=True)
        else:
            df = df.sort_values(by="match_status", ascending=True)

        if df.empty:
            st.info("No matches found for selected filters.")
        else:
            st.dataframe(df, use_container_width=True, hide_index=True)
    elif mode == "Series":
        status = st.selectbox("Series Status", ("LIVE", "UPCOMING", "COMPLETED"))
        query = """
            SELECT
                series_id,
                series_name,
                year,
                total_matches,
                completed_matches,
                series_status
            FROM series
            WHERE series_status=%s
            ORDER BY series_id DESC
        """
        st.dataframe(fetch_df(query, (status,)), use_container_width=True, hide_index=True)
    else:
        status = st.selectbox("Tournament Status", ("LIVE", "UPCOMING", "COMPLETED"))
        query = """
            SELECT
                tournament_id,
                tournament_name,
                year,
                tournament_status
            FROM tournaments
            WHERE tournament_status=%s
            ORDER BY tournament_id DESC
        """
        st.dataframe(fetch_df(query, (status,)), use_container_width=True, hide_index=True)


def render_authenticated() -> None:
    user = st.session_state.user
    st.sidebar.success(f"{user['name']} ({user['role']})")
    if st.sidebar.button("Logout"):
        st.session_state.pop("user", None)
        st.rerun()

    if user["role"] == "HOST":
        page = st.sidebar.radio("Host Menu", ("New Match Setup", "Live Simulation", "Saved Matches"))
        if page == "New Match Setup":
            render_host_new_match(user["email"])
        elif page == "Live Simulation":
            render_host_live_simulation(user["email"])
        else:
            render_host_saved(user["email"])
    else:
        render_audience()


def main() -> None:
    st.set_page_config(page_title="CrickPy", page_icon="C", layout="wide")
    st.title("CrickPy Streamlit App")
    st.caption("Signup, login, match setup, and audience stats in one UI.")

    if "user" not in st.session_state:
        tab_login, tab_signup = st.tabs(["Login", "Signup"])
        with tab_login:
            render_login()
        with tab_signup:
            render_signup()
        return

    render_authenticated()


if __name__ == "__main__":
    main()
