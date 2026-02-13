from __future__ import annotations

import random
from datetime import date

from .data_structures import LinkedListOfPlayer
from .match_simulation import get_valid_choice, get_valid_count, simulation
from .models import Match, Team
from .sql_query import (
    are_playoffs_scheduled,
    display_points_table,
    get_con,
    get_match_winner,
    get_players_for_teams_in_role_order,
    get_schedule,
    get_series_id,
    get_team_data,
    get_top_teams,
    get_tournament_id,
    get_tournament_over,
    insert_into_points_table,
    insert_player,
    insert_player_match_stats,
    insert_schedule,
    insert_series,
    insert_team,
    insert_team_match_stats,
    insert_tournament,
    is_final_added,
    is_series_already_set,
    is_single_match_already_set,
    is_tournament,
    is_tournament_already_set,
    is_tournament_done,
)

SCHEDULE: list[Match] = []
TEAMS: list[Team] = []
GROUP1: list[Team] = []
GROUP2: list[Team] = []
TEAM_SET: dict[int, LinkedListOfPlayer] = {}
TOURNAMENT_ID = 0


def _rand_id() -> int:
    return random.randint(100000, 999999)


def print_schedule(title: str) -> None:
    print(f"\n--- {title} ---")
    for i, m in enumerate(SCHEDULE, 1):
        print(f"Match {i}: {m.team1.team_name} vs {m.team2.team_name}")


def _input_players(con, team_players: LinkedListOfPlayer, team_name: str, number_of_player: int) -> None:
    while True:
        print(f"Enter number of batsmen for {team_name} (at least 2):")
        batsmen_count = get_valid_count(2)
        print(f"Enter number of all-rounders for {team_name} (at least 0):")
        all_rounders_count = get_valid_count(0)
        print(f"Enter number of bowlers for {team_name} (at least 2):")
        bowlers_count = get_valid_count(2)
        if batsmen_count + all_rounders_count + bowlers_count == number_of_player:
            break
        print(f"Total players must be exactly {number_of_player}")

    for i in range(1, batsmen_count + 1):
        name = input(f"Batsman {i}: ").strip().upper()
        pid = _rand_id()
        insert_player(con, pid, name, "BATSMAN", team_name)
        team_players.add_batsman(name, pid)

    for i in range(1, all_rounders_count + 1):
        name = input(f"All-rounder {i}: ").strip().upper()
        pid = _rand_id()
        insert_player(con, pid, name, "ALLROUNDER", team_name)
        team_players.add_allrounder(name, pid)

    for i in range(1, bowlers_count + 1):
        name = input(f"Bowler {i}: ").strip().upper()
        pid = _rand_id()
        insert_player(con, pid, name, "BOWLER", team_name)
        team_players.add_bowler(name, pid)


def _two_teams_matches(con, matches: int, number_of_player: int, email: str) -> None:
    team1 = Team(input("Enter Team 1 name: ").strip().upper(), _rand_id())
    insert_team(con, team1.team_id, team1.team_name, email)

    team2 = Team(input("Enter Team 2 name: ").strip().upper(), _rand_id())
    insert_team(con, team2.team_id, team2.team_name, email)

    TEAM_SET[team1.team_id] = LinkedListOfPlayer()
    TEAM_SET[team2.team_id] = LinkedListOfPlayer()
    _input_players(con, TEAM_SET[team1.team_id], team1.team_name, number_of_player)
    _input_players(con, TEAM_SET[team2.team_id], team2.team_name, number_of_player)

    for _ in range(matches):
        mt = "SERIES" if matches != 1 else "SINGLE"
        SCHEDULE.append(Match(team1, team2, _rand_id(), mt))


def _generate_groups(total_teams: int) -> None:
    random.shuffle(TEAMS)
    mid = total_teams // 2
    GROUP1.clear()
    GROUP2.clear()
    GROUP1.extend(TEAMS[:mid])
    GROUP2.extend(TEAMS[mid:])


def _same_group_matches(g1: list[Team], g2: list[Team]) -> None:
    s1: list[Match] = []
    s2: list[Match] = []
    size = len(g1)
    for i in range(size):
        for j in range(i + 1, size):
            if random.randint(1, 2) % 2:
                s1.append(Match(g1[i], g1[j], _rand_id(), "TOURNAMENT"))
                s2.append(Match(g2[i], g2[j], _rand_id(), "TOURNAMENT"))
            else:
                s1.append(Match(g1[j], g1[i], _rand_id(), "TOURNAMENT"))
                s2.append(Match(g2[j], g2[i], _rand_id(), "TOURNAMENT"))
    random.shuffle(s1)
    random.shuffle(s2)
    for i in range(min(len(s1), len(s2))):
        SCHEDULE.append(s1[i])
        SCHEDULE.append(s2[i])


