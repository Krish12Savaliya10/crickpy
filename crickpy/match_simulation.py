from __future__ import annotations

import random
from typing import Optional

from .data_structures import LinkedListOfPlayer, Player
from .exceptions import InvalidChoiceException, InvalidCountException, InvalidRunException
from .models import Match, Team
from .sql_query import (
    insert_ball_by_ball,
    undo_last_ball_of_match_inning,
    update_batting_stats,
    update_batting_status,
    update_bowling_stats,
    update_match_status,
    update_points_table,
    update_team_batting_stats,
    update_team_match_result,
    update_winner,
)


def get_valid_count(minimum: int) -> int:
    while True:
        try:
            count = int(input().strip())
            if count < minimum:
                raise InvalidCountException(f"Minimum {minimum} required")
            return count
        except ValueError:
            print("Invalid input")
        except InvalidCountException as e:
            print(e)


def get_valid_choice(prompt: str, min_val: int, max_val: int, even_only: bool = False) -> int:
    while True:
        try:
            choice = int(input(prompt).strip())
            if choice < min_val or choice > max_val:
                raise InvalidChoiceException(f"Please enter between {min_val} and {max_val}")
            if even_only and choice % 2 != 0:
                raise InvalidChoiceException("Please enter even number")
            return choice
        except ValueError:
            print("Please enter a valid number")
        except InvalidChoiceException as e:
            print(e)


def _choose_from(players: LinkedListOfPlayer, role_filter: Optional[set[str]] = None, exclude: Optional[Player] = None) -> Player:
    while True:
        name = input("Enter player name: ").strip().upper()
        p = players.get_player(name)
        if p is None:
            print("Player not found")
            continue
        if p is exclude:
            print("Player not allowed")
            continue
        if role_filter and p.role not in role_filter:
            print("Invalid role for this action")
            continue
        if p.is_out:
            print("Player is already out")
            continue
        return p


def _pick_openers(players: LinkedListOfPlayer) -> tuple[Player, Player]:
    print("Select opening batsman 1")
    p1 = _choose_from(players)
    p1.is_playing = True
    p1.on_strike = True
    print("Select opening batsman 2")
    p2 = _choose_from(players, exclude=p1)
    p2.is_playing = True
    p2.on_strike = False
    return p1, p2


def _pick_bowler(players: LinkedListOfPlayer, previous: Optional[Player]) -> Player:
    players.display_bowlers_and_allrounders_name(previous)
    while True:
        bowler = _choose_from(players, {"BOWLER", "ALLROUNDER"}, exclude=previous)
        return bowler


def _display_score(over_num: int, ball_num: int, batting_team: Team, s: Player, ns: Player, b: Player, target: int, inning: int) -> None:
    print("-----------------")
    name = batting_team.team_name + (" [FREE HIT]" if batting_team.free_hit_active else "")
    print(name)
    target_txt = f"Target {target}" if inning == 2 else ""
    print(f"({batting_team.total_run}/{batting_team.wicket_down})  OVER: ({over_num}.{ball_num})  {target_txt}")
    print(f"CRR: {((batting_team.total_run * 6.0) / max((over_num * 6 + ball_num), 1)):.2f}")
    print("Batter               R   B   4s  6s")
    print(f"{(s.player_name + ('*' if s.on_strike else '')):<20} {s.runs_scored:<3} {s.balls_faced:<3} {s.fours:<3} {s.sixes:<3}")
    print(f"{(ns.player_name + ('*' if ns.on_strike else '')):<20} {ns.runs_scored:<3} {ns.balls_faced:<3} {ns.fours:<3} {ns.sixes:<3}")
    print(f"Bowler: {b.player_name} O:{b.overs_bowled}.{ball_num} R:{b.runs_given} W:{b.wickets}")
    print("-----------------")


def _rotate(a: Player, b: Player) -> None:
    a.on_strike, b.on_strike = b.on_strike, a.on_strike


def _apply_ball_runs(run: int, batter: Player, bowler: Player, team: Team, legal_ball: bool = True) -> None:
    batter.runs_scored += run
    if legal_ball:
        batter.balls_faced += 1
    bowler.runs_given += run
    team.total_run += run
    if run == 4:
        batter.fours += 1
    if run == 6:
        batter.sixes += 1