def _cross_group_matches(g1: list[Team], g2: list[Team]) -> None:
    g2_local = list(g2)
    for i in range(len(g1)):
        if i != 0:
            g2_local = g2_local[1:] + g2_local[:1]
        for j in range(len(g2_local)):
            if random.randint(1, 2) % 2:
                SCHEDULE.append(Match(g1[j], g2_local[j], _rand_id(), "TOURNAMENT"))
            else:
                SCHEDULE.append(Match(g2_local[j], g1[j], _rand_id(), "TOURNAMENT"))


def organize_match(email: str) -> bool:
    global TOURNAMENT_ID
    with get_con() as con:
        con.start_transaction()
        try:
            print("Enter 1 for Single Match")
            print("Enter 2 for Series")
            print("Enter 3 for Tournament")
            choice = get_valid_choice("", 1, 3)
            SCHEDULE.clear()
            TEAMS.clear()
            TEAM_SET.clear()

            if choice == 1:
                if is_single_match_already_set(email):
                    print("Single match is already set first finish that match")
                    con.rollback()
                    return False
                print("Enter number of player in match per team (6 to 11)")
                player_count = get_valid_choice("", 6, 11)
                _two_teams_matches(con, 1, player_count, email)
                print_schedule("Single Match Schedule")
                TOURNAMENT_ID = 0

            elif choice == 2:
                if is_series_already_set(email):
                    print("Series is already live please complete first")
                    con.rollback()
                    return False
                series_name = input("Enter series name: ").strip().upper()
                TOURNAMENT_ID = _rand_id()
                print("Enter number of matches (2 to 5):")
                n = get_valid_choice("", 2, 5)
                print("Enter number of player in match per team (6 to 11)")
                player_count = get_valid_choice("", 6, 11)
                _two_teams_matches(con, n, player_count, email)
                insert_series(con, TOURNAMENT_ID, series_name, SCHEDULE[0].team1.team_id, SCHEDULE[0].team2.team_id, n, email)
                print_schedule("Series Schedule")

            else:
                if is_tournament_already_set(email):
                    print("Tournament already set please complete")
                    con.rollback()
                    return False
                tournament_name = input("Enter Tournament name: ").strip().upper()
                TOURNAMENT_ID = _rand_id()
                insert_tournament(con, TOURNAMENT_ID, tournament_name, date.today().year, email)

                num = get_valid_choice("Enter number of teams between 6 to 12 (even only): ", 6, 12, even_only=True)
                player_count = get_valid_choice("Enter number of player in match per team (6 to 11): ", 6, 11)

                for i in range(1, num + 1):
                    team_name = input(f"Enter team {i} name: ").strip().upper()
                    t = Team(team_name, _rand_id())
                    insert_team(con, t.team_id, t.team_name, email)
                    insert_into_points_table(con, TOURNAMENT_ID, t.team_id)
                    TEAMS.append(t)
                    TEAM_SET[t.team_id] = LinkedListOfPlayer()
                    _input_players(con, TEAM_SET[t.team_id], t.team_name, player_count)

                ttype = get_valid_choice("Enter 1 for non group tournament, 2 for group tournament: ", 1, 2)
                _generate_groups(num)
                if ttype == 1:
                    _cross_group_matches(GROUP1, GROUP2)
                    _same_group_matches(GROUP2, GROUP1)
                else:
                    print(f"Group 1: {[t.team_name for t in GROUP1]}")
                    print(f"Group 2: {[t.team_name for t in GROUP2]}")
                    print("1. Same Group Matches Only")
                    print("2. Other Group Matches Only")
                    print("3. 1 match with group and 2 match with other group")
                    print("4. 2 match with group and 1 match with other group")
                    print("5. Play with all other teams twice")
                    opt = get_valid_choice("Enter choice: ", 1, 5)
                    if opt == 1:
                        _same_group_matches(GROUP1, GROUP2)
                    elif opt == 2:
                        _cross_group_matches(GROUP1, GROUP2)
                    elif opt == 3:
                        _cross_group_matches(GROUP1, GROUP2)
                        _same_group_matches(GROUP1, GROUP2)
                        _cross_group_matches(GROUP2, GROUP1)
                    elif opt == 4:
                        _same_group_matches(GROUP1, GROUP2)
                        _cross_group_matches(GROUP1, GROUP2)
                        _same_group_matches(GROUP2, GROUP1)
                    else:
                        _same_group_matches(GROUP1, GROUP2)
                        _cross_group_matches(GROUP2, GROUP1)
                        _same_group_matches(GROUP2, GROUP1)
                        _cross_group_matches(GROUP1, GROUP2)
                    print_schedule("Final Tournament Schedule")

            over = get_valid_choice("Enter number of overs (2 to 50): ", 2, 50)
            for idx, match in enumerate(SCHEDULE, 1):
                match.inning_overs = over
                insert_schedule(con, match.match_id, match.team1.team_id, match.team2.team_id, email, idx, over, match.match_type, TOURNAMENT_ID)

            con.commit()
            return True
        except Exception as e:
            con.rollback()
            print(f"Error organizing match: {e}")
            return False