def _play_innings(match: Match, inning: int, batting_team: Team, bowling_team: Team, batting_players: LinkedListOfPlayer, bowling_players: LinkedListOfPlayer, target: int) -> None:
    striker, non_striker = _pick_openers(batting_players)
    prev_bowler: Optional[Player] = None

    for over in range(1, match.inning_overs + 1):
        if batting_team.wicket_down >= len(batting_players.get_all_player()) - 1:
            break
        bowler = _pick_bowler(bowling_players, prev_bowler)
        bowler.overs_bowled += 1
        prev_bowler = bowler

        legal_balls = 0
        while legal_balls < 6:
            _display_score(over - 1, legal_balls, batting_team, striker, non_striker, bowler, target, inning)
            print("Enter 0-6 runs, 7 for Wicket, 8 for Wide, 9 for No Ball, 10 for Undo:")
            try:
                event = int(input().strip())
            except ValueError:
                print("Invalid input")
                continue

            batter = striker if striker.on_strike else non_striker
            non_batter = non_striker if batter is striker else striker

            if event in (0, 1, 2, 3, 4, 5, 6):
                _apply_ball_runs(event, batter, bowler, batting_team, legal_ball=True)
                legal_balls += 1
                insert_ball_by_ball(match.match_id, inning, over, legal_balls, batter.player_id, non_batter.player_id, bowler.player_id, event, 0, None, str(event))
                if event % 2 != 0:
                    _rotate(striker, non_striker)
            elif event == 7:
                if batting_team.free_hit_active:
                    print("Free hit active - only runout allowed")
                    continue
                batting_team.wicket_down += 1
                legal_balls += 1
                bowler.wickets += 1
                batter.is_out = True
                batter.is_playing = False
                update_batting_status(match.match_id, batter.player_id, "OUT")
                insert_ball_by_ball(match.match_id, inning, over, legal_balls, batter.player_id, non_batter.player_id, bowler.player_id, 0, 0, batter.player_id, "W")
                if batting_team.wicket_down >= len(batting_players.get_all_player()) - 1:
                    break
                print("Select next batsman:")
                nxt = _choose_from(batting_players, exclude=non_batter)
                nxt.is_playing = True
                nxt.on_strike = True
                if batter is striker:
                    striker = nxt
                else:
                    non_striker = nxt
            elif event == 8:
                batting_team.total_run += 1
                bowler.runs_given += 1
                extra = input("Extra runs in wide? y/N: ").strip().lower() == "y"
                add = 0
                if extra:
                    add = get_valid_choice("Extra runs: ", 0, 4)
                    batting_team.total_run += add
                    bowler.runs_given += add
                insert_ball_by_ball(match.match_id, inning, over, legal_balls + 1, batter.player_id, non_batter.player_id, bowler.player_id, 0, 1 + add, None, f"W/{add}" if add else "W")
            elif event == 9:
                batting_team.free_hit_active = True
                batting_team.total_run += 1
                bowler.runs_given += 1
                runs = get_valid_choice("Runs on no-ball (0-4 or 6): ", 0, 6)
                if runs == 5:
                    raise InvalidRunException("Enter valid run")
                _apply_ball_runs(runs, batter, bowler, batting_team, legal_ball=False)
                insert_ball_by_ball(match.match_id, inning, over, legal_balls + 1, batter.player_id, non_batter.player_id, bowler.player_id, runs, 1, None, f"No/{runs}")
                if runs % 2 != 0:
                    _rotate(striker, non_striker)
            elif event == 10:
                undo_last_ball_of_match_inning(match.match_id, inning)
                print("Undo executed in DB. Manual state rollback is not automatic.")
                continue
            else:
                print("Invalid event")
                continue

            batting_team.free_hit_active = False
            if inning == 2 and batting_team.total_run >= target:
                break

        batting_team.over_played = over
        _rotate(striker, non_striker)
        if inning == 2 and batting_team.total_run >= target:
            break


def _persist_innings(match: Match, team: Team, players: LinkedListOfPlayer) -> None:
    update_team_batting_stats(match.match_id, team.team_id, team.total_run, team.wicket_down, team.over_played)
    for p in players.get_all_player():
        update_batting_stats(match.match_id, p.player_id, p.runs_scored, p.balls_faced, p.fours, p.sixes)
        update_bowling_stats(match.match_id, p.player_id, p.wickets, float(p.overs_bowled), p.runs_given)
        if p.balls_faced > 0 and not p.is_out:
            update_batting_status(match.match_id, p.player_id, "NOT OUT")


def simulation(match: Match, team1: Team, team2: Team, team1_players: LinkedListOfPlayer, team2_players: LinkedListOfPlayer, tournament_id: int) -> None:
    toss_winner = random.choice([team1, team2])
    print(f"Toss won by {toss_winner.team_name}")
    choice = get_valid_choice("What would you decide [1 for BAT, 2 for BALL]? ", 1, 2)

    first_batting = toss_winner if choice == 1 else (team2 if toss_winner is team1 else team1)
    second_batting = team2 if first_batting is team1 else team1

    first_players = team1_players if first_batting is team1 else team2_players
    second_players = team2_players if first_batting is team1 else team1_players

    print(f"{first_batting.team_name} batting first")
    _play_innings(match, 1, first_batting, second_batting, first_players, second_players, target=0)
    target = first_batting.total_run + 1
    second_batting.target = target

    print(f"Target for {second_batting.team_name}: {target}")
    _play_innings(match, 2, second_batting, first_batting, second_players, first_players, target=target)

    _persist_innings(match, first_batting, first_players)
    _persist_innings(match, second_batting, second_players)

    if first_batting.total_run > second_batting.total_run:
        winner = first_batting
        loser = second_batting
        result_winner = f"Won by {first_batting.total_run - second_batting.total_run} runs"
    elif second_batting.total_run > first_batting.total_run:
        winner = second_batting
        loser = first_batting
        wickets_left = (len(second_players.get_all_player()) - 1) - second_batting.wicket_down
        result_winner = f"Won by {wickets_left} wickets"
    else:
        winner = None
        loser = None
        result_winner = "Match Draw"

    if winner:
        print(f"Winner: {winner.team_name} ({result_winner})")
        update_winner(match.match_id, winner.team_id)
        update_team_match_result(match.match_id, winner.team_id, result_winner)
        update_team_match_result(match.match_id, loser.team_id, "Lost")
        if match.match_type in ("TOURNAMENT", "SEMI1", "SEMI2", "FINAL"):
            update_points_table(2, 1, 0, 0, 0.0, winner.team_id, tournament_id)
            update_points_table(0, 0, 1, 0, 0.0, loser.team_id, tournament_id)
    else:
        update_team_match_result(match.match_id, team1.team_id, "Draw")
        update_team_match_result(match.match_id, team2.team_id, "Draw")

    update_match_status(match.match_id, "COMPLETED")