def _generate_playoff(email: str) -> None:
    over = get_tournament_over(TOURNAMENT_ID)
    t1, t2, t3, t4 = TEAMS[:4]
    semi1 = Match(t1, t4, _rand_id(), "SEMI1", over)
    semi2 = Match(t2, t3, _rand_id(), "SEMI2", over)
    SCHEDULE.extend([semi1, semi2])
    with get_con() as con:
        for idx, m in enumerate(SCHEDULE, 1):
            insert_schedule(con, m.match_id, m.team1.team_id, m.team2.team_id, email, idx, over, m.match_type, TOURNAMENT_ID)
        con.commit()


def _check_and_generate_final(email: str) -> None:
    semi1_winner = get_match_winner("SEMI1", TOURNAMENT_ID)
    semi2_winner = get_match_winner("SEMI2", TOURNAMENT_ID)
    if semi1_winner and semi2_winner:
        final_match = Match(semi1_winner, semi2_winner, _rand_id(), "FINAL", get_tournament_over(TOURNAMENT_ID))
        with get_con() as con:
            insert_schedule(con, final_match.match_id, final_match.team1.team_id, final_match.team2.team_id, email, 0, final_match.inning_overs, final_match.match_type, TOURNAMENT_ID)
            con.commit()
        SCHEDULE.append(final_match)


def set_schedule_from_db(email: str) -> None:
    global TOURNAMENT_ID
    TEAMS.clear()
    SCHEDULE.clear()
    TEAM_SET.clear()
    try:
        choice = get_valid_choice("\nEnter 1 for tournaments\nEnter 2 for series\nenter 3 for single match\n", 1, 3)
        if choice == 1:
            TOURNAMENT_ID = get_tournament_id(email)
            if is_tournament(TOURNAMENT_ID) and is_tournament_done(TOURNAMENT_ID):
                TEAMS.extend(get_top_teams(TOURNAMENT_ID))
                for t in TEAMS:
                    TEAM_SET[t.team_id] = get_players_for_teams_in_role_order(t)
                if not are_playoffs_scheduled(TOURNAMENT_ID):
                    _generate_playoff(email)
                if not is_final_added(TOURNAMENT_ID):
                    _check_and_generate_final(email)
                print_schedule("Knockout Schedule")
                SCHEDULE.extend(get_schedule(email, TEAMS, "platOff"))
            else:
                TEAMS.extend(get_team_data(email))
                SCHEDULE.extend(get_schedule(email, TEAMS, "TOURNAMENT"))
                print_schedule("Remaining Tournament Schedule")
        elif choice == 2:
            TOURNAMENT_ID = get_series_id(email)
            TEAMS.extend(get_team_data(email))
            SCHEDULE.extend(get_schedule(email, TEAMS, "SERIES"))
            print_schedule("Remaining Series Schedule")
        else:
            TOURNAMENT_ID = 0
            TEAMS.extend(get_team_data(email))
            SCHEDULE.extend(get_schedule(email, TEAMS, "SINGLE"))

        for team in TEAMS:
            TEAM_SET[team.team_id] = TEAM_SET.get(team.team_id) or get_players_for_teams_in_role_order(team)
    except Exception as e:
        print(e)
        print("No data for live tournaments")


def start_match() -> None:
    while SCHEDULE:
        match = SCHEDULE.pop(0)
        t1 = match.team1
        t2 = match.team2
        if match.match_type.upper() in ("TOURNAMENT", "FINAL") or "SEMI" in match.match_type.upper():
            display_points_table(TOURNAMENT_ID)

        start = get_valid_choice(f"\nPress 1 to start {t1.team_name} vs {t2.team_name}\nPress 2 to exit\n", 1, 2)
        if start != 1:
            break

        insert_team_match_stats(match.match_id, t1.team_id, TOURNAMENT_ID)
        insert_team_match_stats(match.match_id, t2.team_id, TOURNAMENT_ID)

        p1 = TEAM_SET[t1.team_id]
        p2 = TEAM_SET[t2.team_id]
        for p in p1.get_all_player():
            insert_player_match_stats(match.match_id, p.player_id)
        for p in p2.get_all_player():
            insert_player_match_stats(match.match_id, p.player_id)

        t1.reset()
        p1.reset()
        t2.reset()
        p2.reset()

        print(f"\n--------{t1.team_name} vs {t2.team_name}---------")
        simulation(match, t1, t2, p1, p2, TOURNAMENT_ID)
